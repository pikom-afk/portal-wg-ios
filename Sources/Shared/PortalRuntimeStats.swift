import Foundation

/// Статистика одного пира из UAPI-ответа WireGuard (`getRuntimeConfiguration`).
public struct PortalPeerRuntimeStats: Equatable {
    public var publicKeyHex: String = ""
    public var endpoint: String?
    public var lastHandshake: Date?
    public var rxBytes: UInt64 = 0
    public var txBytes: UInt64 = 0
    public var persistentKeepalive: String?

    public init(publicKeyHex: String = "") {
        self.publicKeyHex = publicKeyHex
    }
}

/// Разобранный runtime-конфиг туннеля.
public struct PortalRuntimeStats: Equatable {
    public var listenPort: UInt16?
    public var peers: [PortalPeerRuntimeStats] = []

    public init(listenPort: UInt16? = nil, peers: [PortalPeerRuntimeStats] = []) {
        self.listenPort = listenPort
        self.peers = peers
    }

    public var totalRxBytes: UInt64 {
        peers.reduce(0) { $0 &+ $1.rxBytes }
    }

    public var totalTxBytes: UInt64 {
        peers.reduce(0) { $0 &+ $1.txBytes }
    }

    /// Самый свежий (последний) handshake среди пиров.
    public var latestHandshake: Date? {
        peers.compactMap { $0.lastHandshake }.max()
    }

    /// Есть ли завершённый handshake не старше `maxAge` секунд.
    public func hasRecentHandshake(now: Date = Date(), maxAge: TimeInterval = 180) -> Bool {
        guard let latest = latestHandshake else { return false }
        return now.timeIntervalSince(latest) <= maxAge
    }

    /// Пир с самым свежим handshake (или первый).
    public var primaryPeer: PortalPeerRuntimeStats? {
        peers.max { ($0.lastHandshake ?? .distantPast) < ($1.lastHandshake ?? .distantPast) } ?? peers.first
    }

    /// Разбор UAPI-вывода `wgGetConfig` / `getRuntimeConfiguration`.
    public static func parse(uapi: String) -> PortalRuntimeStats {
        var stats = PortalRuntimeStats()
        var current: PortalPeerRuntimeStats?
        var handshakeSeconds: UInt64 = 0
        var handshakeNanos: UInt64 = 0

        func flushPeer() {
            if var peer = current {
                if handshakeSeconds != 0 {
                    let interval = TimeInterval(handshakeSeconds) + TimeInterval(handshakeNanos) / 1_000_000_000.0
                    peer.lastHandshake = Date(timeIntervalSince1970: interval)
                }
                stats.peers.append(peer)
            }
            current = nil
            handshakeSeconds = 0
            handshakeNanos = 0
        }

        let normalized = uapi.replacingOccurrences(of: "\r\n", with: "\n")
        for rawLine in normalized.components(separatedBy: "\n") {
            let line = rawLine.trimmingCharacters(in: .whitespaces)
            if line.isEmpty {
                flushPeer()
                continue
            }
            guard let equalsIndex = line.firstIndex(of: "=") else { continue }
            let key = String(line[..<equalsIndex]).trimmingCharacters(in: .whitespaces).lowercased()
            let value = String(line[line.index(after: equalsIndex)...]).trimmingCharacters(in: .whitespaces)

            if key == "public_key" {
                flushPeer()
                current = PortalPeerRuntimeStats(publicKeyHex: value)
                continue
            }
            if current == nil {
                // Параметры интерфейса до первого public_key.
                if key == "listen_port" {
                    stats.listenPort = UInt16(value)
                }
                continue
            }
            switch key {
            case "endpoint":
                current?.endpoint = value
            case "rx_bytes":
                current?.rxBytes = UInt64(value) ?? 0
            case "tx_bytes":
                current?.txBytes = UInt64(value) ?? 0
            case "last_handshake_time_sec":
                handshakeSeconds = UInt64(value) ?? 0
            case "last_handshake_time_nsec":
                handshakeNanos = UInt64(value) ?? 0
            case "persistent_keepalive_interval":
                current?.persistentKeepalive = value
            default:
                break
            }
        }
        flushPeer()
        return stats
    }
}

/// Форматирование объёмов и длительностей для интерфейса.
public enum PortalFormat {

    public static func bytes(_ value: UInt64) -> String {
        let units = ["Б", "КБ", "МБ", "ГБ", "ТБ"]
        var amount = Double(value)
        var index = 0
        while amount >= 1024 && index < units.count - 1 {
            amount /= 1024
            index += 1
        }
        if index == 0 {
            return "\(Int(amount)) \(units[index])"
        }
        let formatter = NumberFormatter()
        formatter.locale = Locale(identifier: "ru_RU")
        formatter.minimumFractionDigits = amount >= 100 ? 0 : 1
        formatter.maximumFractionDigits = amount >= 100 ? 0 : 1
        let number = formatter.string(from: NSNumber(value: amount)) ?? String(format: "%.1f", amount)
        return "\(number) \(units[index])"
    }

    public static func handshakeAge(_ date: Date?, now: Date = Date()) -> String {
        guard let date = date, date.timeIntervalSince1970 > 0 else { return "—" }
        let seconds = max(0, Int(now.timeIntervalSince(date)))
        if seconds < 5 { return "только что" }
        if seconds < 60 { return "\(seconds) с назад" }
        if seconds < 3600 { return "\(seconds / 60) мин назад" }
        if seconds < 86400 { return "\(seconds / 3600) ч назад" }
        return "\(seconds / 86400) дн назад"
    }

    public static func sessionDuration(since date: Date?, now: Date = Date()) -> String {
        guard let date = date else { return "00:00" }
        let total = max(0, Int(now.timeIntervalSince(date)))
        let hours = total / 3600
        let minutes = (total % 3600) / 60
        let seconds = total % 60
        if hours > 0 {
            return String(format: "%02d:%02d:%02d", hours, minutes, seconds)
        }
        return String(format: "%02d:%02d", minutes, seconds)
    }

    public static func shortKey(_ base64Key: String) -> String {
        guard base64Key.count > 16 else { return base64Key }
        return "\(base64Key.prefix(8))…\(base64Key.suffix(6))"
    }
}
