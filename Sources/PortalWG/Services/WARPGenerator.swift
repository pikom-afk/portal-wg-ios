import Foundation
import CryptoKit

/// Параметры генерации профиля Cloudflare WARP.
struct WARPGenerationOptions {
    /// Эндпоинт в формате host:port; nil — первый эндпоинт из пресета.
    var endpoint: String? = nil
    /// Добавлять QUIC-подобную сигнатуру I1 (~2.5 КБ). WARP её игнорирует, но конфиг перестаёт помещаться в QR.
    var includeQUICSignature: Bool = true
}

/// Результат успешной регистрации WARP.
struct WARPGenerationResult {
    let profileName: String
    let configText: String
    let endpoint: String
    let peerPublicKey: String
    let assignedIPv4: String
    let assignedIPv6: String?
    let includeI1: Bool
    let warpEnabled: Bool
    let notes: [String]
    let config: PortalTunnelConfiguration
}

enum WARPGeneratorError: LocalizedError {
    case invalidEndpoint(String)
    case network(String)
    case server(status: Int, message: String)
    case rateLimited(String)
    case invalidResponse(String)
    case configuration(String)

    var errorDescription: String? {
        switch self {
        case .invalidEndpoint(let value):
            return "Некорректный эндпоинт «\(value)». Ожидается host:port, например 162.159.192.1:2408."
        case .network(let details):
            return "Сетевая ошибка при обращении к Cloudflare WARP API: \(details)"
        case .server(let status, let message):
            return "Cloudflare WARP API вернул ошибку \(status): \(message)"
        case .rateLimited(let message):
            return "Cloudflare ограничил частоту запросов. Подождите минуту и попробуйте снова. (\(message))"
        case .invalidResponse(let details):
            return "Неожиданный ответ Cloudflare WARP API: \(details)"
        case .configuration(let details):
            return "Не удалось собрать конфигурацию: \(details)"
        }
    }
}

/// Генератор конфигурации Cloudflare WARP:
/// 1) создаёт ключевую пару Curve25519 (CryptoKit);
/// 2) регистрирует публичный ключ в Cloudflare WARP API;
/// 3) включает warp_enabled через PATCH;
/// 4) собирает `.conf` с WARP-совместимыми параметрами AmneziaWG (Jc/Jmin/Jmax/S1/S2/H1–H4/I1).
final class WARPGenerator {

    static let shared = WARPGenerator()

    private struct WARPRegistration {
        let apiVersion: String
        let id: String
        let token: String
        let peerPublicKey: String?
        let apiEndpoint: String?
        let ipv4: String?
        let ipv6: String?
    }

    private static let profileDateFormatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "ru_RU")
        formatter.dateFormat = "dd.MM HH:mm"
        return formatter
    }()

    private let session: URLSession

    init() {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = 20
        configuration.timeoutIntervalForResource = 40
        configuration.waitsForConnectivity = false
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        self.session = URLSession(configuration: configuration)
    }

    // MARK: - Публичный API

    func generate(options: WARPGenerationOptions = WARPGenerationOptions(),
                  completion: @escaping (Result<WARPGenerationResult, WARPGeneratorError>) -> Void) {
        let endpointAddress: String
        if let raw = options.endpoint, !raw.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            guard let canonical = PortalEndpoint.canonical(raw) else {
                deliver(.failure(.invalidEndpoint(raw)), to: completion)
                return
            }
            endpointAddress = canonical
        } else {
            endpointAddress = WARPPreset.defaultEndpoint.address
        }

        // 1. Ключевая пара Curve25519.
        let privateKey = Curve25519.KeyAgreement.PrivateKey()
        let privateKeyBase64 = privateKey.rawRepresentation.base64EncodedString()
        let publicKeyBase64 = privateKey.publicKey.rawRepresentation.base64EncodedString()
        PortalLog.info("WARP", "Сгенерирована пара Curve25519, публичный ключ \(PortalFormat.shortKey(publicKeyBase64))")

        // 2. Регистрация.
        register(publicKeyBase64: publicKeyBase64, versionIndex: 0) { [weak self] result in
            guard let self = self else { return }
            switch result {
            case .failure(let error):
                PortalLog.error("WARP", "Регистрация не удалась: \(error.localizedDescription)")
                self.deliver(.failure(error), to: completion)
            case .success(let registration):
                PortalLog.info("WARP", "Регистрация успешна (API \(registration.apiVersion)), включаем warp_enabled")
                // 3. PATCH warp_enabled=true.
                self.enableWARP(registration: registration) { patchResult in
                    var warpEnabled = false
                    var notes: [String] = []
                    switch patchResult {
                    case .success(let enabled):
                        warpEnabled = enabled
                        if !enabled {
                            notes.append("Cloudflare не подтвердил warp_enabled=true, но конфигурация пира активна.")
                        }
                    case .failure(let error):
                        notes.append("Не удалось включить warp_enabled: \(error.localizedDescription). Конфигурация пира всё равно активна.")
                        PortalLog.warning("WARP", notes[0])
                    }
                    do {
                        let result = try self.buildResult(registration: registration,
                                                          privateKeyBase64: privateKeyBase64,
                                                          endpoint: endpointAddress,
                                                          includeI1: options.includeQUICSignature,
                                                          warpEnabled: warpEnabled,
                                                          notes: notes)
                        PortalLog.info("WARP", "Профиль «\(result.profileName)» готов: \(result.endpoint), IPv4 \(result.assignedIPv4), IPv6 \(result.assignedIPv6 ?? "нет")")
                        self.deliver(.success(result), to: completion)
                    } catch let error as WARPGeneratorError {
                        self.deliver(.failure(error), to: completion)
                    } catch {
                        self.deliver(.failure(.configuration(error.localizedDescription)), to: completion)
                    }
                }
            }
        }
    }

    private func deliver<T>(_ value: T, to completion: @escaping (T) -> Void) {
        if Thread.isMainThread {
            completion(value)
        } else {
            DispatchQueue.main.async { completion(value) }
        }
    }

    // MARK: - HTTP

    private func applyDefaultHeaders(to request: inout URLRequest) {
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue(WARPPreset.apiUserAgent, forHTTPHeaderField: "User-Agent")
        request.setValue(WARPPreset.apiClientVersion, forHTTPHeaderField: "CF-Client-Version")
    }

    private func register(publicKeyBase64: String,
                          versionIndex: Int,
                          completion: @escaping (Result<WARPRegistration, WARPGeneratorError>) -> Void) {
        guard versionIndex < WARPPreset.apiVersions.count else {
            completion(.failure(.server(status: 0, message: "все версии API (\(WARPPreset.apiVersions.joined(separator: ", "))) недоступны")))
            return
        }
        let version = WARPPreset.apiVersions[versionIndex]
        guard let url = URL(string: "\(WARPPreset.apiBaseURL)/\(version)/reg") else {
            completion(.failure(.invalidResponse("некорректный URL API")))
            return
        }

        let tosFormatter = ISO8601DateFormatter()
        tosFormatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        tosFormatter.timeZone = TimeZone(secondsFromGMT: 0)
        let body: [String: Any] = [
            "install_id": "",
            "tos": tosFormatter.string(from: Date()),
            "key": publicKeyBase64,
            "fcm_token": "",
            "type": "ios",
            "locale": "en_US"
        ]
        guard let bodyData = try? JSONSerialization.data(withJSONObject: body, options: []) else {
            completion(.failure(.configuration("не удалось сериализовать тело запроса регистрации")))
            return
        }

        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.httpBody = bodyData
        applyDefaultHeaders(to: &request)

        session.dataTask(with: request) { [weak self] data, response, error in
            guard let self = self else { return }
            if let error = error {
                completion(.failure(.network(error.localizedDescription)))
                return
            }
            let status = (response as? HTTPURLResponse)?.statusCode ?? 0
            let raw = data.flatMap { String(data: $0, encoding: .utf8) } ?? ""

            if status == 200 || status == 201 {
                guard let payload = self.unwrapPayload(data: data),
                      let id = payload["id"] as? String, !id.isEmpty,
                      let token = payload["token"] as? String, !token.isEmpty else {
                    completion(.failure(.invalidResponse("в ответе регистрации нет id или token")))
                    return
                }
                let peer = self.extractPeer(from: payload)
                let addresses = self.extractAddresses(from: payload)
                let registration = WARPRegistration(apiVersion: version,
                                                    id: id,
                                                    token: token,
                                                    peerPublicKey: peer.key,
                                                    apiEndpoint: peer.endpoint,
                                                    ipv4: addresses.v4,
                                                    ipv6: addresses.v6)
                completion(.success(registration))
                return
            }

            let message = self.errorMessage(from: data, fallback: "HTTP \(status) \(raw.prefix(200))")
            PortalLog.warning("WARP", "POST /\(version)/reg → HTTP \(status): \(message)")
            let failure = self.mapHTTPFailure(status: status, message: message)
            if status == 429 || status == 401 {
                completion(.failure(failure))
            } else {
                // Пробуем следующую версию API (устаревший путь, 404/400/5xx и т.п.).
                self.register(publicKeyBase64: publicKeyBase64, versionIndex: versionIndex + 1) { nextResult in
                    switch nextResult {
                    case .success:
                        completion(nextResult)
                    case .failure:
                        completion(.failure(failure))
                    }
                }
            }
        }.resume()
    }

    private func enableWARP(registration: WARPRegistration,
                            completion: @escaping (Result<Bool, WARPGeneratorError>) -> Void) {
        guard let encodedId = registration.id.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed),
              let url = URL(string: "\(WARPPreset.apiBaseURL)/\(registration.apiVersion)/reg/\(encodedId)") else {
            completion(.failure(.invalidResponse("некорректный URL для PATCH")))
            return
        }
        var request = URLRequest(url: url)
        request.httpMethod = "PATCH"
        request.httpBody = Data("{\"warp_enabled\":true}".utf8)
        applyDefaultHeaders(to: &request)
        request.setValue("Bearer \(registration.token)", forHTTPHeaderField: "Authorization")

        session.dataTask(with: request) { [weak self] data, response, error in
            if let error = error {
                completion(.failure(.network(error.localizedDescription)))
                return
            }
            let status = (response as? HTTPURLResponse)?.statusCode ?? 0
            guard status == 200 || status == 204 else {
                let message = self?.errorMessage(from: data, fallback: "HTTP \(status)") ?? "HTTP \(status)"
                PortalLog.warning("WARP", "PATCH /\(registration.apiVersion)/reg/{id} → HTTP \(status): \(message)")
                completion(.failure(self?.mapHTTPFailure(status: status, message: message) ?? .server(status: status, message: message)))
                return
            }
            let payload = self?.unwrapPayload(data: data)
            let enabled = (payload?["warp_enabled"] as? Bool) ?? true
            completion(.success(enabled))
        }.resume()
    }

    private func mapHTTPFailure(status: Int, message: String) -> WARPGeneratorError {
        if status == 429 {
            return .rateLimited(message)
        }
        return .server(status: status, message: message)
    }

    // MARK: - Разбор JSON

    /// Ответ Cloudflare завёрнут в {"result": {...}, "success": true}; старые версии API могли отвечать «плоско».
    private func unwrapPayload(data: Data?) -> [String: Any]? {
        guard let data = data,
              let object = try? JSONSerialization.jsonObject(with: data, options: []),
              let root = object as? [String: Any] else { return nil }
        if let result = root["result"] as? [String: Any] {
            return result
        }
        return root
    }

    private func errorMessage(from data: Data?, fallback: String) -> String {
        guard let data = data,
              let object = try? JSONSerialization.jsonObject(with: data, options: []),
              let root = object as? [String: Any] else { return fallback }
        if let errors = root["errors"] as? [[String: Any]] {
            let messages = errors.compactMap { $0["message"] as? String }
            if !messages.isEmpty { return messages.joined(separator: "; ") }
        }
        if let errors = root["errors"] as? [String], !errors.isEmpty {
            return errors.joined(separator: "; ")
        }
        if let message = root["message"] as? String, !message.isEmpty {
            return message
        }
        return fallback
    }

    private func extractPeer(from payload: [String: Any]) -> (key: String?, endpoint: String?) {
        guard let config = payload["config"] as? [String: Any],
              let peers = config["peers"] as? [[String: Any]],
              let first = peers.first else { return (nil, nil) }
        let key = first["public_key"] as? String
        var endpoint: String?
        if let endpointDict = first["endpoint"] as? [String: Any],
           let host = endpointDict["host"] as? String,
           PortalEndpoint.canonical(host) != nil {
            endpoint = host
        }
        return (key, endpoint)
    }

    private func extractAddresses(from payload: [String: Any]) -> (v4: String?, v6: String?) {
        guard let config = payload["config"] as? [String: Any],
              let interface = config["interface"] as? [String: Any],
              let addresses = interface["addresses"] as? [String: Any] else { return (nil, nil) }
        return (addresses["v4"] as? String, addresses["v6"] as? String)
    }

    // MARK: - Сборка конфигурации

    private func buildResult(registration: WARPRegistration,
                             privateKeyBase64: String,
                             endpoint: String,
                             includeI1: Bool,
                             warpEnabled: Bool,
                             notes: [String]) throws -> WARPGenerationResult {
        guard let ipv4 = registration.ipv4.flatMap({ PortalIP.normalizedIPv4($0) }) else {
            throw WARPGeneratorError.invalidResponse("API не вернул IPv4-адрес интерфейса")
        }
        let ipv6 = registration.ipv6.flatMap { PortalIP.normalizedIPv6($0) }

        let peerKey: String
        if let rawKey = registration.peerPublicKey, let canonical = PortalKey.canonical(rawKey) {
            peerKey = canonical
        } else {
            peerKey = WARPPreset.defaultPeerPublicKey
        }

        var interface = PortalInterfaceConfiguration()
        interface.privateKey = privateKeyBase64
        var addresses = ["\(ipv4)/32"]
        if let ipv6 = ipv6 {
            addresses.append("\(ipv6)/128")
        }
        interface.addresses = addresses
        interface.dns = WARPPreset.dnsServers
        interface.mtu = WARPPreset.mtu
        interface.junkPacketCount = WARPPreset.junkPacketCount
        interface.junkPacketMinSize = WARPPreset.junkPacketMinSize
        interface.junkPacketMaxSize = WARPPreset.junkPacketMaxSize
        interface.initPacketJunkSize = WARPPreset.initPacketJunkSize
        interface.responsePacketJunkSize = WARPPreset.responsePacketJunkSize
        interface.initPacketMagicHeader = WARPPreset.magicHeaders[0]
        interface.responsePacketMagicHeader = WARPPreset.magicHeaders[1]
        interface.underloadPacketMagicHeader = WARPPreset.magicHeaders[2]
        interface.transportPacketMagicHeader = WARPPreset.magicHeaders[3]
        interface.specialJunk1 = includeI1 ? WARPPreset.quicSignature : nil

        var peer = PortalPeerConfiguration()
        peer.publicKey = peerKey
        peer.allowedIPs = WARPPreset.allowedIPs
        peer.endpoint = endpoint
        peer.persistentKeepalive = WARPPreset.persistentKeepalive

        let name = "WARP " + WARPGenerator.profileDateFormatter.string(from: Date())
        var config = PortalTunnelConfiguration(name: name, interface: interface, peers: [peer])
        do {
            try config.validateForUse()
        } catch {
            throw WARPGeneratorError.configuration(error.localizedDescription)
        }
        config = config.normalized()

        return WARPGenerationResult(profileName: name,
                                    configText: config.serialized(),
                                    endpoint: endpoint,
                                    peerPublicKey: peerKey,
                                    assignedIPv4: ipv4,
                                    assignedIPv6: ipv6,
                                    includeI1: includeI1,
                                    warpEnabled: warpEnabled,
                                    notes: notes,
                                    config: config)
    }
}
