import Foundation
import NetworkExtension

/// Ошибки запуска туннеля (попадают в системный журнал и в лог Portal WG).
enum PacketTunnelError: LocalizedError {
    case configurationUnavailable(String)
    case couldNotDetermineFileDescriptor
    case dnsResolutionFailure(String)
    case couldNotSetNetworkSettings(String)
    case couldNotStartBackend(Int32)
    case invalidState

    var errorDescription: String? {
        switch self {
        case .configurationUnavailable(let details):
            return "Не удалось загрузить конфигурацию туннеля. \(details)"
        case .couldNotDetermineFileDescriptor:
            return "Не удалось найти файловый дескриптор туннельного интерфейса (utun)."
        case .dnsResolutionFailure(let host):
            return "Не удалось разрешить адрес сервера: \(host)."
        case .couldNotSetNetworkSettings(let details):
            return "Не удалось применить сетевые настройки: \(details)"
        case .couldNotStartBackend(let code):
            return "Сетевой движок AmneziaWG не запустился (код \(code))."
        case .invalidState:
            return "Сетевой адаптер находится в недопустимом состоянии."
        }
    }

    var errorCode: Int {
        switch self {
        case .configurationUnavailable: return 1
        case .couldNotDetermineFileDescriptor: return 2
        case .dnsResolutionFailure: return 3
        case .couldNotSetNetworkSettings: return 4
        case .couldNotStartBackend: return 5
        case .invalidState: return 6
        }
    }

    var nsError: NSError {
        return NSError(domain: "com.custom.portalwg.tunnel",
                       code: errorCode,
                       userInfo: [NSLocalizedDescriptionKey: errorDescription ?? "Ошибка туннеля"])
    }
}

/// Packet Tunnel Provider на базе amneziawg-apple (WireGuardKit + libwg-go.a).
final class PacketTunnelProvider: NEPacketTunnelProvider {

    private lazy var adapter: WireGuardAdapter = {
        return WireGuardAdapter(with: self) { logLevel, message in
            let level: PortalLog.Level = (logLevel == .error) ? .error : .debug
            PortalLog.write(level, "WG", message)
        }
    }()

    // MARK: - Загрузка конфигурации

    private struct LoadedConfiguration {
        let configuration: TunnelConfiguration?
        let error: PacketTunnelError?
        let source: String
    }

    /// Приоритетный источник — `active.conf` в App Group; запасной — `WgQuickConfig` из providerConfiguration.
    private func loadConfiguration() -> LoadedConfiguration {
        let providerProtocol = protocolConfiguration as? NETunnelProviderProtocol
        let providerConfig = providerProtocol?.providerConfiguration
        let inlineText = providerConfig?[PortalConstants.providerConfigKey] as? String
        let name = (providerConfig?[PortalConstants.providerProfileNameKey] as? String) ?? PortalConstants.tunnelDisplayName

        var problems: [String] = []

        if let activeText = PortalActiveConfig.read() {
            do {
                let configuration = try TunnelConfiguration(fromWgQuickConfig: activeText, called: name)
                return LoadedConfiguration(configuration: configuration, error: nil, source: "active.conf")
            } catch {
                problems.append("active.conf: \(error)")
                PortalLog.warning("Tunnel", "active.conf не разобран (\(error)); пробуем WgQuickConfig из providerConfiguration.")
            }
        } else {
            let groupState = PortalPaths.isAppGroupAvailable ? "доступна" : "недоступна"
            PortalLog.debug("Tunnel", "active.conf отсутствует (App Group \(groupState)); используем providerConfiguration.")
        }

        if let text = inlineText, !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            do {
                let configuration = try TunnelConfiguration(fromWgQuickConfig: text, called: name)
                return LoadedConfiguration(configuration: configuration, error: nil, source: "providerConfiguration")
            } catch {
                problems.append("providerConfiguration: \(error)")
            }
        } else {
            problems.append("providerConfiguration: конфигурация не задана")
        }

        let details = problems.joined(separator: "; ")
        return LoadedConfiguration(configuration: nil, error: .configurationUnavailable(details), source: "нет")
    }

    private func describe(_ configuration: TunnelConfiguration) -> String {
        let interface = configuration.interface
        let addresses = interface.addresses.map { $0.stringRepresentation }.joined(separator: ", ")
        let dns = interface.dns.map { $0.stringRepresentation }.joined(separator: ", ")
        let mtu = interface.mtu.map { String($0) } ?? "авто"
        let mode = interface.junkPacketCount != nil ? "AmneziaWG" : "WireGuard"
        let peers = configuration.peers.map { peer -> String in
            let endpoint = peer.endpoint?.stringRepresentation ?? "—"
            let allowed = peer.allowedIPs.map { $0.stringRepresentation }.joined(separator: ", ")
            let keepalive = peer.persistentKeepAlive ?? "0"
            return "endpoint=\(endpoint); allowedIPs=[\(allowed)]; keepalive=\(keepalive)"
        }.joined(separator: " | ")
        return "режим=\(mode); адреса=[\(addresses)]; DNS=[\(dns)]; MTU=\(mtu); пиры: \(peers)"
    }

    private func nsError(for adapterError: WireGuardAdapterError) -> NSError {
        switch adapterError {
        case .cannotLocateTunnelFileDescriptor:
            PortalLog.error("Tunnel", "Не удалось определить файловый дескриптор туннеля (utun).")
            return PacketTunnelError.couldNotDetermineFileDescriptor.nsError
        case .setNetworkSettings(let underlying):
            PortalLog.error("Tunnel", "Ошибка setTunnelNetworkSettings: \(underlying.localizedDescription)")
            return PacketTunnelError.couldNotSetNetworkSettings(underlying.localizedDescription).nsError
        case .startWireGuardBackend(let code):
            PortalLog.error("Tunnel", "wgTurnOn вернул код ошибки \(code).")
            return PacketTunnelError.couldNotStartBackend(code).nsError
        case .invalidState:
            PortalLog.error("Tunnel", "Адаптер находится в недопустимом состоянии.")
            return PacketTunnelError.invalidState.nsError
        default:
            // Остальные ошибки адаптера (включая ошибки разрешения DNS в текущей версии WireGuardKit).
            let details = adapterError.localizedDescription
            PortalLog.error("Tunnel", "Ошибка сетевого адаптера: \(details)")
            return PacketTunnelError.dnsResolutionFailure(details).nsError
        }
    }

    // MARK: - Жизненный цикл туннеля

    override func startTunnel(options: [String: NSObject]?, completionHandler: @escaping (Error?) -> Void) {
        let groupState = PortalPaths.isAppGroupAvailable ? "доступна" : "недоступна"
        PortalLog.info("Tunnel", "startTunnel: App Group \(groupState), путь данных \(PortalPaths.dataDirectoryURL.path)")

        let loaded = loadConfiguration()
        guard let tunnelConfiguration = loaded.configuration else {
            let tunnelError = loaded.error ?? .configurationUnavailable("неизвестная ошибка")
            PortalLog.error("Tunnel", "Запуск невозможен: \(tunnelError.errorDescription ?? "ошибка")")
            completionHandler(tunnelError.nsError)
            return
        }

        PortalLog.info("Tunnel", "Конфигурация загружена из \(loaded.source): \(describe(tunnelConfiguration))")

        adapter.start(tunnelConfiguration: tunnelConfiguration) { [weak self] adapterError in
            if let adapterError = adapterError {
                let error = self?.nsError(for: adapterError) ?? PacketTunnelError.invalidState.nsError
                completionHandler(error)
                return
            }
            let interfaceName = self?.adapter.interfaceName ?? "неизвестно"
            PortalLog.info("Tunnel", "Туннель запущен, интерфейс: \(interfaceName).")
            completionHandler(nil)
        }
    }

    override func stopTunnel(with reason: NEProviderStopReason, completionHandler: @escaping () -> Void) {
        PortalLog.info("Tunnel", "stopTunnel, причина: \(reason.rawValue)")
        adapter.stop { error in
            if let error = error {
                PortalLog.error("Tunnel", "Ошибка остановки адаптера: \(error.localizedDescription)")
            } else {
                PortalLog.info("Tunnel", "Туннель остановлен.")
            }
            completionHandler()
        }
    }

    // MARK: - Сообщения приложения

    override func handleAppMessage(_ messageData: Data, completionHandler: ((Data?) -> Void)? = nil) {
        guard let completionHandler = completionHandler else { return }

        if messageData == Data([0]) || messageData == Data("stats".utf8) {
            adapter.getRuntimeConfiguration { settings in
                if let settings = settings {
                    completionHandler(settings.data(using: .utf8))
                } else {
                    PortalLog.debug("Tunnel", "Статистика недоступна: адаптер ещё не запущен.")
                    completionHandler(nil)
                }
            }
        } else if messageData == Data("reload".utf8) {
            reloadConfiguration { success in
                completionHandler(Data([success ? 1 : 0]))
            }
        } else if messageData == Data("version".utf8) {
            completionHandler(Data(WireGuardAdapter.backendVersion.utf8))
        } else if messageData == Data("ping".utf8) {
            completionHandler(Data("pong".utf8))
        } else {
            PortalLog.warning("Tunnel", "Неизвестное сообщение приложения (\(messageData.count) байт).")
            completionHandler(nil)
        }
    }

    /// Перечитывает `active.conf` и применяет конфигурацию без перезапуска туннеля.
    private func reloadConfiguration(completion: @escaping (Bool) -> Void) {
        let loaded = loadConfiguration()
        guard let tunnelConfiguration = loaded.configuration else {
            PortalLog.error("Tunnel", "Перезагрузка конфигурации не удалась: \(loaded.error?.errorDescription ?? "конфигурация недоступна").")
            completion(false)
            return
        }
        PortalLog.info("Tunnel", "Перезагрузка конфигурации из \(loaded.source): \(describe(tunnelConfiguration))")
        adapter.update(tunnelConfiguration: tunnelConfiguration) { error in
            if let error = error {
                PortalLog.error("Tunnel", "Не удалось применить конфигурацию: \(error.localizedDescription)")
                completion(false)
            } else {
                PortalLog.info("Tunnel", "Конфигурация применена без перезапуска туннеля.")
                completion(true)
            }
        }
    }
}
