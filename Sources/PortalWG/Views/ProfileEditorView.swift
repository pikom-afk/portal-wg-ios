import SwiftUI
import UIKit

/// Разбивает ввод пользователя (запятые, пробелы, переводы строк) на список значений.
private func portalSplitTokens(_ raw: String) -> [String] {
    let separators = CharacterSet(charactersIn: ", \t\r\n")
    return raw.components(separatedBy: separators)
        .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
        .filter { !$0.isEmpty }
}

/// Поле ввода с подписью и подсказкой.
struct PortalField: View {
    let title: String
    var placeholder: String = ""
    @Binding var text: String
    var keyboard: UIKeyboardType = .default
    var hint: String? = nil
    var monospaced: Bool = true

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title)
                .font(.system(size: 11, weight: .bold, design: .rounded))
                .tracking(0.4)
                .foregroundColor(Theme.textSecondary)
            TextField(placeholder, text: $text)
                .font(.system(size: 13, weight: .medium, design: monospaced ? .monospaced : .rounded))
                .foregroundColor(Theme.textPrimary)
                .keyboardType(keyboard)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled(true)
                .padding(.horizontal, 12)
                .frame(minHeight: 42)
                .background(
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .fill(Theme.field)
                )
                .overlay(
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .stroke(Theme.stroke, lineWidth: 1)
                )
            if let hint = hint, !hint.isEmpty {
                Text(hint)
                    .font(.system(size: 10, weight: .medium, design: .rounded))
                    .foregroundColor(Theme.textTertiary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}

/// Многострочное поле ввода (моноширинный шрифт).
struct PortalTextArea: View {
    let title: String
    var placeholder: String = ""
    @Binding var text: String
    var height: CGFloat = 80
    var hint: String? = nil

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title)
                .font(.system(size: 11, weight: .bold, design: .rounded))
                .tracking(0.4)
                .foregroundColor(Theme.textSecondary)
            ZStack(alignment: .topLeading) {
                if text.isEmpty && !placeholder.isEmpty {
                    Text(placeholder)
                        .font(.system(size: 13, weight: .medium, design: .monospaced))
                        .foregroundColor(Theme.textTertiary.opacity(0.6))
                        .padding(.horizontal, 10)
                        .padding(.vertical, 9)
                        .allowsHitTesting(false)
                }
                TextEditor(text: $text)
                    .font(.system(size: 13, weight: .medium, design: .monospaced))
                    .foregroundColor(Theme.textPrimary)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled(true)
                    .padding(.horizontal, 3)
                    .padding(.vertical, 1)
                    .frame(height: height)
            }
            .background(
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .fill(Theme.field)
            )
            .overlay(
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .stroke(Theme.stroke, lineWidth: 1)
            )
            if let hint = hint, !hint.isEmpty {
                Text(hint)
                    .font(.system(size: 10, weight: .medium, design: .rounded))
                    .foregroundColor(Theme.textTertiary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}

/// Редактор профиля: форма по всем полям конфигурации и вкладка с полным текстом `.conf`.
struct ProfileEditorView: View {

    enum EditorMode: String, CaseIterable, Identifiable {
        case form
        case config

        var id: String { rawValue }

        var title: String {
            switch self {
            case .form:
                return "Форма"
            case .config:
                return "Конфиг"
            }
        }
    }

    private struct PeerDraft: Identifiable, Equatable {
        let id: UUID
        var publicKey: String
        var presharedKey: String
        var allowedIPsText: String
        var endpoint: String
        var persistentKeepalive: String

        init(id: UUID = UUID(), peer: PortalPeerConfiguration = PortalPeerConfiguration()) {
            self.id = id
            self.publicKey = peer.publicKey
            self.presharedKey = peer.presharedKey ?? ""
            self.allowedIPsText = peer.allowedIPs.joined(separator: ", ")
            self.endpoint = peer.endpoint ?? ""
            self.persistentKeepalive = peer.persistentKeepalive ?? ""
        }

        func toPeer() -> PortalPeerConfiguration {
            var peer = PortalPeerConfiguration()
            peer.publicKey = publicKey.trimmingCharacters(in: .whitespacesAndNewlines)
            peer.presharedKey = PortalValue.nonEmpty(presharedKey)
            peer.allowedIPs = portalSplitTokens(allowedIPsText)
            peer.endpoint = PortalValue.nonEmpty(endpoint)
            peer.persistentKeepalive = PortalValue.nonEmpty(persistentKeepalive)
            return peer
        }
    }

    let profile: PortalProfile?

    @EnvironmentObject private var model: AppViewModel
    @Environment(\.dismiss) private var dismiss

    @State private var mode: EditorMode = .form
    @State private var name: String = ""
    @State private var interfaceDraft = PortalInterfaceConfiguration()
    @State private var addressesText: String = ""
    @State private var dnsText: String = ""
    @State private var peerDrafts: [PeerDraft] = []
    @State private var configText: String = ""
    @State private var formError: String?
    @State private var showAdvancedExtras = false

    // MARK: - Инициализация

    init(profile: PortalProfile?) {
        self.profile = profile
        _name = State(initialValue: profile?.name ?? "")

        if let profile = profile, let config = profile.configuration {
            var iface = config.interface
            iface.addresses = []
            iface.dns = []
            iface.dnsSearch = []
            _interfaceDraft = State(initialValue: iface)
            _addressesText = State(initialValue: config.interface.addresses.joined(separator: ", "))
            _dnsText = State(initialValue: (config.interface.dns + config.interface.dnsSearch).joined(separator: ", "))
            _peerDrafts = State(initialValue: config.peers.map { PeerDraft(peer: $0) })
            _configText = State(initialValue: profile.configText)
            _mode = State(initialValue: .form)
        } else if let profile = profile {
            _peerDrafts = State(initialValue: [])
            _configText = State(initialValue: profile.configText)
            _mode = State(initialValue: .config)
        } else {
            _peerDrafts = State(initialValue: [])
            _configText = State(initialValue: "")
            _mode = State(initialValue: .form)
        }
    }

    // MARK: - Body

    var body: some View {
        ZStack {
            PortalBackground()
                .ignoresSafeArea()

            VStack(spacing: 0) {
                header
                ScrollView(showsIndicators: false) {
                    VStack(spacing: 14) {
                        modeSwitcher
                        if mode == .form {
                            nameSection
                            interfaceSection
                            obfuscationSection
                            extrasSection
                            peersSection
                        } else {
                            configSection
                        }
                    }
                    .padding(.horizontal, 18)
                    .padding(.top, 4)
                    .padding(.bottom, 24)
                }
            }
        }
        .preferredColorScheme(.dark)
        .safeAreaInset(edge: .bottom, spacing: 0) {
            bottomBar
        }
    }

    // MARK: - Шапка и переключатель режима

    private var header: some View {
        HStack(alignment: .center, spacing: 10) {
            VStack(alignment: .leading, spacing: 2) {
                Text(profile == nil ? "Новый профиль" : "Редактирование профиля")
                    .font(.system(size: 19, weight: .bold, design: .rounded))
                    .foregroundColor(Theme.textPrimary)
                Text(mode == .form ? "Все поля конфигурации WireGuard / AmneziaWG" : "Полный текст .conf в формате wg-quick")
                    .font(.system(size: 12, weight: .medium, design: .rounded))
                    .foregroundColor(Theme.textTertiary)
            }
            Spacer(minLength: 8)
            Button(action: { dismiss() }) {
                Image(systemName: "xmark")
                    .font(.system(size: 13, weight: .bold))
                    .foregroundColor(Theme.textSecondary)
                    .frame(width: 36, height: 36)
                    .background(Circle().fill(Theme.card.opacity(0.9)))
                    .overlay(Circle().stroke(Theme.stroke, lineWidth: 1))
            }
            .buttonStyle(.plain)
            .accessibilityLabel(Text("Закрыть редактор"))
        }
        .padding(.horizontal, 18)
        .padding(.top, 18)
        .padding(.bottom, 12)
    }

    private var modeSwitcher: some View {
        HStack(spacing: 4) {
            ForEach(EditorMode.allCases) { item in
                Button(action: { switchMode(to: item) }) {
                    Text(item.title)
                        .font(.system(size: 13, weight: .semibold, design: .rounded))
                        .foregroundColor(mode == item ? Color.white : Theme.textSecondary)
                        .frame(maxWidth: .infinity)
                        .frame(height: 36)
                        .background(
                            ZStack {
                                if mode == item {
                                    RoundedRectangle(cornerRadius: 11, style: .continuous)
                                        .fill(Theme.accentGradient)
                                }
                            }
                        )
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(mode == item ? .isSelected : [])
            }
        }
        .padding(4)
        .background(
            RoundedRectangle(cornerRadius: 15, style: .continuous)
                .fill(Theme.card.opacity(0.82))
        )
        .overlay(
            RoundedRectangle(cornerRadius: 15, style: .continuous)
                .stroke(Theme.stroke, lineWidth: 1)
        )
    }

    // MARK: - Секции формы

    private var nameSection: some View {
        editorSection(title: "Название", icon: "tag.fill", tint: Theme.accent) {
            PortalField(title: "Имя профиля",
                        placeholder: "Например, WARP или Домашний сервер",
                        text: $name,
                        monospaced: false)
        }
    }

    private var interfaceSection: some View {
        editorSection(title: "Интерфейс", icon: "network", tint: Theme.accent) {
            PortalField(title: "PrivateKey",
                        placeholder: "Base64, 44 символа",
                        text: $interfaceDraft.privateKey,
                        hint: "Закрытый ключ Curve25519. Хранится только на устройстве и никуда не отправляется.")
            PortalTextArea(title: "Address",
                           placeholder: "172.16.0.2/32, 2606:4700:110:…/128",
                           text: $addressesText,
                           height: 58,
                           hint: "Через запятую или с новой строки. Без маски IPv4 получит /32, IPv6 — /128.")
            PortalTextArea(title: "DNS",
                           placeholder: "1.1.1.1, 1.0.0.1, 2606:4700:4700::1111",
                           text: $dnsText,
                           height: 58,
                           hint: "IP-адреса серверов и/или домены поиска через запятую.")
            HStack(spacing: 10) {
                PortalField(title: "MTU",
                            placeholder: "1280",
                            text: optionalBinding(\.mtu),
                            keyboard: .numberPad)
                PortalField(title: "ListenPort",
                            placeholder: "не задан",
                            text: optionalBinding(\.listenPort),
                            keyboard: .numberPad)
            }
        }
    }

    private var obfuscationSection: some View {
        editorSection(title: "Обфускация AmneziaWG", icon: "lock.shield.fill", tint: Theme.accentSecondary) {
            Text("Jc / Jmin / Jmax — параметры мусорных пакетов, S1–S4 — их размеры, H1–H4 — магические заголовки, I1–I5 — специальные пакеты. Для обычного WireGuard оставьте поля пустыми.")
                .font(.system(size: 11, weight: .medium, design: .rounded))
                .foregroundColor(Theme.textTertiary)
                .fixedSize(horizontal: false, vertical: true)

            HStack(spacing: 10) {
                PortalField(title: "Jc", placeholder: "0–128", text: optionalBinding(\.junkPacketCount), keyboard: .numberPad)
                PortalField(title: "Jmin", placeholder: "0–1280", text: optionalBinding(\.junkPacketMinSize), keyboard: .numberPad)
                PortalField(title: "Jmax", placeholder: "0–1280", text: optionalBinding(\.junkPacketMaxSize), keyboard: .numberPad)
            }
            HStack(spacing: 10) {
                PortalField(title: "S1", placeholder: "0–1280", text: optionalBinding(\.initPacketJunkSize), keyboard: .numberPad)
                PortalField(title: "S2", placeholder: "0–1280", text: optionalBinding(\.responsePacketJunkSize), keyboard: .numberPad)
            }
            HStack(spacing: 10) {
                PortalField(title: "S3", placeholder: "0–1280", text: optionalBinding(\.cookieReplyPacketJunkSize), keyboard: .numberPad)
                PortalField(title: "S4", placeholder: "0–1280", text: optionalBinding(\.transportPacketJunkSize), keyboard: .numberPad)
            }
            HStack(spacing: 10) {
                PortalField(title: "H1", placeholder: "1", text: optionalBinding(\.initPacketMagicHeader), keyboard: .numberPad)
                PortalField(title: "H2", placeholder: "2", text: optionalBinding(\.responsePacketMagicHeader), keyboard: .numberPad)
            }
            HStack(spacing: 10) {
                PortalField(title: "H3", placeholder: "3", text: optionalBinding(\.underloadPacketMagicHeader), keyboard: .numberPad)
                PortalField(title: "H4", placeholder: "4", text: optionalBinding(\.transportPacketMagicHeader), keyboard: .numberPad)
            }
            Text("H1–H4 — уникальные 32-битные числа (0…4294967295). Если задан хотя бы один из H1–H4, должны быть заданы все четыре.")
                .font(.system(size: 10, weight: .medium, design: .rounded))
                .foregroundColor(Theme.textTertiary)
                .fixedSize(horizontal: false, vertical: true)

            PortalTextArea(title: "I1",
                           placeholder: "Специальный пакет (например, QUIC-сигнатура WARP)",
                           text: optionalBinding(\.specialJunk1),
                           height: 70,
                           hint: "До 4096 символов. Длинная сигнатура I1 может не поместиться в QR-код.")
            PortalTextArea(title: "I2",
                           placeholder: "Необязательно",
                           text: optionalBinding(\.specialJunk2),
                           height: 52)
            PortalTextArea(title: "I3",
                           placeholder: "Необязательно",
                           text: optionalBinding(\.specialJunk3),
                           height: 52)
            PortalTextArea(title: "I4",
                           placeholder: "Необязательно",
                           text: optionalBinding(\.specialJunk4),
                           height: 52)
            PortalTextArea(title: "I5",
                           placeholder: "Необязательно",
                           text: optionalBinding(\.specialJunk5),
                           height: 52)
        }
    }

    private var extrasSection: some View {
        editorSection(title: "Дополнительные параметры", icon: "gearshape.2.fill", tint: Theme.cyan) {
            Button(action: {
                withAnimation(.easeInOut(duration: 0.2)) {
                    showAdvancedExtras.toggle()
                }
            }) {
                HStack(spacing: 8) {
                    Text(showAdvancedExtras ? "Свернуть" : "Показать поля AmneziaWG 1.5 / WireGuard")
                        .font(.system(size: 12, weight: .semibold, design: .rounded))
                        .foregroundColor(Theme.cyan)
                    Spacer(minLength: 0)
                    Image(systemName: "chevron.down")
                        .font(.system(size: 11, weight: .bold))
                        .foregroundColor(Theme.cyan)
                        .rotationEffect(.degrees(showAdvancedExtras ? 180 : 0))
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)

            if showAdvancedExtras {
                PortalField(title: "HeaderProtectionKey",
                            placeholder: "Base64, 44 символа",
                            text: optionalBinding(\.headerProtectionKey),
                            hint: "Ключ защиты заголовков (32 байта)."))
                PortalField(title: "ContentPaddingAddition",
                            placeholder: "Число или диапазон, например 0-128",
                            text: optionalBinding(\.contentPaddingAddition),
                            keyboard: .numbersAndPunctuation)
                PortalField(title: "RekeyAfterTime",
                            placeholder: "120",
                            text: optionalBinding(\.rekeyAfterTime),
                            keyboard: .numbersAndPunctuation)
                PortalField(title: "RekeyTimeout",
                            placeholder: "5",
                            text: optionalBinding(\.rekeyTimeout),
                            keyboard: .numbersAndPunctuation)
                PortalField(title: "RejectAfterTime",
                            placeholder: "180",
                            text: optionalBinding(\.rejectAfterTime),
                            keyboard: .numbersAndPunctuation)
                PortalField(title: "KeepaliveTimeout",
                            placeholder: "10",
                            text: optionalBinding(\.keepaliveTimeout),
                            keyboard: .numbersAndPunctuation)
                PortalField(title: "MaxHandshakeAttempts",
                            placeholder: "18",
                            text: optionalBinding(\.maxHandshakeAttempts),
                            keyboard: .numbersAndPunctuation)
                PortalField(title: "RandomTrailers",
                            placeholder: "on / off",
                            text: optionalBinding(\.randomTrailers),
                            hint: "on / off, 1 / 0 или true / false.")
                PortalField(title: "DisableCookies",
                            placeholder: "on / off",
                            text: optionalBinding(\.disableCookies),
                            hint: "on / off, 1 / 0 или true / false.")
            }
        }
    }

    private var peersSection: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 8) {
                Image(systemName: "server.rack")
                    .font(.system(size: 13, weight: .semibold))
                    .foregroundColor(Theme.success)
                Text("Пиры")
                    .font(.system(size: 15, weight: .bold, design: .rounded))
                    .foregroundColor(Theme.textPrimary)
                Text("\(peerDrafts.count)")
                    .font(.system(size: 11, weight: .bold, design: .rounded))
                    .foregroundColor(Theme.success)
                    .padding(.horizontal, 7)
                    .padding(.vertical, 2)
                    .background(Capsule().fill(Theme.success.opacity(0.14)))
                Spacer(minLength: 0)
            }
            .padding(.horizontal, 2)

            if peerDrafts.isEmpty {
                VStack(spacing: 12) {
                    Image(systemName: "plus.viewfinder")
                        .font(.system(size: 26, weight: .semibold))
                        .foregroundColor(Theme.textTertiary)
                    Text("Пиры не добавлены")
                        .font(.system(size: 14, weight: .semibold, design: .rounded))
                        .foregroundColor(Theme.textSecondary)
                    Text("Для подключения нужен хотя бы один сервер [Peer] с PublicKey, AllowedIPs и Endpoint.")
                        .font(.system(size: 12, weight: .medium, design: .rounded))
                        .foregroundColor(Theme.textTertiary)
                        .multilineTextAlignment(.center)
                    Button(action: addPeer) {
                        Label("Добавить пир", systemImage: "plus")
                    }
                    .buttonStyle(PortalSecondaryButtonStyle(tint: Theme.cyan, height: 42))
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 6)
                .portalCard(cornerRadius: 20, padding: 16)
            } else {
                ForEach($peerDrafts) { $draft in
                    peerCard(draft: $draft, number: peerNumber(for: draft.id))
                }
                Button(action: addPeer) {
                    Label("Добавить пир", systemImage: "plus")
                }
                .buttonStyle(PortalSecondaryButtonStyle(tint: Theme.cyan, height: 44))
            }
        }
    }

    private func peerCard(draft: Binding<PeerDraft>, number: Int) -> some View {
        let peerID = draft.wrappedValue.id
        return editorSection(title: "Пир \(number)", icon: "server.rack", tint: Theme.cyan) {
            PortalField(title: "PublicKey",
                        placeholder: "Base64, 44 символа",
                        text: draft.publicKey)
            PortalField(title: "PresharedKey (необязательно)",
                        placeholder: "Base64, 44 символа",
                        text: draft.presharedKey)
            PortalTextArea(title: "AllowedIPs",
                           placeholder: "0.0.0.0/0, ::/0",
                           text: draft.allowedIPsText,
                           height: 54,
                           hint: "Подсети, которые идут в туннель, через запятую.")
            HStack(alignment: .top, spacing: 10) {
                PortalField(title: "Endpoint",
                            placeholder: "162.159.192.1:2408",
                            text: draft.endpoint)
                PortalField(title: "Keepalive",
                            placeholder: "25",
                            text: draft.persistentKeepalive,
                            keyboard: .numbersAndPunctuation)
                    .frame(width: 92)
            }
            HStack {
                Spacer(minLength: 0)
                Button(action: { removePeer(id: peerID) }) {
                    HStack(spacing: 5) {
                        Image(systemName: "trash")
                            .font(.system(size: 11, weight: .semibold))
                        Text("Удалить пир")
                            .font(.system(size: 12, weight: .semibold, design: .rounded))
                    }
                    .foregroundColor(Theme.danger)
                    .padding(.horizontal, 10)
                    .frame(height: 32)
                    .background(Capsule().fill(Theme.danger.opacity(0.1)))
                }
                .buttonStyle(.plain)
            }
        }
    }

    // MARK: - Вкладка «Конфиг»

    private var configSection: some View {
        VStack(alignment: .leading, spacing: 12) {
            PortalTextArea(title: "Текст конфигурации .conf",
                           placeholder: "[Interface]\nPrivateKey = …\nAddress = 172.16.0.2/32\nDNS = 1.1.1.1\nMTU = 1280\n\n[Peer]\nPublicKey = …\nAllowedIPs = 0.0.0.0/0, ::/0\nEndpoint = 162.159.192.1:2408",
                           text: $configText,
                           height: 360,
                           hint: "Поддерживаются все ключи WireGuard и AmneziaWG: Jc, Jmin, Jmax, S1–S4, H1–H4, I1–I5, HeaderProtectionKey, ContentPaddingAddition, RekeyAfterTime, RekeyTimeout, RejectAfterTime, KeepaliveTimeout, MaxHandshakeAttempts, RandomTrailers, DisableCookies.")
            Button(action: pasteFromPasteboard) {
                Label("Вставить из буфера обмена", systemImage: "doc.on.clipboard")
            }
            .buttonStyle(PortalSecondaryButtonStyle(tint: Theme.cyan, height: 42))
        }
        .portalCard(cornerRadius: 20, padding: 14)
    }

    // MARK: - Нижняя панель

    private var bottomBar: some View {
        VStack(spacing: 10) {
            if let error = formError {
                HStack(alignment: .top, spacing: 9) {
                    Image(systemName: "exclamationmark.triangle.fill")
                        .font(.system(size: 13, weight: .semibold))
                        .foregroundColor(Theme.danger)
                    Text(error)
                        .font(.system(size: 12, weight: .medium, design: .rounded))
                        .foregroundColor(Color(hex: 0xFFD0D7))
                        .fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 0)
                }
                .padding(12)
                .background(
                    RoundedRectangle(cornerRadius: 14, style: .continuous)
                        .fill(Theme.danger.opacity(0.14))
                )
                .overlay(
                    RoundedRectangle(cornerRadius: 14, style: .continuous)
                        .stroke(Theme.danger.opacity(0.4), lineWidth: 1)
                )
            }
            HStack(spacing: 10) {
                Button(action: { dismiss() }) {
                    Text("Отмена")
                }
                .buttonStyle(PortalSecondaryButtonStyle(tint: Theme.textSecondary, height: 48))
                .frame(width: 108)

                Button(action: handleSave) {
                    HStack(spacing: 7) {
                        Image(systemName: "checkmark.circle.fill")
                            .font(.system(size: 14, weight: .bold))
                        Text(profile == nil ? "Сохранить профиль" : "Сохранить изменения")
                    }
                }
                .buttonStyle(PortalPrimaryButtonStyle(height: 48))
            }
        }
        .padding(.horizontal, 18)
        .padding(.top, 12)
        .padding(.bottom, 10)
        .background(
            Theme.background.opacity(0.96)
                .ignoresSafeArea(edges: .bottom)
        )
        .overlay(alignment: .top) {
            Rectangle()
                .fill(Theme.stroke)
                .frame(height: 1)
        }
    }

    // MARK: - Вспомогательные представления

    private func editorSection<Content: View>(title: String,
                                              icon: String,
                                              tint: Color,
                                              @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 8) {
                Image(systemName: icon)
                    .font(.system(size: 13, weight: .semibold))
                    .foregroundColor(tint)
                Text(title)
                    .font(.system(size: 15, weight: .bold, design: .rounded))
                    .foregroundColor(Theme.textPrimary)
                Spacer(minLength: 0)
            }
            content()
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .portalCard(cornerRadius: 20, padding: 14)
    }

    private func optionalBinding(_ keyPath: WritableKeyPath<PortalInterfaceConfiguration, String?>) -> Binding<String> {
        return Binding(
            get: { interfaceDraft[keyPath: keyPath] ?? "" },
            set: { newValue in
                interfaceDraft[keyPath: keyPath] = newValue.isEmpty ? nil : newValue
            }
        )
    }

    // MARK: - Логика

    private func composeConfiguration() -> PortalTunnelConfiguration {
        var iface = interfaceDraft
        iface.privateKey = iface.privateKey.trimmingCharacters(in: .whitespacesAndNewlines)
        iface.addresses = portalSplitTokens(addressesText)
        iface.dns = portalSplitTokens(dnsText)
        iface.dnsSearch = []
        let peers = peerDrafts.map { $0.toPeer() }
        return PortalTunnelConfiguration(name: nil, interface: iface, peers: peers)
    }

    private func applyParsedToForm(_ config: PortalTunnelConfiguration) {
        var iface = config.interface
        let addresses = iface.addresses
        let dnsAll = iface.dns + iface.dnsSearch
        iface.addresses = []
        iface.dns = []
        iface.dnsSearch = []
        interfaceDraft = iface
        addressesText = addresses.joined(separator: ", ")
        dnsText = dnsAll.joined(separator: ", ")
        peerDrafts = config.peers.map { PeerDraft(peer: $0) }
    }

    private func switchMode(to newMode: EditorMode) {
        guard newMode != mode else { return }
        formError = nil
        if newMode == .config {
            // Форма -> Конфиг: сериализуем текущий черновик как есть.
            configText = composeConfiguration().serialized()
            mode = .config
        } else {
            // Конфиг -> Форма: разбираем текст и проверяем значения (без требования полной пригодности).
            do {
                let parsed = try PortalTunnelConfiguration.parse(configText)
                try parsed.validate()
                applyParsedToForm(parsed)
                mode = .form
            } catch {
                formError = "Не удалось перейти к форме: \(error.localizedDescription)"
            }
        }
    }

    private func pasteFromPasteboard() {
        guard let pasted = UIPasteboard.general.string, !pasted.isEmpty else {
            formError = "Буфер обмена пуст."
            return
        }
        configText = pasted
        formError = nil
    }

    private func addPeer() {
        peerDrafts.append(PeerDraft())
    }

    private func removePeer(id: UUID) {
        peerDrafts.removeAll { $0.id == id }
    }

    private func peerNumber(for id: UUID) -> Int {
        return (peerDrafts.firstIndex { $0.id == id } ?? 0) + 1
    }

    private func handleSave() {
        formError = nil
        let rawText: String
        if mode == .form {
            rawText = composeConfiguration().serialized()
        } else {
            rawText = configText
        }
        do {
            let parsed = try PortalTunnelConfiguration.parse(rawText)
            try parsed.validateForUse()
            let canonical = parsed.normalized().serialized()
            let trimmedName = name.trimmingCharacters(in: .whitespacesAndNewlines)
            if let saved = model.saveProfile(editingID: profile?.id,
                                             name: trimmedName,
                                             configText: canonical,
                                             source: .manual) {
                model.showToast("Профиль «\(saved.name)» сохранён")
                dismiss()
            } else {
                formError = "Не удалось сохранить профиль. Проверьте журнал в разделе «Диагностика»."
            }
        } catch {
            formError = error.localizedDescription
        }
    }
}
