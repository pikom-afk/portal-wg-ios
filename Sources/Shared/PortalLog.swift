import Foundation

/// Простой потокобезопасный файловый логгер. Файл лога лежит в App Group,
/// поэтому приложение и расширение пишут в один журнал (когда App Group доступна).
public final class PortalLog {

    public enum Level: String {
        case debug = "DEBUG"
        case info = "INFO"
        case warning = "WARN"
        case error = "ERROR"
    }

    public static let didChangeNotification = Notification.Name("PortalWG.logDidChange")

    private static let queue = DispatchQueue(label: "com.custom.portalwg.logger")
    private static let maxFileSize = 192 * 1024
    private static let trimTarget = 96 * 1024
    private static let dateFormatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "yyyy-MM-dd HH:mm:ss.SSS"
        return formatter
    }()

    public static func debug(_ category: String, _ message: String) {
        write(.debug, category, message)
    }

    public static func info(_ category: String, _ message: String) {
        write(.info, category, message)
    }

    public static func warning(_ category: String, _ message: String) {
        write(.warning, category, message)
    }

    public static func error(_ category: String, _ message: String) {
        write(.error, category, message)
    }

    public static func write(_ level: Level, _ category: String, _ message: String) {
        let timestamp = dateFormatter.string(from: Date())
        let line = "\(timestamp) [\(level.rawValue)] [\(category)] \(message)\n"
        queue.async {
            append(line)
        }
    }

    private static func append(_ line: String) {
        let url = PortalPaths.logFileURL
        let fileManager = FileManager.default
        if !fileManager.fileExists(atPath: url.path) {
            fileManager.createFile(atPath: url.path, contents: nil, attributes: nil)
        }
        guard let handle = try? FileHandle(forWritingTo: url) else { return }
        defer { try? handle.close() }
        do {
            try handle.seekToEnd()
            if let data = line.data(using: .utf8) {
                try handle.write(contentsOf: data)
            }
        } catch {
            return
        }
        let size = (try? handle.offset()) ?? 0
        if size > UInt64(maxFileSize) {
            trim(at: url)
        }
        NotificationCenter.default.post(name: didChangeNotification, object: nil)
    }

    private static func trim(at url: URL) {
        guard let data = try? Data(contentsOf: url) else { return }
        let keep = data.suffix(trimTarget)
        if let firstNewline = keep.firstIndex(of: 0x0A), firstNewline < keep.endIndex {
            let trimmed = keep[keep.index(after: firstNewline)...]
            try? Data(trimmed).write(to: url, options: .atomic)
        } else {
            try? Data(keep).write(to: url, options: .atomic)
        }
    }

    /// Последние строки журнала (синхронно).
    public static func recentText(maxLines: Int = 400) -> String {
        return queue.sync {
            guard let data = try? Data(contentsOf: PortalPaths.logFileURL),
                  let text = String(data: data, encoding: .utf8) else {
                return ""
            }
            let lines = text.components(separatedBy: "\n").filter { !$0.isEmpty }
            return lines.suffix(maxLines).joined(separator: "\n")
        }
    }

    public static func clear() {
        queue.sync {
            try? FileManager.default.removeItem(at: PortalPaths.logFileURL)
        }
        NotificationCenter.default.post(name: didChangeNotification, object: nil)
    }
}
