import Foundation
import UIKit
import CoreImage

/// Ошибки генерации QR-кода.
enum QRCodeError: LocalizedError {
    case empty
    case tooLarge(Int, Int)
    case generationFailed

    var errorDescription: String? {
        switch self {
        case .empty:
            return "Нет данных для QR-кода: конфигурация пуста."
        case .tooLarge(let bytes, let limit):
            return "Конфигурация занимает \(bytes) байт — это больше, чем надёжно помещается в QR-код (до \(limit) байт). Длинные поля I1–I5 (особенно сигнатура I1 у WARP) сильно увеличивают размер. Сгенерируйте WARP без сигнатуры I1, сохраните профиль в файл .conf или поделитесь им другим способом."
        case .generationFailed:
            return "Не удалось сформировать изображение QR-кода."
        }
    }
}

/// Генерация и разбор QR-кодов с конфигурациями.
enum QRCodeService {

    /// Практический предел длины содержимого QR-кода (версия 40, коррекция L — до 2953 байт,
    /// но сканеры камеры надёжно читают не всё; 2200 байт — безопасный потолок).
    static let maxPayloadBytes = 2200

    /// Создаёт чёрно-белое изображение QR-кода с тихой зоной вокруг.
    static func makeImage(from rawText: String, maxByteCount: Int = QRCodeService.maxPayloadBytes) throws -> UIImage {
        let payload = rawText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !payload.isEmpty else { throw QRCodeError.empty }
        let byteCount = payload.lengthOfBytes(using: .utf8)
        guard byteCount <= maxByteCount else { throw QRCodeError.tooLarge(byteCount, maxByteCount) }
        guard let data = payload.data(using: .utf8) else { throw QRCodeError.generationFailed }

        guard let filter = CIFilter(name: "CIQRCodeGenerator") else { throw QRCodeError.generationFailed }
        filter.setValue(data, forKey: "inputMessage")
        filter.setValue("L", forKey: "inputCorrectionLevel")
        guard let output = filter.outputImage else { throw QRCodeError.generationFailed }

        let extent = output.extent.integral
        let moduleWidth = max(21, extent.width)
        let quietModules: CGFloat = 6
        let totalModules = moduleWidth + quietModules * 2
        let scale = max(4, min(16, floor(CGFloat(1200) / totalModules)))
        let pixelSize = (moduleWidth + quietModules * 2) * scale

        let ciContext = CIContext(options: nil)
        guard let cgImage = ciContext.createCGImage(output, from: extent) else { throw QRCodeError.generationFailed }

        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        format.opaque = true
        let renderer = UIGraphicsImageRenderer(size: CGSize(width: pixelSize, height: pixelSize), format: format)
        let image = renderer.image { context in
            UIColor.white.setFill()
            context.fill(CGRect(x: 0, y: 0, width: pixelSize, height: pixelSize))
            context.cgContext.interpolationQuality = .none
            let inset = quietModules * scale
            context.cgContext.draw(cgImage, in: CGRect(x: inset, y: inset, width: extent.width * scale, height: extent.height * scale))
        }
        return image
    }

    // MARK: - Разбор отсканированного / вставленного содержимого

    /// Понимает: чистый текст `.conf`, base64/base64url от него и ссылку `portalwg://import?data=...`.
    /// Возвращает текст конфигурации или nil, если полезной нагрузки нет.
    static func decodePayload(_ raw: String) -> String? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }

        if trimmed.lowercased().hasPrefix("\(PortalConstants.urlScheme)://") {
            return configTextFromImportURL(trimmed)
        }
        if looksLikeConfig(trimmed) {
            return trimmed
        }
        if let decoded = decodeBase64Flexible(trimmed),
           let text = String(data: decoded, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines),
           looksLikeConfig(text) {
            return text
        }
        return nil
    }

    private static func configTextFromImportURL(_ raw: String) -> String? {
        guard let components = URLComponents(string: raw),
              components.scheme?.lowercased() == PortalConstants.urlScheme else { return nil }
        let items = components.queryItems ?? []
        guard let value = items.first(where: { $0.name.lowercased() == "data" })?.value, !value.isEmpty else { return nil }
        if let decoded = decodeBase64Flexible(value),
           let text = String(data: decoded, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines),
           looksLikeConfig(text) {
            return text
        }
        if looksLikeConfig(value) {
            return value
        }
        return nil
    }

    private static func looksLikeConfig(_ text: String) -> Bool {
        let lowered = text.lowercased()
        return lowered.contains("[interface]") || lowered.contains("[peer]")
    }

    /// Декодирует Base64 в обычном или URL-безопасном алфавите, с паддингом или без.
    static func decodeBase64Flexible(_ raw: String) -> Data? {
        var candidate = raw.components(separatedBy: .whitespacesAndNewlines).joined()
        guard !candidate.isEmpty else { return nil }
        candidate = candidate
            .replacingOccurrences(of: "-", with: "+")
            .replacingOccurrences(of: "_", with: "/")
        let remainder = candidate.count % 4
        if remainder == 1 { return nil }
        if remainder > 0 {
            candidate += String(repeating: "=", count: 4 - remainder)
        }
        return Data(base64Encoded: candidate, options: [])
    }
}
