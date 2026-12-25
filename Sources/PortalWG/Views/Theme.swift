import SwiftUI
import NetworkExtension

extension Color {
    init(hex: UInt32, opacity: Double = 1.0) {
        let red = Double((hex >> 16) & 0xFF) / 255.0
        let green = Double((hex >> 8) & 0xFF) / 255.0
        let blue = Double(hex & 0xFF) / 255.0
        self.init(.sRGB, red: red, green: green, blue: blue, opacity: opacity)
    }
}

/// Тёмная палитра и градиенты Portal WG.
enum Theme {
    static let background = Color(hex: 0x060913)
    static let backgroundElevated = Color(hex: 0x0B1120)
    static let card = Color(hex: 0x111A2E)
    static let cardElevated = Color(hex: 0x18233C)
    static let field = Color(hex: 0x0A101D)
    static let stroke = Color.white.opacity(0.08)
    static let strokeStrong = Color.white.opacity(0.16)
    static let divider = Color.white.opacity(0.06)

    static let accent = Color(hex: 0x4F8CFF)
    static let accentSecondary = Color(hex: 0x9B6BFF)
    static let cyan = Color(hex: 0x38D6F5)
    static let success = Color(hex: 0x2EE6A8)
    static let warning = Color(hex: 0xFFB224)
    static let danger = Color(hex: 0xFF5D73)

    static let textPrimary = Color(hex: 0xF5F8FF)
    static let textSecondary = Color(hex: 0xA4B1CE)
    static let textTertiary = Color(hex: 0x6C7997)

    static let accentGradient = LinearGradient(
        colors: [Color(hex: 0x3D7BFF), Color(hex: 0x8E5BFF)],
        startPoint: .topLeading,
        endPoint: .bottomTrailing
    )

    static let dangerGradient = LinearGradient(
        colors: [Color(hex: 0xFF6B7F), Color(hex: 0xE0335A)],
        startPoint: .topLeading,
        endPoint: .bottomTrailing
    )

    static let successGradient = LinearGradient(
        colors: [Color(hex: 0x1FCB96), Color(hex: 0x2E9BFF)],
        startPoint: .topLeading,
        endPoint: .bottomTrailing
    )

    static let warningGradient = LinearGradient(
        colors: [Color(hex: 0xFFB224), Color(hex: 0xFF7A45)],
        startPoint: .topLeading,
        endPoint: .bottomTrailing
    )

    static let idleGradient = LinearGradient(
        colors: [Color(hex: 0x27324F), Color(hex: 0x1A2238)],
        startPoint: .topLeading,
        endPoint: .bottomTrailing
    )
}

/// Фон приложения с мягкими цветными пятнами.
struct PortalBackground: View {
    var body: some View {
        ZStack {
            Theme.background
            Circle()
                .fill(RadialGradient(colors: [Theme.accent.opacity(0.34), Color.clear], center: .center, startRadius: 0, endRadius: 300))
                .frame(width: 600, height: 600)
                .offset(x: -150, y: -360)
            Circle()
                .fill(RadialGradient(colors: [Theme.accentSecondary.opacity(0.26), Color.clear], center: .center, startRadius: 0, endRadius: 290))
                .frame(width: 560, height: 560)
                .offset(x: 180, y: 300)
            LinearGradient(colors: [Color.clear, Theme.background.opacity(0.55)], startPoint: .top, endPoint: .bottom)
        }
    }
}

/// Фирменная «стеклянная» карточка.
struct PortalCardModifier: ViewModifier {
    var cornerRadius: CGFloat = 22
    var padding: CGFloat = 16
    var highlighted: Bool = false

    func body(content: Content) -> some View {
        content
            .padding(padding)
            .background(
                RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                    .fill(
                        LinearGradient(colors: [Theme.card.opacity(0.96), Theme.backgroundElevated.opacity(0.97)],
                                       startPoint: .topLeading,
                                       endPoint: .bottomTrailing)
                    )
            )
            .overlay(
                RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                    .stroke(highlighted ? AnyShapeStyle(Theme.accentGradient) : AnyShapeStyle(Theme.stroke),
                            lineWidth: highlighted ? 1.5 : 1)
            )
            .shadow(color: Color.black.opacity(0.35), radius: 18, x: 0, y: 10)
    }
}

extension View {
    func portalCard(cornerRadius: CGFloat = 22, padding: CGFloat = 16, highlighted: Bool = false) -> some View {
        return modifier(PortalCardModifier(cornerRadius: cornerRadius, padding: padding, highlighted: highlighted))
    }
}

/// Основная кнопка с градиентом.
struct PortalPrimaryButtonStyle: ButtonStyle {
    var gradient: LinearGradient = Theme.accentGradient
    var height: CGFloat = 48

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.system(size: 15, weight: .semibold, design: .rounded))
            .foregroundColor(.white)
            .frame(maxWidth: .infinity)
            .frame(height: height)
            .background(
                RoundedRectangle(cornerRadius: 14, style: .continuous)
                    .fill(gradient)
                    .opacity(configuration.isPressed ? 0.85 : 1)
            )
            .overlay(
                RoundedRectangle(cornerRadius: 14, style: .continuous)
                    .stroke(Color.white.opacity(0.18), lineWidth: 1)
            )
            .shadow(color: Theme.accent.opacity(configuration.isPressed ? 0.1 : 0.35), radius: 12, x: 0, y: 6)
            .scaleEffect(configuration.isPressed ? 0.98 : 1)
    }
}

/// Второстепенная кнопка: полупрозрачный фон и тонкая обводка.
struct PortalSecondaryButtonStyle: ButtonStyle {
    var tint: Color = Theme.textPrimary
    var height: CGFloat = 44

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.system(size: 14, weight: .semibold, design: .rounded))
            .foregroundColor(tint)
            .frame(maxWidth: .infinity)
            .frame(height: height)
            .background(
                RoundedRectangle(cornerRadius: 13, style: .continuous)
                    .fill(Color.white.opacity(configuration.isPressed ? 0.14 : 0.07))
            )
            .overlay(
                RoundedRectangle(cornerRadius: 13, style: .continuous)
                    .stroke(Theme.strokeStrong, lineWidth: 1)
            )
            .scaleEffect(configuration.isPressed ? 0.98 : 1)
    }
}

/// Подписи у статуса VPN.
extension NEVPNStatus {
    var portalTitle: String {
        switch self {
        case .connected:
            return "Подключено"
        case .connecting:
            return "Подключение…"
        case .disconnecting:
            return "Отключение…"
        case .reasserting:
            return "Переподключение…"
        case .disconnected, .invalid:
            return "Отключено"
        @unknown default:
            return "Неизвестно"
        }
    }

    var portalColor: Color {
        switch self {
        case .connected:
            return Theme.success
        case .connecting, .reasserting:
            return Theme.warning
        case .disconnecting:
            return Theme.cyan
        case .disconnected, .invalid:
            return Theme.textTertiary
        @unknown default:
            return Theme.textTertiary
        }
    }

    var portalGradient: LinearGradient {
        switch self {
        case .connected:
            return Theme.successGradient
        case .connecting, .reasserting:
            return Theme.warningGradient
        case .disconnecting:
            return Theme.accentGradient
        case .disconnected, .invalid:
            return Theme.idleGradient
        @unknown default:
            return Theme.idleGradient
        }
    }

    var portalIcon: String {
        switch self {
        case .connected:
            return "checkmark.shield.fill"
        case .connecting, .reasserting:
            return "arrow.triangle.2.circlepath"
        case .disconnecting:
            return "xmark.circle.fill"
        case .disconnected, .invalid:
            return "shield.lefthalf.filled"
        @unknown default:
            return "shield.lefthalf.filled"
        }
    }
}

/// Сведения о сборке.
enum PortalAppInfo {
    static var version: String {
        return Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "1.0.0"
    }

    static var build: String {
        return Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "1"
    }

    static var versionLine: String {
        return "Версия \(version) (\(build))"
    }
}

/// Единое форматирование дат в списке профилей.
enum PortalDateFormat {
    private static let formatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "ru_RU")
        formatter.dateFormat = "d MMM yyyy, HH:mm"
        return formatter
    }()

    static func medium(_ date: Date) -> String {
        return formatter.string(from: date)
    }
}
