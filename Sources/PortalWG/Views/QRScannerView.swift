import SwiftUI
import AVFoundation
import UIKit

/// Сессия камеры для сканирования QR-кодов.
final class QRScannerSession: NSObject, ObservableObject, AVCaptureMetadataOutputObjectsDelegate {

    enum Status: Equatable {
        case requesting
        case running
        case denied
        case failed(String)
    }

    let session = AVCaptureSession()

    @Published private(set) var status: Status = .requesting
    @Published private(set) var torchAvailable = false

    /// Вызывается в главном потоке при распознавании QR-кода.
    var onCode: ((String) -> Void)?

    private let sessionQueue = DispatchQueue(label: "com.custom.portalwg.qr.session")
    private var isConfigured = false
    private var lastCode: String?
    private var lastCodeTime: Date = .distantPast

    func start() {
        switch AVCaptureDevice.authorizationStatus(for: .video) {
        case .authorized:
            configureAndRun()
        case .notDetermined:
            AVCaptureDevice.requestAccess(for: .video) { [weak self] granted in
                DispatchQueue.main.async {
                    guard let self = self else { return }
                    if granted {
                        self.configureAndRun()
                    } else {
                        self.status = .denied
                    }
                }
            }
        case .denied, .restricted:
            status = .denied
        @unknown default:
            status = .denied
        }
    }

    private func configureAndRun() {
        sessionQueue.async { [weak self] in
            guard let self = self else { return }
            if !self.isConfigured {
                self.session.beginConfiguration()
                self.session.sessionPreset = .high

                guard let device = AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: .back),
                      let input = try? AVCaptureDeviceInput(device: device),
                      self.session.canAddInput(input) else {
                    self.session.commitConfiguration()
                    DispatchQueue.main.async {
                        self.status = .failed("Камера недоступна. На симуляторе сканирование QR не работает — импортируйте файл .conf, сгенерируйте WARP или создайте профиль вручную.")
                    }
                    return
                }
                self.session.addInput(input)

                let output = AVCaptureMetadataOutput()
                guard self.session.canAddOutput(output) else {
                    self.session.commitConfiguration()
                    DispatchQueue.main.async {
                        self.status = .failed("Не удалось инициализировать распознавание QR-кодов на этом устройстве.")
                    }
                    return
                }
                self.session.addOutput(output)
                output.setMetadataObjectsDelegate(self, queue: DispatchQueue.main)
                if output.availableMetadataObjectTypes.contains(.qr) {
                    output.metadataObjectTypes = [.qr]
                } else {
                    output.metadataObjectTypes = output.availableMetadataObjectTypes
                }
                self.session.commitConfiguration()
                self.isConfigured = true
                DispatchQueue.main.async {
                    self.torchAvailable = device.hasTorch
                    self.status = .running
                }
            }
            if !self.session.isRunning {
                self.session.startRunning()
            }
        }
    }

    func stop() {
        sessionQueue.async { [weak self] in
            guard let self = self else { return }
            if self.session.isRunning {
                self.session.stopRunning()
            }
        }
        DispatchQueue.main.async {
            guard let device = AVCaptureDevice.default(for: .video), device.hasTorch, device.torchMode == .on else { return }
            do {
                try device.lockForConfiguration()
                device.torchMode = .off
                device.unlockForConfiguration()
            } catch {
                // Фонарик уже выключен или недоступен — игнорируем.
            }
        }
    }

    func toggleTorch() {
        guard let device = AVCaptureDevice.default(for: .video), device.hasTorch else { return }
        do {
            try device.lockForConfiguration()
            if device.torchMode == .on {
                device.torchMode = .off
            } else {
                try device.setTorchModeOn(level: AVCaptureDevice.maxAvailableTorchLevel)
            }
            device.unlockForConfiguration()
        } catch {
            PortalLog.warning("QR", "Не удалось переключить фонарик: \(error.localizedDescription)")
        }
    }

    // MARK: - AVCaptureMetadataOutputObjectsDelegate

    func metadataOutput(_ output: AVCaptureMetadataOutput,
                        didOutput metadataObjects: [AVMetadataObject],
                        from connection: AVCaptureConnection) {
        guard let object = metadataObjects.first as? AVMetadataMachineReadableCodeObject,
              object.type == .qr,
              let value = object.stringValue,
              !value.isEmpty else { return }
        let now = Date()
        if value == lastCode && now.timeIntervalSince(lastCodeTime) < 2.0 {
            return
        }
        lastCode = value
        lastCodeTime = now
        onCode?(value)
    }
}

/// Слой предпросмотра камеры.
struct CameraPreview: UIViewRepresentable {
    let session: AVCaptureSession

    final class PreviewView: UIView {
        override class var layerClass: AnyClass {
            return AVCaptureVideoPreviewLayer.self
        }

        var previewLayer: AVCaptureVideoPreviewLayer {
            return layer as! AVCaptureVideoPreviewLayer
        }
    }

    func makeUIView(context: Context) -> PreviewView {
        let view = PreviewView()
        view.backgroundColor = .black
        view.previewLayer.session = session
        view.previewLayer.videoGravity = .resizeAspectFill
        return view
    }

    func updateUIView(_ uiView: PreviewView, context: Context) {
        if uiView.previewLayer.session !== session {
            uiView.previewLayer.session = session
        }
    }
}

/// Уголки рамки сканирования.
struct ScanFrameShape: Shape {
    var cornerLength: CGFloat = 30

    func path(in rect: CGRect) -> Path {
        var path = Path()
        let length = min(cornerLength, min(rect.width, rect.height) / 2)

        // Верхний левый угол.
        path.move(to: CGPoint(x: rect.minX, y: rect.minY + length))
        path.addLine(to: CGPoint(x: rect.minX, y: rect.minY))
        path.addLine(to: CGPoint(x: rect.minX + length, y: rect.minY))

        // Верхний правый угол.
        path.move(to: CGPoint(x: rect.maxX - length, y: rect.minY))
        path.addLine(to: CGPoint(x: rect.maxX, y: rect.minY))
        path.addLine(to: CGPoint(x: rect.maxX, y: rect.minY + length))

        // Нижний правый угол.
        path.move(to: CGPoint(x: rect.maxX, y: rect.maxY - length))
        path.addLine(to: CGPoint(x: rect.maxX, y: rect.maxY))
        path.addLine(to: CGPoint(x: rect.maxX - length, y: rect.maxY))

        // Нижний левый угол.
        path.move(to: CGPoint(x: rect.minX + length, y: rect.maxY))
        path.addLine(to: CGPoint(x: rect.minX, y: rect.maxY))
        path.addLine(to: CGPoint(x: rect.minX, y: rect.maxY - length))

        return path
    }
}

/// Полноэкранный сканер QR-кодов.
struct QRScannerView: View {
    @EnvironmentObject private var model: AppViewModel
    @StateObject private var scanner = QRScannerSession()
    @State private var torchOn = false

    var body: some View {
        ZStack {
            Color.black
                .ignoresSafeArea()

            CameraPreview(session: scanner.session)
                .ignoresSafeArea()

            Color.black
                .opacity(scanner.status == .running ? 0.3 : 0.65)
                .ignoresSafeArea()

            if scanner.status == .running {
                GeometryReader { geo in
                    let side = min(geo.size.width - 72, 300)
                    ScanFrameShape()
                        .stroke(Theme.cyan, style: StrokeStyle(lineWidth: 4, lineCap: .round, lineJoin: .round))
                        .frame(width: side, height: side)
                        .position(x: geo.size.width / 2, y: geo.size.height / 2 - 26)
                        .shadow(color: Theme.cyan.opacity(0.6), radius: 12, x: 0, y: 0)
                }
                .ignoresSafeArea()
            }

            VStack(spacing: 0) {
                topBar
                Spacer()
                if scanner.status == .running {
                    VStack(spacing: 7) {
                        Text("Наведите камеру на QR-код")
                            .font(.system(size: 16, weight: .bold, design: .rounded))
                            .foregroundColor(.white)
                        Text("Подойдёт сырой текст .conf, base64 или ссылка portalwg://import?data=…")
                            .font(.system(size: 12, weight: .medium, design: .rounded))
                            .foregroundColor(Theme.textSecondary)
                            .multilineTextAlignment(.center)
                            .lineSpacing(2)
                    }
                    .padding(.horizontal, 30)
                    .padding(.bottom, 34)
                }
            }

            statusOverlay
        }
        .preferredColorScheme(.dark)
        .onAppear {
            scanner.onCode = { code in
                model.importScannedPayload(code)
            }
            scanner.start()
        }
        .onDisappear {
            scanner.stop()
        }
    }

    // MARK: - Верхняя панель

    private var topBar: some View {
        HStack(spacing: 10) {
            Button(action: { model.route = nil }) {
                Image(systemName: "xmark")
                    .font(.system(size: 14, weight: .bold))
                    .foregroundColor(.white)
                    .frame(width: 40, height: 40)
                    .background(Circle().fill(Color.black.opacity(0.45)))
                    .overlay(Circle().stroke(Color.white.opacity(0.18), lineWidth: 1))
            }
            .buttonStyle(.plain)
            .accessibilityLabel(Text("Закрыть сканер"))

            Spacer(minLength: 0)

            Text("Сканирование QR")
                .font(.system(size: 17, weight: .bold, design: .rounded))
                .foregroundColor(.white)

            Spacer(minLength: 0)

            Button(action: {
                scanner.toggleTorch()
                torchOn.toggle()
            }) {
                Image(systemName: torchOn ? "flashlight.on.fill" : "flashlight.off.fill")
                    .font(.system(size: 14, weight: .bold))
                    .foregroundColor(torchOn ? Theme.warning : .white)
                    .frame(width: 40, height: 40)
                    .background(Circle().fill(Color.black.opacity(0.45)))
                    .overlay(Circle().stroke(Color.white.opacity(0.18), lineWidth: 1))
            }
            .buttonStyle(.plain)
            .opacity(scanner.torchAvailable ? 1.0 : 0.0)
            .disabled(!scanner.torchAvailable)
            .accessibilityLabel(Text(torchOn ? "Выключить фонарик" : "Включить фонарик"))
        }
        .padding(.horizontal, 18)
        .padding(.top, 14)
    }

    // MARK: - Состояния доступа к камере

    @ViewBuilder
    private var statusOverlay: some View {
        if scanner.status == .requesting {
            VStack(spacing: 12) {
                ProgressView()
                    .progressViewStyle(CircularProgressViewStyle(tint: .white))
                    .scaleEffect(1.2)
                Text("Запрашиваем доступ к камере…")
                    .font(.system(size: 13, weight: .semibold, design: .rounded))
                    .foregroundColor(Theme.textSecondary)
            }
            .padding(22)
            .background(RoundedRectangle(cornerRadius: 20, style: .continuous).fill(Theme.card.opacity(0.95)))
            .overlay(RoundedRectangle(cornerRadius: 20, style: .continuous).stroke(Theme.stroke, lineWidth: 1))
        } else if scanner.status == .denied {
            VStack(spacing: 12) {
                Image(systemName: "camera.fill")
                    .font(.system(size: 30, weight: .semibold))
                    .foregroundColor(Theme.warning)
                Text("Нет доступа к камере")
                    .font(.system(size: 18, weight: .bold, design: .rounded))
                    .foregroundColor(Theme.textPrimary)
                Text("Разрешите Portal WG использовать камеру в «Настройки → Portal WG», чтобы сканировать QR-коды. Также можно импортировать файл .conf или вставить конфигурацию вручную в редакторе.")
                    .font(.system(size: 13, weight: .medium, design: .rounded))
                    .foregroundColor(Theme.textSecondary)
                    .multilineTextAlignment(.center)
                    .lineSpacing(3)
                Button(action: openSystemSettings) {
                    Label("Открыть настройки", systemImage: "gearshape.fill")
                }
                .buttonStyle(PortalPrimaryButtonStyle(height: 46))
                Button(action: { model.route = nil }) {
                    Text("Закрыть")
                }
                .buttonStyle(PortalSecondaryButtonStyle(tint: Theme.textSecondary, height: 42))
            }
            .padding(22)
            .frame(maxWidth: 340)
            .background(RoundedRectangle(cornerRadius: 24, style: .continuous).fill(Theme.card.opacity(0.97)))
            .overlay(RoundedRectangle(cornerRadius: 24, style: .continuous).stroke(Theme.strokeStrong, lineWidth: 1))
            .padding(.horizontal, 26)
        } else if case .failed(let message) = scanner.status {
            VStack(spacing: 12) {
                Image(systemName: "exclamationmark.triangle.fill")
                    .font(.system(size: 30, weight: .semibold))
                    .foregroundColor(Theme.warning)
                Text("Камера недоступна")
                    .font(.system(size: 18, weight: .bold, design: .rounded))
                    .foregroundColor(Theme.textPrimary)
                Text(message)
                    .font(.system(size: 13, weight: .medium, design: .rounded))
                    .foregroundColor(Theme.textSecondary)
                    .multilineTextAlignment(.center)
                    .lineSpacing(3)
                Button(action: { model.route = nil }) {
                    Text("Понятно")
                }
                .buttonStyle(PortalPrimaryButtonStyle(height: 46))
            }
            .padding(22)
            .frame(maxWidth: 340)
            .background(RoundedRectangle(cornerRadius: 24, style: .continuous).fill(Theme.card.opacity(0.97)))
            .overlay(RoundedRectangle(cornerRadius: 24, style: .continuous).stroke(Theme.strokeStrong, lineWidth: 1))
            .padding(.horizontal, 26)
        }
    }

    private func openSystemSettings() {
        guard let url = URL(string: UIApplication.openSettingsURLString) else { return }
        UIApplication.shared.open(url, options: [:], completionHandler: nil)
    }
}
