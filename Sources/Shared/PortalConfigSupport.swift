import Foundation
import Darwin

/// Ошибки разбора и валидации конфигурации.
public enum PortalConfigError: Error, LocalizedError, Equatable {
    /// Структурная ошибка (неизвестный ключ, дубликат, нет секции [Interface] и т.п.).
    case structure(String)
    /// Ошибка значения поля: (имя поля, описание).
    case field(String, String)

    public var errorDescription: String? {
        switch self {
        case .structure(let message):
            return message
        case .field(let field, let message):
            return "\(field): \(message)"
        }
    }
}

/// Работа с ключами WireGuard/AmneziaWG (Base64, 32 байта).
public enum PortalKey {

    /// Каноническая форма ключа (стандартный Base64 с паддингом) или nil, если ключ некорректен.
    public static func canonical(_ raw: String) -> String? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        var candidate = trimmed
        if candidate.count == 43 {
            candidate += "="
        }
        guard candidate.count == 44,
              let data = Data(base64Encoded: candidate),
              data.count == 32 else {
            return nil
        }
        return data.base64EncodedString()
    }

    public static func isValid(_ raw: String) -> Bool {
        return canonical(raw) != nil
    }
}

/// Проверка и нормализация IP-адресов, CIDR и доменных имён.
public enum PortalIP {

    public static func normalizedIPv4(_ raw: String) -> String? {
        let value = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !value.isEmpty else { return nil }
        var address = in_addr()
        guard inet_pton(AF_INET, value, &address) == 1 else { return nil }
        var buffer = [CChar](repeating: 0, count: Int(INET_ADDRSTRLEN))
        guard inet_ntop(AF_INET, &address, &buffer, socklen_t(buffer.count)) != nil else { return nil }
        return String(cString: buffer)
    }

    public static func normalizedIPv6(_ raw: String) -> String? {
        let value = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !value.isEmpty else { return nil }
        var address = in6_addr()
        guard inet_pton(AF_INET6, value, &address) == 1 else { return nil }
        var buffer = [CChar](repeating: 0, count: Int(INET6_ADDRSTRLEN))
        guard inet_ntop(AF_INET6, &address, &buffer, socklen_t(buffer.count)) != nil else { return nil }
        return String(cString: buffer)
    }

    public static func normalizedIP(_ raw: String) -> String? {
        if let v4 = normalizedIPv4(raw) { return v4 }
        if let v6 = normalizedIPv6(raw) { return v6 }
        return nil
    }

    public static func isIPv4(_ raw: String) -> Bool {
        return normalizedIPv4(raw) != nil
    }

    public static func isIPv6(_ raw: String) -> Bool {
        return normalizedIPv6(raw) != nil
    }

    /// Нормализует адрес или CIDR: "10.0.0.1" -> "10.0.0.1/32", "fd00::1/64" -> "fd00::1/64".
    public static func normalizedCIDR(_ raw: String) -> String? {
        let value = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !value.isEmpty else { return nil }
        let parts = value.components(separatedBy: "/")
        switch parts.count {
        case 1:
            if let v4 = normalizedIPv4(parts[0]) { return "\(v4)/32" }
            if let v6 = normalizedIPv6(parts[0]) { return "\(v6)/128" }
            return nil
        case 2:
            let host = parts[0].trimmingCharacters(in: .whitespaces)
            let prefixText = parts[1].trimmingCharacters(in: .whitespaces)
            guard PortalValue.isASCIIDigits(prefixText), let prefix = UInt8(prefixText) else { return nil }
            if let v4 = normalizedIPv4(host) {
                guard prefix <= 32 else { return nil }
                return "\(v4)/\(prefix)"
            }
            if let v6 = normalizedIPv6(host) {
                guard prefix <= 128 else { return nil }
                return "\(v6)/\(prefix)"
            }
            return nil
        default:
            return nil
        }
    }

    /// Допустимое доменное имя для dnsSearch (не IP).
    public static func isValidSearchDomain(_ raw: String) -> Bool {
        let value = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !value.isEmpty, value.count <= 253 else { return false }
        guard !value.hasPrefix("."), !value.hasSuffix("."), !value.contains("..") else { return false }
        let allowed = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.")
        guard value.unicodeScalars.allSatisfy({ allowed.contains($0) }) else { return false }
        for label in value.components(separatedBy: ".") {
            if label.isEmpty || label.count > 63 { return false }
        }
        return true
    }
}

/// Проверка и канонизация `Endpoint` (host:port, [ipv6]:port).
public enum PortalEndpoint {

    public static func canonical(_ raw: String) -> String? {
        let value = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !value.isEmpty, !value.contains(where: { $0.isWhitespace }) else { return nil }

        if value.hasPrefix("[") {
            guard let closeIndex = value.firstIndex(of: "]") else { return nil }
            let host = String(value[value.index(after: value.startIndex)..<closeIndex])
            let rest = value[value.index(after: closeIndex)...]
            guard rest.hasPrefix(":") else { return nil }
            let portText = String(rest.dropFirst())
            guard let v6 = PortalIP.normalizedIPv6(host), let port = parsePort(portText) else { return nil }
            return "[\(v6)]:\(port)"
        }

        guard let colonIndex = value.lastIndex(of: ":") else { return nil }
        let host = String(value[..<colonIndex])
        let portText = String(value[value.index(after: colonIndex)...])
        guard !host.contains(":") else { return nil }
        guard let port = parsePort(portText) else { return nil }

        if let v4 = PortalIP.normalizedIPv4(host) {
            return "\(v4):\(port)"
        }
        let lowercased = host.lowercased()
        guard isValidHostname(lowercased) else { return nil }
        return "\(lowercased):\(port)"
    }

    private static func parsePort(_ raw: String) -> UInt16? {
        let value = raw.trimmingCharacters(in: .whitespaces)
        guard PortalValue.isASCIIDigits(value), let port = UInt16(value), port > 0 else { return nil }
        return port
    }

    private static func isValidHostname(_ host: String) -> Bool {
        guard !host.isEmpty, host.count <= 253 else { return false }
        guard !host.hasPrefix("."), !host.hasSuffix("."), !host.contains("..") else { return false }
        let allowed = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyz0123456789-_.")
        guard host.unicodeScalars.allSatisfy({ allowed.contains($0) }) else { return false }
        for label in host.components(separatedBy: ".") {
            if label.isEmpty || label.count > 63 { return false }
            if label.hasPrefix("-") || label.hasSuffix("-") { return false }
        }
        return true
    }

    /// Хост из endpoint (без порта) — используется как `serverAddress` у VPN-менеджера.
    public static func host(from raw: String?) -> String? {
        guard let raw = raw, let canonical = canonical(raw) else { return nil }
        if canonical.hasPrefix("[") {
            guard let closeIndex = canonical.firstIndex(of: "]") else { return nil }
            return String(canonical[canonical.index(after: canonical.startIndex)..<closeIndex])
        }
        guard let colonIndex = canonical.lastIndex(of: ":") else { return nil }
        return String(canonical[..<colonIndex])
    }
}

/// Вспомогательные функции для значений конфигурации.
public enum PortalValue {

    public static func isASCIIDigits(_ value: String) -> Bool {
        guard !value.isEmpty else { return false }
        return value.unicodeScalars.allSatisfy { $0.value >= 48 && $0.value <= 57 }
    }

    public static func nonEmpty(_ raw: String?) -> String? {
        guard let raw = raw else { return nil }
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        return trimmed.isEmpty ? nil : trimmed
    }

    /// Разбивает значение по запятым, обрезает пробелы и выбрасывает пустые элементы.
    public static func splitList(_ raw: String) -> [String] {
        return raw.components(separatedBy: ",")
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
            .filter { !$0.isEmpty }
    }

    /// Десятичное целое без знака в диапазоне 0...max.
    public static func uint(_ raw: String, max: UInt64) -> UInt64? {
        let value = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard isASCIIDigits(value), let parsed = UInt64(value), parsed <= max else { return nil }
        return parsed
    }

    public static func canonicalUInt(_ raw: String, max: UInt64) -> String? {
        guard let value = uint(raw, max: max) else { return nil }
        return String(value)
    }

    /// Число или диапазон "a" / "a-b" (a <= b), каждое значение 0...max.
    public static func range(_ raw: String, max: UInt64) -> (low: UInt64, high: UInt64)? {
        let value = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        let parts = value.components(separatedBy: "-")
        guard parts.count == 1 || parts.count == 2 else { return nil }
        guard let low = uint(parts[0], max: max) else { return nil }
        if parts.count == 1 {
            return (low, low)
        }
        guard let high = uint(parts[1], max: max), low <= high else { return nil }
        return (low, high)
    }

    public static func canonicalRange(_ raw: String, max: UInt64) -> String? {
        guard let parsed = range(raw, max: max) else { return nil }
        if parsed.low == parsed.high { return String(parsed.low) }
        return "\(parsed.low)-\(parsed.high)"
    }

    /// Логическое слово AmneziaWG: on/1/true/t/yes/y и off/0/false/f/no/n.
    public static func bool(_ raw: String) -> Bool? {
        switch raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() {
        case "on", "1", "true", "t", "yes", "y":
            return true
        case "off", "0", "false", "f", "no", "n":
            return false
        default:
            return nil
        }
    }

    public static func canonicalBool(_ raw: String) -> String? {
        guard let value = bool(raw) else { return nil }
        return value ? "on" : "off"
    }
}
