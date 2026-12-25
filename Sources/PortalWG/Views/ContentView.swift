import SwiftUI
import UniformTypeIdentifiers

/// Главный экран Portal WG.
struct ContentView: View {
    @EnvironmentObject private var model: AppViewModel
    @Environment(\.scenePhase) private var scenePhase
    @State private var showImporter = false

    private let statColumns = [
        GridItem(.flexible(), spacing: 10),
        GridItem(.flexible(), spacing: 10)
    ]

    private var importTypes: [UTType] {
        var types: [UTType] = []
        if let conf = UTType(filenameExtension: "conf") {
            types.append(conf)
        }
        types.append(.plainText)
        types.append(.data)
        return types
    }

    var body: some View {
        ZStack {
            PortalBackground()
                .ignoresSafeArea()

            ScrollView(showsIndicators: false) {
                VStack(spacing: 16) {
                    header
                    connectionCard
                    statsGrid
                    quickActions
                    profilesSection
                    footer
                }
                .padding(.horizontal, 18)
                .padding(.top, 6)
                .padding(.bottom, 36)
            }
        }
        .preferredColorScheme(.dark)
        .onAppear { model.onAppear() }
        .onChange(of: scenePhase) { phase in
            if phase == .active {
                model.refreshStatus()
            }
        }
        .sheet(item: $model.route) { route in
            sheetContent(for: route)
        }
        .alert(item: $model.alert) { item in
            alertContent(for: item)
        }
        .fileImporter(isPresented: $showImporter,
                      allowedContentTypes: importTypes,
                      allowsMultipleSelection: true) { result in
            handleImportResult(result)
        }
        .overlay(alignment: .bottom) {
            toastView
        }
        .animation(.easeInOut(duration: 0.25), value: model.toast)
    }

    // MARK: - Шапка

    private var header: some View {
        HStack(spacing: 12) {
            ZStack {
                RoundedRectangle(cornerRadius: 14, style: .continuous)
                    .fill(Theme.accentGradient)
                    .frame(width: 44, height: 44)
                    .shadow(color: Theme.accent.opacity(0.45), radius: 12, x: 0, y: 6)
                Image(systemName: "network")
                    .font(.system(size: 19, weight: .bold))
                    .foregroundColor(.white)
            }
            VStack(alignment: .leading, spacing: 1) {
                Text("PORTAL")
                    .font(.system(size: 11, weight: .heavy, design: .rounded))
                    .tracking(3.5)
                    .foregroundColor(Theme.accent)
                Text("Portal WG")
                    .font(.system(size: 25, weight: .bold, design: .rounded))
                    .foregroundColor(Theme.textPrimary)
            }
            Spacer(minLength: 8)
            Button(action: { model.route = .diagnostics }) {
                Image(systemName: "waveform.path.ecg")
                    .font(.system(size: 17, weight: .semibold))
                    .foregroundColor(Theme.textSecondary)
                    .frame(width: 42, height: 42)
                    .background(Circle().fill(Theme.card.opacity(0.85)))
                    .overlay(Circle().stroke(Theme.stroke, lineWidth: 1))
            }
            .buttonStyle(.plain)
            .accessibilityLabel(Text("Диагностика"))
        }
        .padding(.top, 4)
    }

    // MARK: - Карточка подключения

    private var connectionCard: some View {
        VStack(spacing: 12) {
            HStack(spacing: 8) {
                StatusPill(status: model.vpnStatus)
                Spacer(minLength: 8)
                if let name = model.currentProfileName {
                    HStack(spacing: 5) {
                        Image(systemName: "person.crop.circle")
                            .font(.system(size: 11, weight: .semibold))
                        Text(name)
                            .font(.system(size: 12, weight: .semibold, design: .rounded))
                            .lineLimit(1)
                    }
                    .foregroundColor(Theme.textSecondary)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 6)
                    .background(Capsule().fill(Color.white.opacity(0.05)))
                }
            }
            PowerButton(status: model.vpnStatus, isBusy: model.isBusy) {
                model.toggleConnection()
            }
            .padding(.vertical, 2)
            VStack(spacing: 5) {
                Text(headline)
                    .font(.system(size: 19, weight: .bold, design: .rounded))
                    .foregroundColor(Theme.textPrimary)
                    .multilineTextAlignment(.center)
                Text(subtitle)
                    .font(.system(size: 13, weight: .medium, design: .rounded))
                    .foregroundColor(Theme.textSecondary)
                    .multilineTextAlignment(.center)
                    .lineSpacing(2)
            }
            if model.vpnStatus == .connected, let profile = model.connectedProfile ?? model.selectedProfile {
                HStack(spacing: 7) {
                    Image(systemName: "link")
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundColor(Theme.accent)
                    Text(profile.endpointSummary)
                        .font(.system(size: 12, weight: .semibold, design: .monospaced))
                        .foregroundColor(Theme.textSecondary)
                        .lineLimit(1)
                        .truncationMode(.middle)
                }
                .padding(.horizontal, 12)
                .padding(.vertical, 7)
                .background(Capsule().fill(Color.white.opacity(0.05)))
            }
        }
        .frame(maxWidth: .infinity)
        .portalCard(cornerRadius: 26, padding: 18, highlighted: model.isTunnelActive)
    }

    private var headline: String {
        if model.isBusy, let busy = model.busyMessage {
            return busy
        }
        switch model.vpnStatus {
        case .connected:
            return "Защищённое соединение активно"
        case .connecting, .reasserting:
            return "Устанавливаем соединение…"
        case .disconnecting:
            return "Отключаем туннель…"
        case .disconnected, .invalid:
            return "VPN отключён"
        @unknown default:
            return "VPN отключён"
        }
    }

    private var subtitle: String {
        if model.isBusy, let busy = model.busyMessage {
            switch busy {
            case "Подключение…":
                return "Сохраняем настройки и запускаем туннель AmneziaWG."
            case "Отключение…":
                return "Останавливаем сетевой туннель."
            default:
                return "Переключаем туннель на выбранный профиль."
            }
        }
        switch model.vpnStatus {
        case .connected:
            let duration = PortalFormat.sessionDuration(since: model.statusSince, now: model.now)
            if let handshake = model.stats?.latestHandshake {
                return "Сессия \(duration) · хендшейк \(PortalFormat.handshakeAge(handshake, now: model.now))"
            }
            return "Сессия \(duration) · ожидаем первый хендшейк…"
        case .connecting, .reasserting:
            return "Расширение VPN поднимает интерфейс. При первом запуске подтвердите добавление VPN в настройках iOS."
        case .disconnecting:
            return "Останавливаем сетевой туннель."
        case .disconnected, .invalid:
            if let name = model.currentProfileName {
                return "Нажмите кнопку, чтобы подключить профиль «\(name)»."
            }
            return "Добавьте профиль, чтобы подключиться."
        @unknown default:
            return "Нажмите кнопку, чтобы подключиться."
        }
    }

    // MARK: - Статистика

    private var statsGrid: some View {
        let connected = model.vpnStatus == .connected
        let stats = model.stats
        return LazyVGrid(columns: statColumns, spacing: 10) {
            MetricTile(icon: "arrow.down.circle.fill",
                       title: "Принято",
                       value: connected ? PortalFormat.bytes(stats?.totalRxBytes ?? 0) : "—",
                       tint: Theme.success)
            MetricTile(icon: "arrow.up.circle.fill",
                       title: "Отправлено",
                       value: connected ? PortalFormat.bytes(stats?.totalTxBytes ?? 0) : "—",
                       tint: Theme.cyan)
            MetricTile(icon: "clock.arrow.circlepath",
                       title: "Хендшейк",
                       value: connected ? PortalFormat.handshakeAge(stats?.latestHandshake, now: model.now) : "—",
                       tint: Theme.accentSecondary)
            MetricTile(icon: "timer",
                       title: "Сессия",
                       value: connected ? PortalFormat.sessionDuration(since: model.statusSince, now: model.now) : "00:00",
                       tint: Theme.warning)
        }
        .animation(.easeInOut(duration: 0.2), value: connected)
    }

    // MARK: - Быстрые действия

    private var quickActions: some View {
        HStack(spacing: 10) {
            QuickActionButton(icon: "bolt.fill",
                              title: "WARP",
                              subtitle: "Cloudflare",
                              gradient: Theme.warningGradient) {
                model.route = .warp
            }
            QuickActionButton(icon: "square.and.arrow.down",
                              title: "Импорт",
                              subtitle: ".conf / текст",
                              gradient: Theme.accentGradient) {
                showImporter = true
            }
            QuickActionButton(icon: "qrcode.viewfinder",
                              title: "QR-код",
                              subtitle: "Сканировать",
                              gradient: Theme.successGradient) {
                model.route = .scanner
            }
        }
    }

    // MARK: - Профили

    private var profilesSection: some View {
        VStack(spacing: 12) {
            PortalSectionHeader(title: "Профили",
                                subtitle: profilesSubtitle) {
                Button(action: { model.route = .newProfile }) {
                    HStack(spacing: 5) {
                        Image(systemName: "plus")
                            .font(.system(size: 11, weight: .heavy))
                        Text("Создать")
                            .font(.system(size: 12, weight: .semibold, design: .rounded))
                    }
                    .foregroundColor(.white)
                    .padding(.horizontal, 12)
                    .frame(height: 34)
                    .background(Capsule().fill(Theme.accentGradient))
                }
                .buttonStyle(.plain)
                .accessibilityLabel(Text("Создать профиль вручную"))
            }

            if model.profiles.isEmpty {
                EmptyProfilesView()
            } else {
                ForEach(model.profiles) { profile in
                    ProfileCard(profile: profile,
                                isSelected: model.selectedProfileID == profile.id,
                                isActiveConnection: isProfileActive(profile),
                                isTunnelBusy: model.isBusy || model.vpnStatus == .disconnecting,
                                onSelect: { model.selectProfile(profile.id) },
                                onConnectToggle: { toggleConnection(for: profile) },
                                onEdit: { model.route = .editProfile(profile.id) },
                                onQR: { model.route = .qr(profile.id) },
                                onShare: { model.requestShare(profile) },
                                onDelete: { model.requestDelete(profile) })
                }
            }
        }
    }

    private var profilesSubtitle: String {
        if model.profiles.isEmpty {
            return "Нет сохранённых конфигураций"
        }
        return "Сохранено: \(model.profiles.count) · нажмите на карточку, чтобы выбрать"
    }

    private func isProfileActive(_ profile: PortalProfile) -> Bool {
        return model.connectedProfileID == profile.id && model.isTunnelActive
    }

    private func toggleConnection(for profile: PortalProfile) {
        if isProfileActive(profile) {
            model.disconnectSelected()
        } else {
            model.connect(profile: profile)
        }
    }

    // MARK: - Подвал

    private var footer: some View {
        VStack(spacing: 4) {
            Text("Portal WG · ядро AmneziaWG (WireGuardKit + amneziawg-go)")
                .font(.system(size: 11, weight: .medium, design: .rounded))
                .foregroundColor(Theme.textTertiary)
            Text("\(PortalAppInfo.versionLine) · профили хранятся только на устройстве")
                .font(.system(size: 10, weight: .medium, design: .rounded))
                .foregroundColor(Theme.textTertiary.opacity(0.8))
        }
        .multilineTextAlignment(.center)
        .padding(.top, 4)
    }

    // MARK: - Всплывающее уведомление

    @ViewBuilder
    private var toastView: some View {
        if let toast = model.toast {
            Text(toast)
                .font(.system(size: 13, weight: .semibold, design: .rounded))
                .foregroundColor(Theme.textPrimary)
                .padding(.horizontal, 16)
                .padding(.vertical, 11)
                .background(Capsule().fill(Theme.cardElevated.opacity(0.98)))
                .overlay(Capsule().stroke(Theme.strokeStrong, lineWidth: 1))
                .shadow(color: Color.black.opacity(0.45), radius: 16, x: 0, y: 8)
                .padding(.horizontal, 24)
                .padding(.bottom, 22)
                .transition(.move(edge: .bottom).combined(with: .opacity))
        }
    }

    // MARK: - Листы

    @ViewBuilder
    private func sheetContent(for route: AppRoute) -> some View {
        switch route {
        case .newProfile:
            ProfileEditorView(profile: nil)
                .environmentObject(model)
        case .editProfile(let id):
            if let profile = model.profile(withID: id) {
                ProfileEditorView(profile: profile)
                    .environmentObject(model)
            } else {
                MissingContentView(message: "Профиль не найден — возможно, он был удалён.")
            }
        case .warp:
            WARPGeneratorView()
                .environmentObject(model)
        case .scanner:
            QRScannerView()
                .environmentObject(model)
        case .qr(let id):
            if let profile = model.profile(withID: id) {
                QRCodeView(profile: profile)
                    .environmentObject(model)
            } else {
                MissingContentView(message: "Профиль не найден — возможно, он был удалён.")
            }
        case .diagnostics:
            DiagnosticsView()
                .environmentObject(model)
        case .share(let url):
            ShareSheet(activityItems: [url])
                .ignoresSafeArea()
        }
    }

    // MARK: - Импорт файлов

    private func handleImportResult(_ result: Result<[URL], Error>) {
        switch result {
        case .success(let urls):
            model.importFiles(urls)
        case .failure(let error):
            let nsError = error as NSError
            if nsError.code != NSUserCancelledError {
                model.presentError(error, title: "Не удалось выбрать файл")
            }
        }
    }

    // MARK: - Алерты

    private func alertContent(for item: AlertItem) -> Alert {
        switch item.kind {
        case .message(let title, let message):
            return Alert(title: Text(title),
                         message: Text(message),
                         dismissButton: .default(Text("Понятно")))
        case .confirmDelete(let profileID, let name, let isActive):
            let text: String
            if isActive {
                text = "Профиль «\(name)» используется активным подключением. VPN будет отключён, профиль будет удалён без возможности восстановления."
            } else {
                text = "Профиль «\(name)» будет удалён без возможности восстановления."
            }
            return Alert(title: Text("Удалить профиль?"),
                         message: Text(text),
                         primaryButton: .destructive(Text("Удалить")) {
                             model.confirmDelete(profileID)
                         },
                         secondaryButton: .cancel(Text("Отмена")))
        }
    }
}

/// Заглушка для листа, если профиль исчез между открытием и отрисовкой.
struct MissingContentView: View {
    let message: String
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        ZStack {
            PortalBackground().ignoresSafeArea()
            VStack(spacing: 16) {
                Image(systemName: "exclamationmark.triangle.fill")
                    .font(.system(size: 34, weight: .semibold))
                    .foregroundColor(Theme.warning)
                Text(message)
                    .font(.system(size: 15, weight: .medium, design: .rounded))
                    .foregroundColor(Theme.textSecondary)
                    .multilineTextAlignment(.center)
                Button("Закрыть") { dismiss() }
                    .buttonStyle(PortalPrimaryButtonStyle())
                    .frame(maxWidth: 200)
            }
            .padding(28)
        }
        .preferredColorScheme(.dark)
    }
}
