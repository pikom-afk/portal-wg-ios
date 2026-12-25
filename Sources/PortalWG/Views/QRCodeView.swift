import SwiftUI
import UIKit

/// Лист с QR-кодом профиля (или понятным объяснением, почему конфигурация не помещается).
struct QRCodeView: View {
    let profile: PortalProfile

    @EnvironmentObject private var model: AppViewModel
    @State private var qrImage: UIImage?
    @State private var qrError: String?
    @State private var shareURL: URL?
    @State private var copied = false

    private var byteCount: Int {
        return profile.configText.lengthOfBytes(using: .utf8)
    }

    private var shareSheetBinding: Binding<Bool> {
        return Binding(
            get: { shareURL != nil },
            set: { newValue in
                if !newValue { shareURL = nil }
            }
        )
    }

    var body: some View {
        ZStack {
            PortalBackground()
                .ignoresSafeArea()

            VStack(spacing: 0) {
                header
                ScrollView(showsIndicators: false) {
                    VStack(spacing: 14) {
                        if let image = qrImage {
                            qrCard(image)
                        } else if let error = qrError {
                            errorCard(error)
                        } else {
                            ProgressView()
                                .progressViewStyle(CircularProgressViewStyle(tint: .white))
                                .padding(.top, 60)
                        }
                        actionsCard
                    }
                    .padding(.horizontal, 18)
                    .padding(.top, 4)
                    .padding(.bottom, 28)
                }
            }
        }
        .preferredColorScheme(.dark)
        .onAppear(perform: generateQR)
        .sheet(isPresented: shareSheetBinding) {
            if let url = shareURL {
                ShareSheet(activityItems: [url])
                    .ignoresSafeArea()
            }
        }
    }

    // MARK: - Шапка

    private var header: some View {
        HStack(alignment: .center, spacing: 10) {
            ZStack {
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .fill(Theme.successGradient)
                    .frame(width: 40, height: 40)
                Image(systemName: "qrcode")
                    .font(.system(size: 17, weight: .bold))
                    .foregroundColor(.white)
            }
            VStack(alignment: .leading, spacing: 2) {
                Text("QR-код профиля")
                    .font(.system(size: 19, weight: .bold, design: .rounded))
                    .foregroundColor(Theme.textPrimary)
                Text(profile.name)
                    .font(.system(size: 12, weight: .medium, design: .rounded))
                    .foregroundColor(Theme.textTertiary)
                    .lineLimit(1)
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
            .accessibilityLabel(Text("Закрыть QR-код"))
        }
        .padding(.horizontal, 18)
        .padding(.top, 18)
        .padding(.bottom, 12)
    }

    // MARK: - Карточка с QR

    private func qrCard(_ image: UIImage) -> some View {
        VStack(spacing: 14) {
            Image(uiImage: image)
                .interpolation(.none)
                .resizable()
                .scaledToFit()
                .frame(maxWidth: 270, maxHeight: 270)
                .padding(10)
                .background(
                    RoundedRectangle(cornerRadius: 18, style: .continuous)
                        .fill(Color.white)
                )
                .shadow(color: Color.black.opacity(0.35), radius: 16, x: 0, y: 8)
                .accessibilityLabel(Text("QR-код конфигурации профиля \(profile.name)"))

            VStack(spacing: 5) {
                Text(profile.endpointSummary)
                    .font(.system(size: 13, weight: .semibold, design: .monospaced))
                    .foregroundColor(Theme.textPrimary)
                    .lineLimit(1)
                    .truncationMode(.middle)
                Text("Размер конфигурации: \(byteCount) байт из \(QRCodeService.maxPayloadBytes) допустимых для QR.")
                    .font(.system(size: 11, weight: .medium, design: .rounded))
                    .foregroundColor(Theme.textTertiary)
                    .multilineTextAlignment(.center)
            }
        }
        .frame(maxWidth: .infinity)
        .portalCard(cornerRadius: 24, padding: 18)
    }

    private func errorCard(_ message: String) -> some View {
        VStack(spacing: 12) {
            ZStack {
                Circle()
                    .fill(Theme.warning.opacity(0.14))
                    .frame(width: 64, height: 64)
                Image(systemName: "qrcode")
                    .font(.system(size: 26, weight: .semibold))
                    .foregroundColor(Theme.warning)
            }
            Text("Не помещается в QR-код")
                .font(.system(size: 17, weight: .bold, design: .rounded))
                .foregroundColor(Theme.textPrimary)
            Text(message)
                .font(.system(size: 13, weight: .medium, design: .rounded))
                .foregroundColor(Theme.textSecondary)
                .multilineTextAlignment(.center)
                .lineSpacing(3)
                .fixedSize(horizontal: false, vertical: true)
            Text("Размер конфигурации: \(byteCount) байт, допустимо: \(QRCodeService.maxPayloadBytes) байт.")
                .font(.system(size: 11, weight: .semibold, design: .rounded))
                .foregroundColor(Theme.textTertiary)
            VStack(alignment: .leading, spacing: 6) {
                tipRow("Поделитесь файлом .conf — кнопка ниже.")
                tipRow("Для WARP перегенерируйте профиль с выключенной сигнатурой I1 — конфиг уменьшится примерно до 0.6 КБ.")
                tipRow("В редакторе можно сократить или очистить поля I1–I5.")
            }
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: 14, style: .continuous).fill(Color.white.opacity(0.04)))
        }
        .frame(maxWidth: .infinity)
        .portalCard(cornerRadius: 24, padding: 18)
    }

    private func tipRow(_ text: String) -> some View {
        HStack(alignment: .top, spacing: 7) {
            Image(systemName: "circle.fill")
                .font(.system(size: 4, weight: .bold))
                .foregroundColor(Theme.cyan)
                .padding(.top, 6)
            Text(text)
                .font(.system(size: 12, weight: .medium, design: .rounded))
                .foregroundColor(Theme.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
                .lineSpacing(2)
        }
    }

    // MARK: - Действия

    private var actionsCard: some View {
        VStack(spacing: 10) {
            Button(action: shareConfiguration) {
                Label("Поделиться .conf", systemImage: "square.and.arrow.up")
            }
            .buttonStyle(PortalPrimaryButtonStyle(height: 48))

            Button(action: copyConfiguration) {
                Label(copied ? "Скопировано" : "Копировать конфигурацию",
                      systemImage: copied ? "checkmark.circle.fill" : "doc.on.doc")
            }
            .buttonStyle(PortalSecondaryButtonStyle(tint: copied ? Theme.success : Theme.textPrimary, height: 46))
        }
        .portalCard(cornerRadius: 20, padding: 14)
    }

    // MARK: - Логика

    private func generateQR() {
        guard qrImage == nil, qrError == nil else { return }
        do {
            qrImage = try QRCodeService.makeImage(from: profile.configText)
            qrError = nil
        } catch {
            qrImage = nil
            qrError = error.localizedDescription
        }
    }

    private func shareConfiguration() {
        if let url = model.makeShareFile(for: profile) {
            shareURL = url
        }
    }

    private func copyConfiguration() {
        model.copyToPasteboard(profile.configText, toast: "Конфигурация скопирована")
        withAnimation(.easeInOut(duration: 0.2)) {
            copied = true
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.0) {
            withAnimation(.easeInOut(duration: 0.2)) {
                copied = false
            }
        }
    }
}
