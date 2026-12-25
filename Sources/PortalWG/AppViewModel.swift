import Foundation
import Combine
import NetworkExtension
import UIKit

/// Маршруты листов, открываемых из главного экрана.
enum AppRoute: Identifiable {
    case newProfile
    case editProfile(UUID)
    case warp
    case scanner
    case qr(UUID)
    case diagnostics
    case share(URL)

    var id: String {
        switch self {
        case .newProfile:
            return "newProfile"
        case .editProfile(let id):
            return "editProfile-\(id.uuidString)"
        case .warp:
            return "warp"
        case .scanner:
            return "scanner"
        case .qr(let id):
            return "qr-\(id.uuidString)"
        case .diagnostics:
            return "diagnostics"
        case .share(let url):
            return "share-\(url.lastPathComponent)"
        }
    }
}

/// Единый элемент для `.alert(item:)` главного экрана.
struct AlertItem: Identifiable {
    enum Kind {
        case message(title: String, message: String)
        case confirmDelete(profileID: UUID, name: String, isActive: Bool)
    }

    let id = UUID()
    let kind: Kind

    static func message(_ title: String, _ message: String) -> AlertItem {
        return AlertItem(kind: .message(title: title, message: message))
    }
}

/// Состояние приложения: профили, VPN, статистика, импорт/экспорт, WARP и навигация по листам.
final class AppViewModel: ObservableObject {

    // MARK: - Опубликованное состояние

    @Published private(set) var profiles: [PortalProfile] = []
    @Published private(set) var selectedProfileID: UUID?
    @Published private(set) var vpnStatus: NEVPNStatus = .invalid
    @Published private(set) var stats: PortalRuntimeStats?
    @Published private(set) var statusSince: Date?
    @Published private(set) var connectedProfileID: UUID?
    @Published private(set) var lastError: String?
    @Published private(set) var isBusy = false
    @Published private(set) var busyMessage: String?
    @Published private(set) var now = Date()
    @Published private(set) var engineVersion: String?
    @Published var toast: String?
    @Published var alert: AlertItem?
    @Published var route: AppRoute?

    // MARK: - Приватное состояние

    private let store: PortalProfileStore
    private let vpn = VPNController()
    private var hasAppeared = false
    private var statsTimer: Timer?
    private var statsRequestInFlight = false
    private var storeObserver: NSObjectProtocol?
    private var awaitingConnection = false
    private var awaitingDisconnect = false
    private var pendingConnectProfile: PortalProfile?
    private var connectionWatchdog: DispatchWorkItem?
    private var toastWorkItem: DispatchWorkItem?

    private let connectedProfileDefaultsKey = "PortalWG.connectedProfileID"

    // MARK: - Инициализация

    init(store: PortalProfileStore = PortalProfileStore()) {
        self.store = store
        self.profiles = store.profiles
        self.selectedProfileID = store.selectedProfileID
        self.vpn.onStatusChange = { [weak self] status in
            self?.handleStatusChange(status)
        }
        self.storeObserver = NotificationCenter.default.addObserver(
            forName: PortalProfileStore.didChangeNotification,
            object: nil,
            queue: .main
        ) { [weak self] _ in
            self?.reloadFromStore()
        }
    }

    deinit {
        if let observer = storeObserver {
            NotificationCenter.default.removeObserver(observer)
        }
        statsTimer?.invalidate()
        connectionWatchdog?.cancel()
        toastWorkItem?.cancel()
    }

    // MARK: - Вычисляемые свойства

    var selectedProfile: PortalProfile? {
        guard let id = selectedProfileID else { return nil }
        return profiles.first { $0.id == id }
    }

    var connectedProfile: PortalProfile? {
        guard let id = connectedProfileID else { return nil }
        return profiles.first { $0.id == id }
    }

    /// Имя профиля для карточки подключения: активный, иначе выбранный.
    var currentProfileName: String? {
        if let connected = connectedProfile, isTunnelActive { return connected.name }
        return selectedProfile?.name
    }

    var isTunnelActive: Bool {
        switch vpnStatus {
        case .connected, .connecting, .reasserting, .disconnecting:
            return true
        default:
            return false
        }
    }

    var isConnected: Bool {
        return vpnStatus == .connected
    }

    var isConnecting: Bool {
        return vpnStatus == .connecting || vpnStatus == .reasserting
    }

    var canToggleConnection: Bool {
        if isBusy { return false }
        return vpnStatus != .disconnecting
    }

    func profile(withID id: UUID) -> PortalProfile? {
        return profiles.first { $0.id == id }
    }

    // MARK: - Жизненный цикл

    func onAppear() {
        guard !hasAppeared else { return }
        hasAppeared = true
        PortalLog.info("App", "Запуск Portal WG; App Group \(PortalPaths.isAppGroupAvailable ? "доступна" : "недоступна")")
        refreshStatus()
    }

    func refreshStatus() {
        vpn.refreshStatus { [weak self] status in
            self?.handleStatusChange(status)
        }
    }

    private func reloadFromStore() {
        profiles = store.profiles
        selectedProfileID = store.selectedProfileID
    }

    // MARK: - Подключение

    func toggleConnection() {
        guard !isBusy else { return }
        switch vpnStatus {
        case .connected, .connecting, .reasserting:
            disconnectSelected()
        case .disconnecting:
            break
        default:
            connectSelected()
        }
    }

    func connectSelected() {
        guard let profile = selectedProfile else {
            alert = AlertItem.message("Профиль не выбран",
                                      "Сначала добавьте профиль: сгенерируйте Cloudflare WARP, импортируйте файл .conf или QR-код либо создайте конфигурацию вручную.")
            return
        }
        connect(profile: profile)
    }

    /// Подключает профиль. Если туннель уже активен — сначала отключает его и переподключается на новый профиль.
    func connect(profile: PortalProfile) {
        guard !isBusy else { return }
        if isTunnelActive {
            PortalLog.info("VPN", "Переподключение на профиль «\(profile.name)»")
            pendingConnectProfile = profile
            awaitingConnection = false
            awaitingDisconnect = false
            cancelConnectionWatchdog()
            setBusy(true, "Переподключение…")
            vpn.disconnect()

            let pendingID = profile.id
            DispatchQueue.main.asyncAfter(deadline: .now() + 3.0) { [weak self] in
                guard let self = self, self.pendingConnectProfile?.id == pendingID, !self.awaitingConnection else { return }
                let liveStatus = self.vpn.status
                if liveStatus == .disconnected || liveStatus == .invalid {
                    let pending = self.pendingConnectProfile
                    self.pendingConnectProfile = nil
                    if let pending = pending { self.beginConnect(pending) }
                    return
                }
                // Страховка: если расширение так и не сообщило об отключении — не оставляем интерфейс в занятом состоянии.
                DispatchQueue.main.asyncAfter(deadline: .now() + 9.0) { [weak self] in
                    guard let self = self, self.pendingConnectProfile?.id == pendingID else { return }
                    self.pendingConnectProfile = nil
                    self.awaitingDisconnect = false
                    self.setBusy(false, nil)
                    self.alert = AlertItem.message("Не удалось переключить профиль",
                                                   "Туннель не отключился для переподключения. Попробуйте отключить VPN вручную и подключиться снова.")
                }
            }
            return
        }
        beginConnect(profile)
    }

    private func beginConnect(_ profile: PortalProfile) {
        pendingConnectProfile = nil
        awaitingDisconnect = false
        connectedProfileID = profile.id
        rememberConnectedProfile(profile.id)
        statusSince = Date()
        now = Date()
        lastError = nil
        awaitingConnection = true
        setBusy(true, "Подключение…")
        PortalLog.info("VPN", "Подключение профиля «\(profile.name)» (\(profile.endpointSummary))")
        scheduleConnectionWatchdog()
        vpn.connect(profile: profile) { [weak self] error in
            guard let self = self else { return }
            if let error = error {
                if self.awaitingConnection {
                    self.awaitingConnection = false
                    self.cancelConnectionWatchdog()
                    self.setBusy(false, nil)
                    self.connectedProfileID = nil
                    self.rememberConnectedProfile(nil)
                    self.statusSince = nil
                }
                self.lastError = error.localizedDescription
                PortalLog.error("VPN", "Не удалось подключиться: \(error.localizedDescription)")
                self.alert = AlertItem.message("Не удалось подключиться", error.localizedDescription)
            }
        }
    }

    func disconnectSelected() {
        pendingConnectProfile = nil
        if awaitingConnection {
            awaitingConnection = false
            cancelConnectionWatchdog()
        }
        switch vpnStatus {
        case .connected, .connecting, .reasserting:
            awaitingDisconnect = true
            setBusy(true, "Отключение…")
            PortalLog.info("VPN", "Отключение по запросу пользователя")
            vpn.disconnect()
        case .disconnecting:
            awaitingDisconnect = true
            setBusy(true, "Отключение…")
        default:
            if isBusy { setBusy(false, nil) }
        }
    }

    private func setBusy(_ busy: Bool, _ message: String?) {
        isBusy = busy
        busyMessage = message
    }

    // MARK: - Наблюдение за статусом

    private func handleStatusChange(_ status: NEVPNStatus) {
        let previous = vpnStatus
        vpnStatus = status
        now = Date()

        switch status {
        case .connected:
            awaitingDisconnect = false
            if awaitingConnection {
                awaitingConnection = false
                cancelConnectionWatchdog()
                setBusy(false, nil)
            }
            if statusSince == nil { statusSince = Date() }
            if connectedProfileID == nil {
                connectedProfileID = rememberedConnectedProfile()
                    ?? selectedProfileID
            }
            if connectedProfileID != nil {
                rememberConnectedProfile(connectedProfileID)
            }
            startStatsTimer()
            fetchStats()
            refreshEngineVersion()
            if previous != .connected {
                PortalLog.info("VPN", "Туннель подключён")
                showToast("VPN подключён")
            }

        case .connecting, .reasserting:
            if previous == .disconnected || previous == .invalid || statusSince == nil {
                statusSince = Date()
            }
            startStatsTimer()

        case .disconnecting:
            break

        case .disconnected, .invalid:
            let wasAttempting = awaitingConnection
            awaitingConnection = false
            cancelConnectionWatchdog()

            if awaitingDisconnect {
                awaitingDisconnect = false
                setBusy(false, nil)
            }
            if wasAttempting {
                setBusy(false, nil)
                connectedProfileID = nil
                rememberConnectedProfile(nil)
                statusSince = nil
                let message = "Расширение VPN завершилось, не установив соединение. Чаще всего причина — отсутствие entitlement Network Extension у подписи (бесплатный Apple ID не подходит) или ошибка в конфигурации. Подробности — в журнале раздела «Диагностика»."
                lastError = message
                PortalLog.error("VPN", "Туннель завершился до подключения")
                alert = AlertItem.message("Туннель не запустился", message)
            }

            stopStatsTimer()
            stats = nil
            engineVersion = nil
            statusSince = nil

            if pendingConnectProfile == nil {
                connectedProfileID = nil
                rememberConnectedProfile(nil)
                if isBusy && busyMessage == "Переподключение…" {
                    setBusy(false, nil)
                }
            }
            if let pending = pendingConnectProfile {
                pendingConnectProfile = nil
                beginConnect(pending)
            }

        @unknown default:
            break
        }
    }

    // MARK: - Watchdog подключения

    private func scheduleConnectionWatchdog() {
        cancelConnectionWatchdog()
        let work = DispatchWorkItem { [weak self] in
            guard let self = self, self.awaitingConnection else { return }
            self.awaitingConnection = false
            self.connectionWatchdog = nil
            self.setBusy(false, nil)
            self.connectedProfileID = nil
            self.rememberConnectedProfile(nil)
            self.statusSince = nil
            self.stopStatsTimer()
            let message = "Туннель не подключился за 35 секунд. Откройте раздел «Диагностика» и проверьте журнал."
            self.lastError = message
            self.alert = AlertItem.message("Туннель не запустился", message)
            if self.isTunnelActive {
                self.vpn.disconnect()
            }
        }
        connectionWatchdog = work
        DispatchQueue.main.asyncAfter(deadline: .now() + 35, execute: work)
    }

    private func cancelConnectionWatchdog() {
        connectionWatchdog?.cancel()
        connectionWatchdog = nil
    }

    // MARK: - Память об активном профиле

    private func rememberConnectedProfile(_ id: UUID?) {
        if let id = id {
            UserDefaults.standard.set(id.uuidString, forKey: connectedProfileDefaultsKey)
        } else {
            UserDefaults.standard.removeObject(forKey: connectedProfileDefaultsKey)
        }
    }

    private func rememberedConnectedProfile() -> UUID? {
        guard let raw = UserDefaults.standard.string(forKey: connectedProfileDefaultsKey),
              let id = UUID(uuidString: raw),
              profile(withID: id) != nil else { return nil }
        return id
    }

    // MARK: - Статистика

    private func startStatsTimer() {
        guard statsTimer == nil else { return }
        let timer = Timer(timeInterval: 1.0, repeats: true) { [weak self] _ in
            self?.tick()
        }
        RunLoop.main.add(timer, forMode: .common)
        statsTimer = timer
    }

    private func stopStatsTimer() {
        statsTimer?.invalidate()
        statsTimer = nil
        statsRequestInFlight = false
    }

    private func tick() {
        now = Date()
        if vpnStatus == .connected {
            fetchStats()
        }
    }

    private func fetchStats() {
        guard !statsRequestInFlight, vpnStatus == .connected else { return }
        statsRequestInFlight = true
        vpn.fetchRuntimeStats { [weak self] result in
            guard let self = self else { return }
            self.statsRequestInFlight = false
            if case .success(let value) = result {
                self.stats = value
            }
        }
    }

    func refreshEngineVersion() {
        guard vpnStatus == .connected else {
            engineVersion = nil
            return
        }
        vpn.backendVersion { [weak self] version in
            guard let self = self, self.vpnStatus == .connected else { return }
            self.engineVersion = version
        }
    }

    // MARK: - Профили

    func selectProfile(_ id: UUID) {
        guard selectedProfileID != id else { return }
        store.selectProfile(id: id)
        reloadFromStore()
        if let profile = profile(withID: id) {
            PortalLog.info("Profiles", "Выбран профиль «\(profile.name)»")
        }
    }

    /// Сохраняет профиль из редактора. Возвращает сохранённый профиль или nil (ошибка уже показана).
    @discardableResult
    func saveProfile(editingID: UUID?, name: String, configText: String, source: PortalProfileSource = .manual) -> PortalProfile? {
        do {
            let profile: PortalProfile
            if let editingID = editingID {
                profile = try store.updateProfile(id: editingID, name: name, configText: configText)
            } else {
                let base = name.trimmingCharacters(in: .whitespacesAndNewlines)
                let finalName = store.uniqueName(basedOn: base.isEmpty ? "Профиль" : base)
                profile = try store.addProfile(name: finalName, configText: configText, source: source)
            }
            reloadFromStore()
            PortalLog.info("Profiles", "Сохранён профиль «\(profile.name)» (\(profile.endpointSummary), пиров: \(profile.peerCount))")
            return profile
        } catch {
            presentError(error, title: "Не удалось сохранить профиль")
            return nil
        }
    }

    func requestDelete(_ profile: PortalProfile) {
        let active = connectedProfileID == profile.id && isTunnelActive
        alert = AlertItem(kind: .confirmDelete(profileID: profile.id, name: profile.name, isActive: active))
    }

    func confirmDelete(_ id: UUID) {
        if pendingConnectProfile?.id == id {
            pendingConnectProfile = nil
        }
        if connectedProfileID == id && isTunnelActive {
            disconnectSelected()
        }
        store.deleteProfile(id: id)
        reloadFromStore()
        PortalLog.info("Profiles", "Удалён профиль \(id.uuidString)")
        showToast("Профиль удалён")
    }

    // MARK: - Импорт

    func importFiles(_ urls: [URL]) {
        let files = urls.filter { $0.isFileURL }
        guard !files.isEmpty else { return }
        var imported: [PortalProfile] = []
        var failures: [String] = []

        for url in files {
            let scoped = url.startAccessingSecurityScopedResource()
            defer {
                if scoped { url.stopAccessingSecurityScopedResource() }
            }
            do {
                let data = try Data(contentsOf: url)
                let text = try decodeText(from: data)
                let rawName = url.deletingPathExtension().lastPathComponent.trimmingCharacters(in: .whitespacesAndNewlines)
                let baseName = rawName.isEmpty ? "Импорт" : rawName
                let profile = try store.addProfile(name: store.uniqueName(basedOn: baseName), configText: text, source: .imported)
                imported.append(profile)
                PortalLog.info("Import", "Импортирован профиль «\(profile.name)» из \(url.lastPathComponent)")
            } catch {
                failures.append("\(url.lastPathComponent): \(error.localizedDescription)")
                PortalLog.warning("Import", "Не удалось импортировать \(url.lastPathComponent): \(error.localizedDescription)")
            }
        }

        reloadFromStore()

        if imported.isEmpty && failures.isEmpty { return }
        var lines: [String] = []
        if !imported.isEmpty {
            if imported.count == 1 {
                lines.append("Профиль «\(imported[0].name)» сохранён и выбран.")
            } else {
                lines.append("Импортировано профилей: \(imported.count). Выбран «\(imported.last?.name ?? "")».")
            }
        }
        if !failures.isEmpty {
            if !lines.isEmpty { lines.append("") }
            lines.append("Не удалось импортировать (\(failures.count)):")
            lines.append(contentsOf: failures)
        }
        alert = AlertItem.message(failures.isEmpty ? "Импорт завершён" : "Импорт завершён с ошибками",
                                  lines.joined(separator: "\n"))
    }

    private func decodeText(from data: Data) throws -> String {
        guard data.count <= 1_000_000 else {
            throw PortalConfigError.structure("Файл слишком большой (более 1 МБ) — это не похоже на конфигурацию .conf.")
        }
        if let text = String(data: data, encoding: .utf8) { return text }
        if let text = String(data: data, encoding: .utf16) { return text }
        if let text = String(data: data, encoding: .windowsCP1251) { return text }
        if let text = String(data: data, encoding: .isoLatin1) { return text }
        throw PortalConfigError.structure("Не удалось определить кодировку текста файла.")
    }

    /// Обработка внешних ссылок: `portalwg://import?data=...` и файлов, открытых через «Поделиться»/«Открыть в…».
    func handleIncomingURL(_ url: URL) {
        if url.isFileURL {
            importFiles([url])
            return
        }
        guard url.scheme?.lowercased() == PortalConstants.urlScheme else { return }
        guard let text = QRCodeService.decodePayload(url.absoluteString) else {
            alert = AlertItem.message("Ссылка не распознана",
                                      "Ожидается ссылка вида portalwg://import?data=<конфигурация в base64url>.")
            return
        }
        importConfigText(text, name: "Импорт по ссылке", source: .qr, successTitle: "Профиль импортирован")
    }

    /// Импорт из QR-сканера: закрывает сканер и показывает результат после его исчезновения.
    func importScannedPayload(_ raw: String) {
        route = nil
        guard let text = QRCodeService.decodePayload(raw) else {
            presentLater(title: "QR-код не распознан",
                         message: "В коде нет конфигурации WireGuard/AmneziaWG. Ожидается текст .conf, base64 или ссылка portalwg://import?data=….")
            return
        }
        do {
            let profile = try store.addProfile(name: store.uniqueName(basedOn: "Импорт QR"), configText: text, source: .qr)
            reloadFromStore()
            PortalLog.info("Import", "Профиль «\(profile.name)» импортирован из QR-кода")
            presentLater(title: "Профиль импортирован",
                         message: "Профиль «\(profile.name)» сохранён и выбран.\nЭндпоинт: \(profile.endpointSummary)\nПиров: \(profile.peerCount).")
        } catch {
            presentLater(title: "Конфигурация не принята", message: error.localizedDescription)
        }
    }

    @discardableResult
    func importConfigText(_ text: String,
                          name: String,
                          source: PortalProfileSource,
                          successTitle: String = "Профиль добавлен",
                          successDelay: TimeInterval = 0,
                          showSuccessAlert: Bool = true) -> PortalProfile? {
        do {
            let profile = try store.addProfile(name: store.uniqueName(basedOn: name), configText: text, source: source)
            reloadFromStore()
            PortalLog.info("Profiles", "Добавлен профиль «\(profile.name)» (\(source.rawValue))")
            if showSuccessAlert {
                let message = "Профиль «\(profile.name)» сохранён и выбран.\nЭндпоинт: \(profile.endpointSummary)\nПиров: \(profile.peerCount)."
                if successDelay > 0 {
                    presentLater(title: successTitle, message: message, delay: successDelay)
                } else {
                    alert = AlertItem.message(successTitle, message)
                }
            }
            return profile
        } catch {
            presentError(error, title: "Конфигурация не принята")
            return nil
        }
    }

    // MARK: - WARP

    /// Сохраняет результат генерации WARP в профили; при `connect == true` запускает туннель.
    func saveWARPResult(_ result: WARPGenerationResult, connect: Bool) {
        do {
            let profile = try store.addProfile(name: store.uniqueName(basedOn: result.profileName),
                                               configText: result.configText,
                                               source: .warp)
            reloadFromStore()
            PortalLog.info("WARP", "Сохранён профиль «\(profile.name)» (эндпоинт \(result.endpoint))")
            route = nil
            if connect {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) { [weak self] in
                    self?.connect(profile: profile)
                }
            } else {
                let message = "Профиль «\(profile.name)» сохранён и выбран.\nЭндпоинт: \(profile.endpointSummary)\nСигнатура I1: \(result.includeI1 ? "включена" : "отключена")."
                presentLater(title: "Профиль WARP добавлен", message: message, delay: 0.45)
            }
        } catch {
            presentError(error, title: "Не удалось сохранить профиль WARP")
        }
    }

    // MARK: - Экспорт и буфер обмена

    /// Сохраняет канонический `.conf` во временный файл для передачи через Share Sheet.
    func makeShareFile(for profile: PortalProfile) -> URL? {
        do {
            let directory = FileManager.default.temporaryDirectory.appendingPathComponent("PortalWGExport", isDirectory: true)
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true, attributes: nil)
            let url = directory.appendingPathComponent(sanitizedFileName(profile.name) + ".conf")
            try profile.configText.write(to: url, atomically: true, encoding: .utf8)
            return url
        } catch {
            presentError(error, title: "Не удалось подготовить файл")
            return nil
        }
    }

    func requestShare(_ profile: PortalProfile) {
        if let url = makeShareFile(for: profile) {
            route = .share(url)
        }
    }

    private func sanitizedFileName(_ name: String) -> String {
        let allowed = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_ ")
        let filtered = name.unicodeScalars
            .map { allowed.contains($0) ? String($0) : "_" }
            .joined()
            .trimmingCharacters(in: .whitespacesAndNewlines)
        let base = filtered.isEmpty ? "PortalWG" : filtered
        return String(base.prefix(48)).replacingOccurrences(of: " ", with: "_")
    }

    func copyToPasteboard(_ text: String, toast message: String) {
        UIPasteboard.general.string = text
        showToast(message)
    }

    // MARK: - Диагностика

    func reloadSelectedProfileInTunnel() {
        guard vpnStatus == .connected else {
            alert = AlertItem.message("Туннель не подключён",
                                      "Применить профиль без перезапуска можно только при активном подключении.")
            return
        }
        guard let profile = selectedProfile else {
            alert = AlertItem.message("Профиль не выбран", "Выберите профиль в списке на главном экране.")
            return
        }
        guard PortalActiveConfig.write(profile.configText) else {
            alert = AlertItem.message("Не удалось записать конфигурацию",
                                      "Файл active.conf недоступен для записи. Проверьте настройки App Group.")
            return
        }
        PortalLog.info("VPN", "Применение профиля «\(profile.name)» без перезапуска туннеля")
        vpn.reloadConfiguration { [weak self] result in
            guard let self = self else { return }
            switch result {
            case .success(true):
                self.connectedProfileID = profile.id
                self.rememberConnectedProfile(profile.id)
                self.alert = AlertItem.message("Конфигурация применена",
                                               "Туннель переключён на профиль «\(profile.name)» без перезапуска.")
            case .success(false):
                self.alert = AlertItem.message("Не удалось применить конфигурацию",
                                               "Расширение отклонило новую конфигурацию. Подробности — в журнале ниже. Попробуйте переподключиться.")
            case .failure(let error):
                self.alert = AlertItem.message("Не удалось применить конфигурацию", error.localizedDescription)
            }
        }
    }

    func pingExtension() {
        guard vpnStatus == .connected else {
            alert = AlertItem.message("Туннель не подключён",
                                      "Проверить сетевое расширение можно только при активном подключении.")
            return
        }
        vpn.ping { [weak self] ok in
            if ok {
                self?.alert = AlertItem.message("Расширение на связи", "PacketTunnelProvider ответил на проверочное сообщение.")
            } else {
                self?.alert = AlertItem.message("Расширение не ответило",
                                                "Проверьте журнал ниже и при необходимости переподключите VPN.")
            }
        }
    }

    // MARK: - Вспомогательные методы интерфейса

    func presentError(_ error: Error, title: String) {
        alert = AlertItem.message(title, error.localizedDescription)
    }

    func presentLater(title: String, message: String, delay: TimeInterval = 0.5) {
        DispatchQueue.main.asyncAfter(deadline: .now() + delay) { [weak self] in
            self?.alert = AlertItem.message(title, message)
        }
    }

    func showToast(_ message: String) {
        toastWorkItem?.cancel()
        toast = message
        let work = DispatchWorkItem { [weak self] in
            if self?.toast == message {
                self?.toast = nil
            }
        }
        toastWorkItem = work
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.4, execute: work)
    }
}
