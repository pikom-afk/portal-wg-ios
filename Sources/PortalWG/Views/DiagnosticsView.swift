import SwiftUI
import Combine
import UIKit
import NetworkExtension

/// Экран диагностики: состояние туннеля, App Group, версия движка и журнал событий.
struct DiagnosticsView: View {
    @EnvironmentObject private var model: AppViewModel

    @State private var logText: String = ""
    @State private var copiedLog = false
    @State private var logTimer = Timer.publish(every: 1.5, on: .main, in: .common).autoconnect()

    private let actionColumns = [
        GridItem(.flexible(), spacing: 10),
        GridItem(.flexible(), spacing: 10)
    ]

    var body: some View {
        ZStack {
            PortalBackground()
                .ignoresSafeArea()

            VStack(spacing: 0) {
                header
                ScrollView(showsIndicators: false) {
                    VStack(spacing: 14) {
                        stateCard
                        actionsCard
                        logCard
                    }
                    .padding(.horizontal, 18)
                    .padding(.top, 4)
                    .padding(.bottom, 28)
                }
            }
        }
        .preferredColorScheme(.dark)
        .onAppear {
            refreshLog()
            refreshEngine()
        }
        .onReceive(logTimer) { _ in
            refreshLog()
        }
        .onChange(of: model.vpnStatus) { _ in
            refreshEngine()
        }
    }

    // MARK: - Шапка

    private var header: some View {
        HStack(alignment: .center, spacing: 10) {
            ZStack {
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .fill(Theme.accentGradient)
                    .frame(width: 40, height: 40)
                Image(systemName: "waveform.path.ecg")
                    .font(.system(size: 17, weight: .bold))
                    .foregroundColor(.white)
            }
            VStack(alignment: .leading, spacing: 2) {
                Text("Диагностика")
                    .font(.system(size: 19, weight: .bold, design: .rounded))
                    .foregroundColor(Theme.textPrimary)
                Text("Состояние туннеля, App Group и журнал")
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
            .accessibilityLabel(Text("Закрыть диагностику"))
        }
        .padding(.horizontal, 18)
        .padding(.top, 18)
        .padding(.bottom, 12)
    }

    // MARK: - Состояние

    private var stateCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 8) {
                StatusPill(status: model.vpnStatus)
                Spacer(minLength: 0)
                Text(PortalAppInfo.versionLine)
                    .font(.system(size: 11, weight: .semibold, design: .rounded))
                    .foregroundColor(Theme.textTertiary)
            }

            Rectangle()
                .fill(Theme.divider)
                .frame(height: 1)

            VStack(spacing: 9) {
                infoRow("Профиль в туннеле", tunnelProfileText)
                infoRow("Выбранный профиль", model.selectedProfile?.name ?? "не выбран")
                infoRow("Сетевой движок", engineText, valueColor: model.engineVersion == nil ? Theme.textTertiary : Theme.success)
                infoRow("App Group", appGroupText, valueColor: PortalPaths.isAppGroupAvailable ? Theme.success : Theme.warning)
                infoRow("Каталог данных", PortalPaths.dataDirectoryURL.path, small: true)
                infoRow("active.conf", activeConfigText, valueColor: activeConfigExists ? Theme.textPrimary : Theme.textTertiary)
                infoRow("Профилей сохранено", "\(model.profiles.count)")
                infoRow("Реализация", "amneziawg-apple 3.1.6 · amneziawg-go")
            }
        }
        .portalCard(cornerRadius: 20, padding: 14)
    }

    private var tunnelProfileText: String {
        if let connected = model.connectedProfile, model.isTunnelActive {
            return "\(connected.name) (\(connected.endpointSummary))"
        }
        if model.isTunnelActive {
            return "подключение…"
        }
        return "не подключён"
    }

    private var engineText: String {
        if model.isTunnelActive {
            if let version = model.engineVersion, !version.isEmpty {
                return version
            }
            return model.isConnected ? "запрашиваем…" : "ожидает подключения"
        }
        return "доступен при подключённом туннеле"
    }

    private var appGroupText: String {
        if PortalPaths.isAppGroupAvailable {
            return "\(PortalConstants.appGroupID) — доступна"
        }
        return "недоступна, используется Application Support"
    }

    private var activeConfigExists: Bool {
        return FileManager.default.fileExists(atPath: PortalPaths.activeConfigURL.path)
    }

    private var activeConfigText: String {
        let url = PortalPaths.activeConfigURL
        guard let attributes = try? FileManager.default.attributesOfItem(atPath: url.path),
              let size = attributes[.size] as? NSNumber else {
            return "не найден"
        }
        return "\(url.lastPathComponent), \(size.intValue) байт"
    }

    private func infoRow(_ label: String, _ value: String, valueColor: Color = Theme.textPrimary, small: Bool = false) -> some View {
        HStack(alignment: .top, spacing: 10) {
            Text(label)
                .font(.system(size: 12, weight: .medium, design: .rounded))
                .foregroundColor(Theme.textTertiary)
                .frame(width: 118, alignment: .leading)
            Text(value)
                .font(.system(size: small ? 10.5 : 12,
                              weight: .semibold,
                              design: small ? .monospaced : .rounded))
                .foregroundColor(valueColor)
                .multilineTextAlignment(.leading)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    // MARK: - Действия

    private var actionsCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Операции")
                .font(.system(size: 14, weight: .bold, design: .rounded))
                .foregroundColor(Theme.textPrimary)

            LazyVGrid(columns: actionColumns, spacing: 10) {
                diagButton("Обновить", icon: "arrow.clockwise", tint: Theme.cyan) {
                    refreshLog()
                    refreshEngine()
                    model.refreshStatus()
                }
                diagButton("Ping расширения", icon: "waveform.path.ecg", tint: Theme.success) {
                    model.pingExtension()
                }
                .opacity(model.isConnected ? 1.0 : 0.5)

                diagButton("Применить профиль", icon: "arrow.triangle.2.circlepath", tint: Theme.accent) {
                    model.reloadSelectedProfileInTunnel()
                }
                .opacity(model.isConnected ? 1.0 : 0.5)

                diagButton(copiedLog ? "Журнал скопирован" : "Копировать журнал",
                           icon: copiedLog ? "checkmark.circle.fill" : "doc.on.doc",
                           tint: copiedLog ? Theme.success : Theme.textSecondary) {
                    copyLog()
                }
                .opacity(logText.isEmpty ? 0.5 : 1.0)
            }

            Button(action: clearLog) {
                HStack(spacing: 6) {
                    Image(systemName: "trash")
                        .font(.system(size: 12, weight: .semibold))
                    Text("Очистить журнал")
                        .font(.system(size: 13, weight: .semibold, design: .rounded))
                }
                .foregroundColor(Theme.danger)
                .frame(maxWidth: .infinity)
                .frame(height: 42)
                .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Theme.danger.opacity(0.1)))
                .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(Theme.danger.opacity(0.25), lineWidth: 1))
            }
            .buttonStyle(.plain)
            .disabled(logText.isEmpty)
            .opacity(logText.isEmpty ? 0.45 : 1.0)

            Text("«Применить профиль» записывает выбранный профиль в active.conf и просит расширение применить его без перезапуска туннеля.")
                .font(.system(size: 10.5, weight: .medium, design: .rounded))
                .foregroundColor(Theme.textTertiary)
                .fixedSize(horizontal: false, vertical: true)
                .lineSpacing(2)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .portalCard(cornerRadius: 20, padding: 14)
    }

    private func diagButton(_ title: String, icon: String, tint: Color, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: 7) {
                Image(systemName: icon)
                    .font(.system(size: 12, weight: .bold))
                Text(title)
                    .font(.system(size: 12, weight: .semibold, design: .rounded))
                    .lineLimit(1)
                    .minimumScaleFactor(0.72)
            }
            .foregroundColor(tint)
            .frame(maxWidth: .infinity)
            .frame(height: 42)
            .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(tint.opacity(0.1)))
            .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(tint.opacity(0.28), lineWidth: 1))
        }
        .buttonStyle(.plain)
        .accessibilityLabel(Text(title))
    }

    // MARK: - Журнал

    private var logCard: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 8) {
                Image(systemName: "doc.text.fill")
                    .font(.system(size: 13, weight: .semibold))
                    .foregroundColor(Theme.warning)
                Text("Журнал")
                    .font(.system(size: 14, weight: .bold, design: .rounded))
                    .foregroundColor(Theme.textPrimary)
                Spacer(minLength: 0)
                Text(logLineCountText)
                    .font(.system(size: 11, weight: .semibold, design: .rounded))
                    .foregroundColor(Theme.textTertiary)
            }

            ScrollViewReader { proxy in
                ScrollView {
                    VStack(alignment: .leading, spacing: 0) {
                        if logText.isEmpty {
                            Text("Журнал пока пуст. Подключите VPN или сгенерируйте WARP — события появятся здесь.")
                                .font(.system(size: 12, weight: .medium, design: .rounded))
                                .foregroundColor(Theme.textTertiary)
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .padding(12)
                        } else {
                            Text(logText)
                                .font(.system(size: 10, weight: .medium, design: .monospaced))
                                .foregroundColor(Color(hex: 0xC9D4EC))
                                .lineSpacing(2)
                                .textSelection(.enabled)
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .padding(10)
                        }
                        Color.clear
                            .frame(height: 1)
                            .id("portalwg-log-bottom")
                    }
                }
                .frame(height: 330)
                .background(RoundedRectangle(cornerRadius: 14, style: .continuous).fill(Theme.field))
                .overlay(RoundedRectangle(cornerRadius: 14, style: .continuous).stroke(Theme.stroke, lineWidth: 1))
                .onChange(of: logText) { _ in
                    proxy.scrollTo("portalwg-log-bottom", anchor: .bottom)
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .portalCard(cornerRadius: 20, padding: 14)
    }

    private var logLineCountText: String {
        if logText.isEmpty { return "0 строк" }
        let count = logText.components(separatedBy: "\n").filter { !$0.isEmpty }.count
        return "\(count) строк"
    }

    // MARK: - Логика

    private func refreshLog() {
        let text = PortalLog.recentText(maxLines: 500)
        if text != logText {
            logText = text
        }
    }

    private func refreshEngine() {
        if model.isConnected {
            model.refreshEngineVersion()
        }
    }

    private func copyLog() {
        guard !logText.isEmpty else { return }
        model.copyToPasteboard(logText, toast: "Журнал скопирован")
        withAnimation(.easeInOut(duration: 0.2)) {
            copiedLog = true
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.0) {
            withAnimation(.easeInOut(duration: 0.2)) {
                copiedLog = false
            }
        }
    }

    private func clearLog() {
        PortalLog.clear()
        refreshLog()
    }
}
