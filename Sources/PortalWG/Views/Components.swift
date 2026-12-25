import SwiftUI
import NetworkExtension

/// Пилюля со статусом VPN.
struct StatusPill: View {
    let status: NEVPNStatus

    var body: some View {
        HStack(spacing: 7) {
            ZStack {
                Circle()
                    .fill(status.portalColor.opacity(0.25))
                    .frame(width: 14, height: 14)
                Circle()
                    .fill(status.portalColor)
                    .frame(width: 7, height: 7)
            }
            Text(status.portalTitle)
                .font(.system(size: 12, weight: .semibold, design: .rounded))
                .foregroundColor(status.portalColor)
        }
        .padding(.horizontal, 11)
        .padding(.vertical, 7)
        .background(Capsule().fill(status.portalColor.opacity(0.12)))
        .overlay(Capsule().stroke(status.portalColor.opacity(0.35), lineWidth: 1))
        .accessibilityElement(children: .combine)
        .accessibilityLabel(Text("Статус VPN: \(status.portalTitle)"))
    }
}

/// Небольшой бейдж-метка (WARP, AmneziaWG, Активен и т.п.).
struct PillBadge: View {
    let text: String
    let color: Color
    let icon: String?

    init(_ text: String, color: Color = Theme.accent, icon: String? = nil) {
        self.text = text
        self.color = color
        self.icon = icon
    }

    var body: some View {
        HStack(spacing: 4) {
            if let icon = icon {
                Image(systemName: icon)
                    .font(.system(size: 8, weight: .bold))
            }
            Text(text)
                .font(.system(size: 10, weight: .bold, design: .rounded))
                .tracking(0.3)
        }
        .foregroundColor(color)
        .padding(.horizontal, 8)
        .padding(.vertical, 4)
        .background(Capsule().fill(color.opacity(0.14)))
        .overlay(Capsule().stroke(color.opacity(0.3), lineWidth: 0.8))
    }
}

/// Большая кнопка питания с анимацией пульсации и вращающейся дугой.
struct PowerButton: View {
    let status: NEVPNStatus
    let isBusy: Bool
    let action: () -> Void

    @State private var pulsing = false
    @State private var pulseActive = false
    @State private var spinning = false
    @State private var spinActive = false

    private var isOn: Bool {
        return status == .connected
    }

    private var isTransitioning: Bool {
        return status == .connecting || status == .reasserting || status == .disconnecting
    }

    private var glowColor: Color {
        if isOn { return Theme.success }
        if isTransitioning { return Theme.warning }
        return Theme.accent
    }

    var body: some View {
        Button(action: action) {
            ZStack {
                if isOn {
                    Circle()
                        .stroke(Theme.success.opacity(0.4), lineWidth: 2)
                        .frame(width: 184, height: 184)
                        .scaleEffect(pulsing ? 1.14 : 0.94)
                        .opacity(pulsing ? 0.0 : 0.9)
                }
                Circle()
                    .fill(glowColor.opacity(0.16))
                    .frame(width: 170, height: 170)
                    .blur(radius: 12)
                Circle()
                    .fill(Theme.backgroundElevated)
                    .frame(width: 154, height: 154)
                    .overlay(Circle().stroke(Theme.strokeStrong, lineWidth: 1))
                if isTransitioning {
                    Circle()
                        .trim(from: 0, to: 0.3)
                        .stroke(status.portalGradient, style: StrokeStyle(lineWidth: 5, lineCap: .round))
                        .frame(width: 154, height: 154)
                        .rotationEffect(.degrees(spinning ? 360 : 0))
                }
                Circle()
                    .fill(status.portalGradient)
                    .frame(width: 128, height: 128)
                    .overlay(Circle().stroke(Color.white.opacity(0.18), lineWidth: 1))
                    .shadow(color: glowColor.opacity(0.45), radius: 22, x: 0, y: 8)
                if isBusy && !isTransitioning {
                    ProgressView()
                        .progressViewStyle(CircularProgressViewStyle(tint: .white))
                        .scaleEffect(1.3)
                } else {
                    Image(systemName: "power")
                        .font(.system(size: 46, weight: .semibold))
                        .foregroundColor(isOn ? Color.white : Theme.textPrimary)
                }
            }
            .frame(width: 190, height: 190)
            .contentShape(Circle())
        }
        .buttonStyle(.plain)
        .disabled(isBusy || status == .disconnecting)
        .opacity(isBusy && !isTransitioning ? 0.75 : 1.0)
        .accessibilityLabel(Text(isOn ? "Отключить VPN" : "Подключить VPN"))
        .onAppear { updateAnimations() }
        .onChange(of: status) { _ in updateAnimations() }
    }

    private func updateAnimations() {
        if isOn {
            if !pulseActive {
                pulseActive = true
                withAnimation(.easeOut(duration: 1.9).repeatForever(autoreverses: false)) {
                    pulsing = true
                }
            }
        } else if pulseActive {
            pulseActive = false
            withAnimation(.easeInOut(duration: 0.25)) {
                pulsing = false
            }
        }

        if isTransitioning {
            if !spinActive {
                spinActive = true
                withAnimation(.linear(duration: 1.0).repeatForever(autoreverses: false)) {
                    spinning = true
                }
            }
        } else if spinActive {
            spinActive = false
            withAnimation(.easeInOut(duration: 0.2)) {
                spinning = false
            }
        }
    }
}

/// Плитка статистики (принято / отправлено / хендшейк / сессия).
struct MetricTile: View {
    let icon: String
    let title: String
    let value: String
    let tint: Color

    init(icon: String, title: String, value: String, tint: Color = Theme.accent) {
        self.icon = icon
        self.title = title
        self.value = value
        self.tint = tint
    }

    var body: some View {
        HStack(spacing: 11) {
            ZStack {
                RoundedRectangle(cornerRadius: 11, style: .continuous)
                    .fill(tint.opacity(0.14))
                    .frame(width: 38, height: 38)
                Image(systemName: icon)
                    .font(.system(size: 15, weight: .semibold))
                    .foregroundColor(tint)
            }
            VStack(alignment: .leading, spacing: 2) {
                Text(title.uppercased())
                    .font(.system(size: 9, weight: .bold, design: .rounded))
                    .tracking(0.8)
                    .foregroundColor(Theme.textTertiary)
                    .lineLimit(1)
                Text(value)
                    .font(.system(size: 15, weight: .semibold, design: .rounded))
                    .foregroundColor(Theme.textPrimary)
                    .lineLimit(1)
                    .minimumScaleFactor(0.65)
            }
            Spacer(minLength: 0)
        }
        .padding(11)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .fill(Theme.card.opacity(0.74))
        )
        .overlay(
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .stroke(Theme.stroke, lineWidth: 1)
        )
    }
}

/// Кнопка быстрого действия на главном экране.
struct QuickActionButton: View {
    let icon: String
    let title: String
    let subtitle: String
    let gradient: LinearGradient
    let action: () -> Void

    init(icon: String, title: String, subtitle: String, gradient: LinearGradient = Theme.accentGradient, action: @escaping () -> Void) {
        self.icon = icon
        self.title = title
        self.subtitle = subtitle
        self.gradient = gradient
        self.action = action
    }

    var body: some View {
        Button(action: action) {
            VStack(alignment: .leading, spacing: 10) {
                ZStack {
                    RoundedRectangle(cornerRadius: 11, style: .continuous)
                        .fill(gradient)
                        .frame(width: 36, height: 36)
                    Image(systemName: icon)
                        .font(.system(size: 15, weight: .bold))
                        .foregroundColor(.white)
                }
                VStack(alignment: .leading, spacing: 2) {
                    Text(title)
                        .font(.system(size: 14, weight: .semibold, design: .rounded))
                        .foregroundColor(Theme.textPrimary)
                        .lineLimit(1)
                        .minimumScaleFactor(0.8)
                    Text(subtitle)
                        .font(.system(size: 10, weight: .medium, design: .rounded))
                        .foregroundColor(Theme.textTertiary)
                        .lineLimit(1)
                        .minimumScaleFactor(0.7)
                }
            }
            .padding(12)
            .frame(maxWidth: .infinity, minHeight: 104, alignment: .topLeading)
            .background(
                RoundedRectangle(cornerRadius: 17, style: .continuous)
                    .fill(Theme.card.opacity(0.84))
            )
            .overlay(
                RoundedRectangle(cornerRadius: 17, style: .continuous)
                    .stroke(Theme.stroke, lineWidth: 1)
            )
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .combine)
    }
}

/// Маленькая квадратная кнопка действия в карточке профиля.
struct ProfileActionButton: View {
    let icon: String
    let title: String
    let tint: Color
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Image(systemName: icon)
                .font(.system(size: 13, weight: .semibold))
                .foregroundColor(tint)
                .frame(width: 34, height: 34)
                .background(
                    RoundedRectangle(cornerRadius: 10, style: .continuous)
                        .fill(tint.opacity(0.12))
                )
                .overlay(
                    RoundedRectangle(cornerRadius: 10, style: .continuous)
                        .stroke(tint.opacity(0.24), lineWidth: 1)
                )
        }
        .buttonStyle(.plain)
        .accessibilityLabel(Text(title))
        .accessibilityHint(Text(title))
    }
}

/// Карточка профиля в списке на главном экране.
struct ProfileCard: View {
    let profile: PortalProfile
    let isSelected: Bool
    let isActiveConnection: Bool
    let isTunnelBusy: Bool
    let onSelect: () -> Void
    let onConnectToggle: () -> Void
    let onEdit: () -> Void
    let onQR: () -> Void
    let onShare: () -> Void
    let onDelete: () -> Void

    private var connectTitle: String {
        return isActiveConnection ? "Отключить" : "Подключить"
    }

    private var connectIcon: String {
        return isActiveConnection ? "stop.fill" : "play.fill"
    }

    private var connectGradient: LinearGradient {
        return isActiveConnection ? Theme.dangerGradient : Theme.accentGradient
    }

    private var iconSymbol: String {
        return profile.isAmnezia ? "shield.lefthalf.filled" : "globe.americas.fill"
    }

    private var iconTint: Color {
        return profile.isAmnezia ? Theme.accentSecondary : Theme.cyan
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            topRow
            badgesRow
            metaRow
            Rectangle()
                .fill(Theme.divider)
                .frame(height: 1)
            actionsRow
        }
        .portalCard(cornerRadius: 20, padding: 14, highlighted: isSelected)
        .contentShape(RoundedRectangle(cornerRadius: 20, style: .continuous))
        .onTapGesture { onSelect() }
    }

    private var topRow: some View {
        HStack(alignment: .top, spacing: 11) {
            ZStack {
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .fill(iconTint.opacity(0.14))
                    .frame(width: 40, height: 40)
                Image(systemName: iconSymbol)
                    .font(.system(size: 17, weight: .semibold))
                    .foregroundColor(iconTint)
            }
            VStack(alignment: .leading, spacing: 4) {
                Text(profile.name)
                    .font(.system(size: 16, weight: .semibold, design: .rounded))
                    .foregroundColor(Theme.textPrimary)
                    .lineLimit(2)
                    .multilineTextAlignment(.leading)
                Text(profile.endpointSummary)
                    .font(.system(size: 12, weight: .medium, design: .monospaced))
                    .foregroundColor(Theme.textSecondary)
                    .lineLimit(1)
                    .truncationMode(.middle)
            }
            Spacer(minLength: 4)
            Image(systemName: isSelected ? "checkmark.circle.fill" : "circle")
                .font(.system(size: 20, weight: .semibold))
                .foregroundColor(isSelected ? Theme.accent : Theme.textTertiary.opacity(0.55))
                .padding(.top, 2)
        }
    }

    private var badgesRow: some View {
        HStack(spacing: 6) {
            if profile.source == .warp {
                PillBadge("WARP", color: Theme.warning, icon: "bolt.fill")
            }
            if profile.isAmnezia {
                PillBadge("AmneziaWG", color: Theme.accentSecondary, icon: "lock.shield.fill")
            }
            if isActiveConnection {
                PillBadge("Активен", color: Theme.success, icon: "dot.radiowaves.left.and.right")
            }
            if profile.source == .qr {
                PillBadge("QR", color: Theme.cyan, icon: "qrcode")
            }
            Spacer(minLength: 0)
        }
    }

    private var metaRow: some View {
        HStack(spacing: 14) {
            HStack(spacing: 5) {
                Image(systemName: "network")
                    .font(.system(size: 10, weight: .semibold))
                Text("Пиров: \(profile.peerCount)")
                    .font(.system(size: 11, weight: .medium, design: .rounded))
            }
            HStack(spacing: 5) {
                Image(systemName: "clock")
                    .font(.system(size: 10, weight: .semibold))
                Text(PortalDateFormat.medium(profile.updatedAt))
                    .font(.system(size: 11, weight: .medium, design: .rounded))
                    .lineLimit(1)
                    .minimumScaleFactor(0.8)
            }
            Spacer(minLength: 0)
        }
        .foregroundColor(Theme.textTertiary)
    }

    private var actionsRow: some View {
        HStack(spacing: 7) {
            Button(action: onConnectToggle) {
                HStack(spacing: 6) {
                    Image(systemName: connectIcon)
                        .font(.system(size: 10, weight: .bold))
                    Text(connectTitle)
                        .font(.system(size: 12, weight: .semibold, design: .rounded))
                        .lineLimit(1)
                }
                .foregroundColor(.white)
                .padding(.horizontal, 12)
                .frame(height: 34)
                .background(Capsule().fill(AnyShapeStyle(connectGradient)))
                .opacity(isTunnelBusy ? 0.45 : 1.0)
            }
            .buttonStyle(.plain)
            .disabled(isTunnelBusy)
            .accessibilityLabel(Text("\(connectTitle) профиль \(profile.name)"))

            Spacer(minLength: 0)

            ProfileActionButton(icon: "qrcode", title: "QR-код профиля", tint: Theme.cyan, action: onQR)
            ProfileActionButton(icon: "square.and.arrow.up", title: "Поделиться .conf", tint: Theme.accent, action: onShare)
            ProfileActionButton(icon: "slider.horizontal.3", title: "Изменить профиль", tint: Theme.textSecondary, action: onEdit)
            ProfileActionButton(icon: "trash", title: "Удалить профиль", tint: Theme.danger, action: onDelete)
        }
    }
}

/// Заголовок секции с необязательной кнопкой справа.
struct PortalSectionHeader<Trailing: View>: View {
    let title: String
    let subtitle: String?
    let trailing: Trailing

    init(title: String, subtitle: String? = nil, @ViewBuilder trailing: () -> Trailing) {
        self.title = title
        self.subtitle = subtitle
        self.trailing = trailing()
    }

    var body: some View {
        HStack(alignment: .center, spacing: 10) {
            VStack(alignment: .leading, spacing: 2) {
                Text(title)
                    .font(.system(size: 18, weight: .bold, design: .rounded))
                    .foregroundColor(Theme.textPrimary)
                if let subtitle = subtitle, !subtitle.isEmpty {
                    Text(subtitle)
                        .font(.system(size: 12, weight: .medium, design: .rounded))
                        .foregroundColor(Theme.textTertiary)
                }
            }
            Spacer(minLength: 8)
            trailing
        }
    }
}

extension PortalSectionHeader where Trailing == EmptyView {
    init(title: String, subtitle: String? = nil) {
        self.title = title
        self.subtitle = subtitle
        self.trailing = EmptyView()
    }
}

/// Пустое состояние списка профилей.
struct EmptyProfilesView: View {
    var body: some View {
        VStack(spacing: 12) {
            ZStack {
                Circle()
                    .fill(Theme.accent.opacity(0.12))
                    .frame(width: 64, height: 64)
                Image(systemName: "square.stack.3d.up")
                    .font(.system(size: 26, weight: .semibold))
                    .foregroundColor(Theme.accent)
            }
            Text("Пока нет профилей")
                .font(.system(size: 16, weight: .semibold, design: .rounded))
                .foregroundColor(Theme.textPrimary)
            Text("Сгенерируйте бесплатный Cloudflare WARP, импортируйте файл .conf или QR-код либо создайте конфигурацию AmneziaWG вручную.")
                .font(.system(size: 13, weight: .regular, design: .rounded))
                .foregroundColor(Theme.textSecondary)
                .multilineTextAlignment(.center)
                .lineSpacing(3)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 8)
        .portalCard(cornerRadius: 20, padding: 18)
    }
}
