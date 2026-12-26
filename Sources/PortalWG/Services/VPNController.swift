import Foundation
import NetworkExtension

/// Ошибки управления VPN-конфигурацией.
enum VPNControllerError: LocalizedError {
    case notPrepared
    case notConnected
    case loadFailed(String)
    case saveFailed(String)
    case startFailed(String)
    case messageFailed(String)

    var errorDescription: String? {
        switch self {
        case .notPrepared:
            return "VPN-конфигурация ещё не подготовлена. Попробуйте ещё раз."
        case .notConnected:
            return "Туннель не подключён."
        case .loadFailed(let details):
            return "Не удалось загрузить настройки VPN: \(details)"
        case .saveFailed(let details):
            return "Не удалось сохранить настройки VPN: \(details)"
        case .startFailed(let details):
            return "Не удалось запустить VPN: \(details)"
        case .messageFailed(let details):
            return "Не удалось отправить сообщение туннелю: \(details)"
        }
    }
}

/// Обёртка над `NETunnelProviderManager` / `NETunnelProviderSession`.
final class VPNController {

    private(set) var manager: NETunnelProviderManager?
    var onStatusChange: ((NEVPNStatus) -> Void)?

    private var statusObserver: NSObjectProtocol?

    init() {
        statusObserver = NotificationCenter.default.addObserver(
            forName: .NEVPNStatusDidChange,
            object: nil,
            queue: .main
        ) { [weak self] notification in
            guard let self = self,
                  let connection = notification.object as? NEVPNConnection,
                  let current = self.manager,
                  connection === current.connection else { return }
            self.onStatusChange?(current.connection.status)
        }
    }

    deinit {
        if let observer = statusObserver {
            NotificationCenter.default.removeObserver(observer)
        }
    }

    var status: NEVPNStatus {
        return manager?.connection.status ?? .invalid
    }

    // MARK: - Загрузка менеджера

    private func matchingManager(in managers: [NETunnelProviderManager]) -> NETunnelProviderManager? {
        let identifier = PortalConstants.tunnelBundleIdentifier
        if let exact = managers.first(where: {
            ($0.protocolConfiguration as? NETunnelProviderProtocol)?.providerBundleIdentifier == identifier
        }) {
            return exact
        }
        return managers.first
    }

    /// Загружает существующую VPN-конфигурацию или создаёт новый менеджер (ещё не сохранённый).
    func prepare(completion: @escaping (VPNControllerError?) -> Void) {
        NETunnelProviderManager.loadAllFromPreferences { [weak self] managers, error in
            DispatchQueue.main.async {
                guard let self = self else { return }
                if let error = error {
                    completion(.loadFailed(error.localizedDescription))
                    return
                }
                let list = managers ?? []
                let selected = self.matchingManager(in: list) ?? NETunnelProviderManager()
                self.manager = selected
                completion(nil)
            }
        }
    }

    /// Перечитывает статус существующей конфигурации (при запуске приложения).
    func refreshStatus(_ completion: ((NEVPNStatus) -> Void)? = nil) {
        NETunnelProviderManager.loadAllFromPreferences { [weak self] managers, _ in
            DispatchQueue.main.async {
                guard let self = self else { return }
                let list = managers ?? []
                if let existing = self.matchingManager(in: list) {
                    self.manager = existing
                    completion?(existing.connection.status)
                } else {
                    self.manager = nil
                    completion?(.disconnected)
                }
            }
        }
    }

    // MARK: - Подключение / отключение

    /// Сохраняет конфигурацию (в providerConfiguration и в active.conf) и запускает туннель.
    func connect(profile: PortalProfile, completion: @escaping (VPNControllerError?) -> Void) {
        prepare { [weak self] error in
            guard let self = self else { return }
            if let error = error {
                completion(error)
                return
            }
            guard let manager = self.manager else {
                completion(.notPrepared)
                return
            }

            let providerProtocol = NETunnelProviderProtocol()
            providerProtocol.providerBundleIdentifier = PortalConstants.tunnelBundleIdentifier
            providerProtocol.serverAddress = PortalEndpoint.host(from: profile.endpointSummary) ?? PortalConstants.tunnelDisplayName
            providerProtocol.providerConfiguration = [
                PortalConstants.providerConfigKey: profile.configText,
                PortalConstants.providerProfileNameKey: profile.name
            ]
            providerProtocol.disconnectOnSleep = false

            manager.protocolConfiguration = providerProtocol
            manager.localizedDescription = PortalConstants.managerLocalizedDescription
            manager.isEnabled = true

            // Расширение читает active.conf из App Group как приоритетный источник.
            _ = PortalActiveConfig.write(profile.configText)

            manager.saveToPreferences { error in
                if let error = error {
                    PortalLog.error("VPN", "saveToPreferences: \(error.localizedDescription)")
                    DispatchQueue.main.async { completion(.saveFailed(error.localizedDescription)) }
                    return
                }
                manager.loadFromPreferences { error in
                    if let error = error {
                        PortalLog.error("VPN", "loadFromPreferences: \(error.localizedDescription)")
                        DispatchQueue.main.async { completion(.loadFailed(error.localizedDescription)) }
                        return
                    }
                    DispatchQueue.main.async {
                        let options: [String: NSObject] = ["activationAttemptId": UUID().uuidString as NSString]
                        do {
                            try manager.connection.startVPNTunnel(options: options)
                            PortalLog.info("VPN", "startVPNTunnel инициирован для профиля «\(profile.name)»")
                            completion(nil)
                        } catch {
                            PortalLog.error("VPN", "startVPNTunnel: \(error.localizedDescription)")
                            completion(.startFailed(error.localizedDescription))
                        }
                    }
                }
            }
        }
    }

    func disconnect() {
        if let manager = manager {
            PortalLog.info("VPN", "stopVPNTunnel")
            manager.connection.stopVPNTunnel()
            return
        }
        prepare { [weak self] _ in
            self?.manager?.connection.stopVPNTunnel()
        }
    }

    // MARK: - Сообщения расширению (handleAppMessage)

    func sendMessage(_ payload: Data, completion: @escaping (Result<Data?, VPNControllerError>) -> Void) {
        guard let manager = manager, manager.connection.status == .connected else {
            completion(.failure(.notConnected))
            return
        }
        guard let session = manager.connection as? NETunnelProviderSession else {
            PortalLog.error("VPN", "Активное подключение не является NETunnelProviderSession — сообщение расширению не отправить.")
            completion(.failure(.messageFailed("VPN-подключение не поддерживает обмен сообщениями с расширением.")))
            return
        }
        do {
            try session.sendProviderMessage(payload) { response in
                DispatchQueue.main.async {
                    completion(.success(response))
                }
            }
        } catch {
            completion(.failure(.messageFailed(error.localizedDescription)))
        }
    }

    /// Запрашивает UAPI-конфигурацию (статистику) у расширения.
    func fetchRuntimeStats(completion: @escaping (Result<PortalRuntimeStats, VPNControllerError>) -> Void) {
        sendMessage(Data([0])) { result in
            switch result {
            case .failure(let error):
                completion(.failure(error))
            case .success(let data):
                guard let data = data,
                      let text = String(data: data, encoding: .utf8),
                      !text.isEmpty else {
                    completion(.failure(.messageFailed("туннель не вернул статистику")))
                    return
                }
                completion(.success(PortalRuntimeStats.parse(uapi: text)))
            }
        }
    }

    /// Просит расширение перечитать active.conf и применить его без перезапуска.
    func reloadConfiguration(completion: @escaping (Result<Bool, VPNControllerError>) -> Void) {
        sendMessage(Data("reload".utf8)) { result in
            switch result {
            case .failure(let error):
                completion(.failure(error))
            case .success(let data):
                completion(.success(data?.first == 1))
            }
        }
    }

    /// Версия сетевого движка (amneziawg-go) из расширения.
    func backendVersion(completion: @escaping (String?) -> Void) {
        sendMessage(Data("version".utf8)) { result in
            if case .success(let data) = result,
               let data = data,
               let text = String(data: data, encoding: .utf8),
               !text.isEmpty {
                completion(text)
            } else {
                completion(nil)
            }
        }
    }

    /// Проверка доступности расширения через сообщение "ping".
    func ping(completion: @escaping (Bool) -> Void) {
        sendMessage(Data("ping".utf8)) { result in
            if case .success(let data) = result, let data = data, data == Data("pong".utf8) {
                completion(true)
            } else {
                completion(false)
            }
        }
    }
}
