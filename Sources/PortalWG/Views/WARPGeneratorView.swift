import SwiftUI

/// Лист генерации профиля Cloudflare WARP (AmneziaWG-совместимый).
struct WARPGeneratorView: View {

    private enum EndpointChoice: Equatable {
        case preset(Int)
        case custom
    }

    @EnvironmentObject private var model: AppViewModel

    @State private var endpointChoice: EndpointChoice = .preset(0)
    @State private var customEndpoint: String = ""
    @State private var includeI1: Bool = true
    @State private var isGenerating: Bool = false
    @State private var result: WARPGenerationResult?
    @State private var errorMessage: String?

    private var endpointDisplay: String {
        switch endpointChoice {
        case .preset(let index):
            if WARPPreset.endpoints.indices.contains(index) {
                return WARPPreset.endpoints[index].address
            }
            return WARPPreset.defaultEndpoint.address
        case .custom:
            let trimmed = customEndpoint.trimmingCharacters(in: .whitespacesAndNewlines)
            return trimmed.isEmpty ? "host:port" : trimmed
        }
    }

    var body: some View {
        ZStack {
            PortalBackground()
                .ignoresSafeArea()

            VStack(spacing: 0) {
                header
                ScrollView(showsIndicators: false) {
                    VStack(spacing: 14) {
                        introCard
                        optionsCard
                        if let error = errorMessage {
                            errorCard(error)
                        }
                        if let result = result {
                            resultCard(result)
                        }
                    }
                    .padding(.horizontal, 18)
                    .padding(.top, 4)
                    .padding(.bottom, 28)
                }
            }
        }
        .preferredColorScheme(.dark)
        .safeAreaInset(edge: .bottom, spacing: 0) {
            bottomBar
        }
    }

    // MARK: - Шапка

    private var header: some View {
        HStack(alignment: .center, spacing: 10) {
            ZStack {
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .fill(Theme.warningGradient)
                    .frame(width: 40, height: 40)
                Image(systemName: "bolt.fill")
                    .font(.system(size: 17, weight: .bold))
                    .foregroundColor(.white)
            }
            VStack(alignment: .leading, spacing: 2) {
                Text("Cloudflare WARP")
                    .font(.system(size: 19, weight: .bold, design: .rounded))
                    .foregroundColor(Theme.textPrimary)
                Text("Бесплатный профиль AmneziaWG за пару секунд")
                    .font(.system(size: 12, weight: .medium, design: .rounded))
                    .foregroundColor(Theme.textTertiary)
            }
            Spacer(minLength: 8)
            Button(action: { model.route = nil }) {
                Image(systemName: "xmark")
                    .font(.system(size: 13, weight: .bold))
                    .foregroundColor(Theme.textSecondary)
                    .frame(width: 36, height: 36)
                    .background(Circle().fill(Theme.card.opacity(0.9)))
                    .overlay(Circle().stroke(Theme.stroke, lineWidth: 1))
            }
            .buttonStyle(.plain)
            .accessibilityLabel(Text("Закрыть генератор WARP"))
        }
        .padding(.horizontal, 18)
        .padding(.top, 18)
        .padding(.bottom, 12)
    }

    // MARK: - Карточки

    private var introCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Как это работает")
                .font(.system(size: 14, weight: .bold, design: .rounded))
                .foregroundColor(Theme.textPrimary)
            Text("Приложение создаёт ключевую пару Curve25519, регистрирует публичный ключ в Cloudflare WARP API, включает warp_enabled и собирает готовый .conf с параметрами обфускации AmneziaWG (Jc/Jmin/Jmax и H1–H4). Аккаунт Cloudflare WARP бесплатный; ключи генерируются только на этом устройстве.")
                .font(.system(size: 12, weight: .medium, design: .rounded))
                .foregroundColor(Theme.textSecondary)
                .lineSpacing(3)
                .fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .portalCard(cornerRadius: 20, padding: 14)
    }

    private var optionsCard: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Параметры")
                .font(.system(size: 14, weight: .bold, design: .rounded))
                .foregroundColor(Theme.textPrimary)

            VStack(alignment: .leading, spacing: 6) {
                Text("Эндпоинт WARP")
                    .font(.system(size: 11, weight: .bold, design: .rounded))
                    .tracking(0.4)
                    .foregroundColor(Theme.textSecondary)
                Menu {
                    ForEach(Array(WARPPreset.endpoints.enumerated()), id: \.offset) { index, endpoint in
                        Button(action: {
                            endpointChoice = .preset(index)
                        }) {
                            if endpointChoice == .preset(index) {
                                Label(endpoint.address, systemImage: "checkmark")
                            } else {
                                Text(endpoint.address)
                            }
                        }
                    }
                    Divider()
                    Button(action: {
                        endpointChoice = .custom
                    }) {
                        if endpointChoice == .custom {
                            Label("Свой адрес…", systemImage: "checkmark")
                        } else {
                            Text("Свой адрес…")
                        }
                    }
                } label: {
                    HStack(spacing: 8) {
                        Image(systemName: "globe")
                            .font(.system(size: 13, weight: .semibold))
                            .foregroundColor(Theme.accent)
                        Text(endpointDisplay)
                            .font(.system(size: 13, weight: .semibold, design: .monospaced))
                            .foregroundColor(endpointChoice == .custom && customEndpoint.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? Theme.textTertiary : Theme.textPrimary)
                            .lineLimit(1)
                            .truncationMode(.middle)
                        Spacer(minLength: 0)
                        Image(systemName: "chevron.up.chevron.down")
                            .font(.system(size: 11, weight: .semibold))
                            .foregroundColor(Theme.textTertiary)
                    }
                    .padding(.horizontal, 12)
                    .frame(height: 44)
                    .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Theme.field))
                    .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(Theme.stroke, lineWidth: 1))
                }
                .buttonStyle(.plain)
                .disabled(isGenerating)
            }

            if endpointChoice == .custom {
                PortalField(title: "Свой эндпоинт",
                            placeholder: "162.159.192.1:2408",
                            text: $customEndpoint,
                            hint: "Формат host:port. Порт обязателен, диапазон 1…65535.")
                    .disabled(isGenerating)
            }

            Toggle(isOn: $includeI1) {
                VStack(alignment: .leading, spacing: 3) {
                    Text("Сигнатура I1 (QUIC-совместимая)")
                        .font(.system(size: 13, weight: .semibold, design: .rounded))
                        .foregroundColor(Theme.textPrimary)
                    Text("Добавляет I1 из 2510 символов (~2.5 КБ). Сервер WARP её игнорирует, но конфигурацию с ней нельзя показать в QR-коде — придётся делиться файлом .conf. Без I1 конфиг занимает около 0.6 КБ и легко помещается в QR.")
                        .font(.system(size: 11, weight: .medium, design: .rounded))
                        .foregroundColor(Theme.textTertiary)
                        .lineSpacing(2)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .toggleStyle(SwitchToggleStyle(tint: Theme.accent))
            .disabled(isGenerating)

            VStack(alignment: .leading, spacing: 4) {
                Text("Что попадёт в профиль")
                    .font(.system(size: 11, weight: .bold, design: .rounded))
                    .tracking(0.4)
                    .foregroundColor(Theme.textSecondary)
                Text("Jc=120 · Jmin=23 · Jmax=911 · S1=S2=0 · H1=1, H2=2, H3=3, H4=4 · MTU=1280 · DNS 1.1.1.1 / 1.0.0.1 + IPv6 · AllowedIPs 0.0.0.0/0, ::/0 · Keepalive 25 с.")
                    .font(.system(size: 11, weight: .medium, design: .rounded))
                    .foregroundColor(Theme.textTertiary)
                    .lineSpacing(2)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(11)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Color.white.opacity(0.04)))
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .portalCard(cornerRadius: 20, padding: 14)
    }

    private func errorCard(_ message: String) -> some View {
        HStack(alignment: .top, spacing: 9) {
            Image(systemName: "exclamationmark.triangle.fill")
                .font(.system(size: 13, weight: .semibold))
                .foregroundColor(Theme.danger)
            VStack(alignment: .leading, spacing: 3) {
                Text("Не удалось сгенерировать профиль")
                    .font(.system(size: 13, weight: .bold, design: .rounded))
                    .foregroundColor(Color(hex: 0xFFD0D7))
                Text(message)
                    .font(.system(size: 12, weight: .medium, design: .rounded))
                    .foregroundColor(Color(hex: 0xFFC2CC))
                    .fixedSize(horizontal: false, vertical: true)
                    .lineSpacing(2)
            }
            Spacer(minLength: 0)
        }
        .padding(13)
        .background(RoundedRectangle(cornerRadius: 16, style: .continuous).fill(Theme.danger.opacity(0.14)))
        .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).stroke(Theme.danger.opacity(0.4), lineWidth: 1))
    }

    private func resultCard(_ result: WARPGenerationResult) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 8) {
                Image(systemName: "checkmark.seal.fill")
                    .font(.system(size: 15, weight: .semibold))
                    .foregroundColor(Theme.success)
                Text("Профиль готов")
                    .font(.system(size: 15, weight: .bold, design: .rounded))
                    .foregroundColor(Theme.textPrimary)
                Spacer(minLength: 0)
                PillBadge(result.warpEnabled ? "warp_enabled" : "без warp_enabled",
                          color: result.warpEnabled ? Theme.success : Theme.warning,
                          icon: result.warpEnabled ? "checkmark.circle.fill" : "exclamationmark.circle.fill")
            }

            VStack(spacing: 8) {
                infoRow("Имя", result.profileName)
                infoRow("Эндпоинт", result.endpoint)
                infoRow("IPv4", result.assignedIPv4)
                infoRow("IPv6", result.assignedIPv6 ?? "не выдан")
                infoRow("Пир", PortalFormat.shortKey(result.peerPublicKey))
                infoRow("Сигнатура I1", result.includeI1 ? "включена" : "отключена")
                infoRow("Размер .conf", "\(result.configText.lengthOfBytes(using: .utf8)) байт")
            }

            if !result.notes.isEmpty {
                VStack(alignment: .leading, spacing: 4) {
                    ForEach(Array(result.notes.enumerated()), id: \.offset) { _, note in
                        HStack(alignment: .top, spacing: 6) {
                            Image(systemName: "info.circle.fill")
                                .font(.system(size: 10, weight: .semibold))
                                .foregroundColor(Theme.warning)
                                .padding(.top, 1)
                            Text(note)
                                .font(.system(size: 11, weight: .medium, design: .rounded))
                                .foregroundColor(Theme.warning)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
                .padding(10)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Theme.warning.opacity(0.1)))
            }

            VStack(alignment: .leading, spacing: 6) {
                HStack {
                    Text("Конфигурация .conf")
                        .font(.system(size: 11, weight: .bold, design: .rounded))
                        .tracking(0.4)
                        .foregroundColor(Theme.textSecondary)
                    Spacer(minLength: 0)
                    Button(action: {
                        model.copyToPasteboard(result.configText, toast: "Конфигурация скопирована")
                    }) {
                        HStack(spacing: 4) {
                            Image(systemName: "doc.on.doc")
                                .font(.system(size: 10, weight: .semibold))
                            Text("Копировать")
                                .font(.system(size: 11, weight: .semibold, design: .rounded))
                        }
                        .foregroundColor(Theme.cyan)
                    }
                    .buttonStyle(.plain)
                }
                ScrollView {
                    Text(result.configText)
                        .font(.system(size: 10.5, weight: .medium, design: .monospaced))
                        .foregroundColor(Theme.textSecondary)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .textSelection(.enabled)
                        .padding(10)
                }
                .frame(height: 150)
                .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Theme.field))
                .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(Theme.stroke, lineWidth: 1))
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .portalCard(cornerRadius: 20, padding: 14, highlighted: true)
    }

    private func infoRow(_ label: String, _ value: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            Text(label)
                .font(.system(size: 11, weight: .semibold, design: .rounded))
                .foregroundColor(Theme.textTertiary)
                .frame(width: 88, alignment: .leading)
            Text(value)
                .font(.system(size: 12, weight: .semibold, design: .monospaced))
                .foregroundColor(Theme.textPrimary)
                .lineLimit(2)
                .truncationMode(.middle)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    // MARK: - Нижняя панель

    private var bottomBar: some View {
        VStack(spacing: 10) {
            if let result = result {
                HStack(spacing: 10) {
                    Button(action: { model.saveWARPResult(result, connect: false) }) {
                        Label("Сохранить", systemImage: "square.and.arrow.down")
                    }
                    .buttonStyle(PortalSecondaryButtonStyle(tint: Theme.textPrimary, height: 48))

                    Button(action: { model.saveWARPResult(result, connect: true) }) {
                        HStack(spacing: 7) {
                            Image(systemName: "power")
                                .font(.system(size: 13, weight: .bold))
                            Text("Сохранить и подключить")
                                .lineLimit(1)
                                .minimumScaleFactor(0.8)
                        }
                    }
                    .buttonStyle(PortalPrimaryButtonStyle(height: 48))
                    .disabled(model.isBusy)
                    .opacity(model.isBusy ? 0.55 : 1.0)
                }
                Button(action: generate) {
                    HStack(spacing: 5) {
                        Image(systemName: "arrow.clockwise")
                            .font(.system(size: 10, weight: .bold))
                        Text("Сгенерировать другой профиль")
                            .font(.system(size: 12, weight: .semibold, design: .rounded))
                    }
                    .foregroundColor(Theme.cyan)
                    .frame(maxWidth: .infinity)
                    .frame(height: 26)
                }
                .buttonStyle(.plain)
            } else {
                Button(action: generate) {
                    HStack(spacing: 8) {
                        if isGenerating {
                            ProgressView()
                                .progressViewStyle(CircularProgressViewStyle(tint: .white))
                                .scaleEffect(0.9)
                            Text("Регистрация в Cloudflare…")
                        } else {
                            Image(systemName: "bolt.fill")
                                .font(.system(size: 14, weight: .bold))
                            Text(result == nil ? "Сгенерировать профиль WARP" : "Сгенерировать заново")
                        }
                    }
                }
                .buttonStyle(PortalPrimaryButtonStyle(gradient: Theme.warningGradient, height: 50))
                .disabled(isGenerating)
                .opacity(isGenerating ? 0.8 : 1.0)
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

    // MARK: - Генерация

    private func generate() {
        guard !isGenerating else { return }
        let endpoint: String
        switch endpointChoice {
        case .preset(let index):
            let preset = WARPPreset.endpoints.indices.contains(index) ? WARPPreset.endpoints[index] : WARPPreset.defaultEndpoint
            endpoint = preset.address
        case .custom:
            let trimmed = customEndpoint.trimmingCharacters(in: .whitespacesAndNewlines)
            guard let canonical = PortalEndpoint.canonical(trimmed) else {
                errorMessage = "Некорректный эндпоинт «\(trimmed)». Укажите host:port, например 162.159.192.1:2408."
                result = nil
                return
            }
            endpoint = canonical
        }

        errorMessage = nil
        result = nil
        isGenerating = true
        let options = WARPGenerationOptions(endpoint: endpoint, includeQUICSignature: includeI1)
        WARPGenerator.shared.generate(options: options) { generationResult in
            isGenerating = false
            switch generationResult {
            case .success(let value):
                result = value
                errorMessage = nil
            case .failure(let error):
                result = nil
                errorMessage = error.errorDescription ?? error.localizedDescription
            }
        }
    }
}
