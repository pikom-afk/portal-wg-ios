import Foundation

/// Модель секции `[Interface]` конфигурации WireGuard / AmneziaWG.
/// Необязательные поля хранятся как строки, чтобы редактор мог сохранять
/// введённые пользователем значения без потерь; проверка — в `validate()`.
public struct PortalInterfaceConfiguration: Equatable {
    public var privateKey: String = ""
    public var listenPort: String?
    public var addresses: [String] = []
    public var dns: [String] = []
    public var dnsSearch: [String] = []
    public var mtu: String?

    // AmneziaWG: Junk packets / sizes
    public var junkPacketCount: String?              // Jc
    public var junkPacketMinSize: String?            // Jmin
    public var junkPacketMaxSize: String?            // Jmax
    public var initPacketJunkSize: String?           // S1
    public var responsePacketJunkSize: String?       // S2
    public var cookieReplyPacketJunkSize: String?    // S3
    public var transportPacketJunkSize: String?      // S4

    // AmneziaWG: Magic headers
    public var initPacketMagicHeader: String?        // H1
    public var responsePacketMagicHeader: String?    // H2
    public var underloadPacketMagicHeader: String?   // H3
    public var transportPacketMagicHeader: String?   // H4

    // AmneziaWG: Special junk packets
    public var specialJunk1: String?                 // I1
    public var specialJunk2: String?                 // I2
    public var specialJunk3: String?                 // I3
    public var specialJunk4: String?                 // I4
    public var specialJunk5: String?                 // I5

    // AmneziaWG 2/3: Header protection, padding, timings, flags
    public var headerProtectionKey: String?
    public var contentPaddingAddition: String?
    public var rekeyAfterTime: String?
    public var rekeyTimeout: String?
    public var rejectAfterTime: String?
    public var keepaliveTimeout: String?
    public var maxHandshakeAttempts: String?
    public var randomTrailers: String?
    public var disableCookies: String?

    public init() {}

    /// Серверы DNS и домены поиска в порядке вывода в конфиг.
    public var combinedDNS: [String] {
        return dns + dnsSearch
    }
}

/// Модель секции `[Peer]`.
public struct PortalPeerConfiguration: Equatable {
    public var publicKey: String = ""
    public var presharedKey: String?
    public var allowedIPs: [String] = []
    public var endpoint: String?
    public var persistentKeepalive: String?

    public init() {}
}

/// Полная конфигурация туннеля со своим парсером, валидатором и сериализатором
/// в формате wg-quick / AmneziaWG (общая для приложения и расширения).
public struct PortalTunnelConfiguration: Equatable {
    public var name: String?
    public var interface: PortalInterfaceConfiguration
    public var peers: [PortalPeerConfiguration]

    public init(name: String? = nil,
                interface: PortalInterfaceConfiguration = PortalInterfaceConfiguration(),
                peers: [PortalPeerConfiguration] = []) {
        self.name = name
        self.interface = interface
        self.peers = peers
    }

    // MARK: - Допустимые ключи (синхронизировано с amneziawg-apple v3.1.6)

    private static let interfaceKeys: Set<String> = [
        "privatekey", "listenport", "address", "dns", "mtu",
        "jc", "jmin", "jmax", "s1", "s2", "s3", "s4",
        "h1", "h2", "h3", "h4", "i1", "i2", "i3", "i4", "i5",
        "headerprotectionkey", "contentpaddingaddition",
        "rekeyaftertime", "rekeytimeout", "rejectaftertime", "keepalivetimeout",
        "maxhandshakeattempts", "randomtrailers", "disablecookies"
    ]

    private static let peerKeys: Set<String> = [
        "publickey", "presharedkey", "allowedips", "endpoint", "persistentkeepalive"
    ]

    private static let multiEntryKeys: Set<String> = ["address", "dns", "allowedips"]

    // MARK: - Разбор

    private struct RawBlock {
        var values: [String: String] = [:]
        var lines: [String: Int] = [:]
    }

    private enum SectionKind {
        case none
        case interfaceSection
        case peerSection
    }

    /// Разбирает текст `.conf`, проверяет его и возвращает нормализованную конфигурацию.
    public static func parse(_ text: String, name: String? = nil) throws -> PortalTunnelConfiguration {
        let unified = text
            .replacingOccurrences(of: "\r\n", with: "\n")
            .replacingOccurrences(of: "\r", with: "\n")
        let rawLines = unified.components(separatedBy: "\n")

        var section: SectionKind = .none
        var block = RawBlock()
        var interfaceBlock: RawBlock?
        var peerBlocks: [RawBlock] = []

        func finishCurrentBlock() throws {
            switch section {
            case .interfaceSection:
                guard interfaceBlock == nil else {
                    throw PortalConfigError.structure("В конфигурации допускается только одна секция [Interface].")
                }
                interfaceBlock = block
            case .peerSection:
                peerBlocks.append(block)
            case .none:
                break
            }
            block = RawBlock()
        }

        for (index, rawLine) in rawLines.enumerated() {
            let lineNumber = index + 1
            var line = rawLine
            if let hashIndex = line.firstIndex(of: "#") {
                line = String(line[..<hashIndex])
            }
            line = line.trimmingCharacters(in: .whitespacesAndNewlines)
            if line.isEmpty { continue }

            if line.hasPrefix("[") && line.hasSuffix("]") {
                let header = line.dropFirst().dropLast()
                    .trimmingCharacters(in: .whitespacesAndNewlines)
                    .lowercased()
                try finishCurrentBlock()
                switch header {
                case "interface":
                    guard interfaceBlock == nil else {
                        throw PortalConfigError.structure("Строка \(lineNumber): секция [Interface] уже была объявлена выше.")
                    }
                    section = .interfaceSection
                case "peer":
                    section = .peerSection
                default:
                    throw PortalConfigError.structure("Строка \(lineNumber): неизвестная секция «\(line)». Поддерживаются только [Interface] и [Peer].")
                }
                continue
            }

            guard let equalsIndex = line.firstIndex(of: "=") else {
                throw PortalConfigError.structure("Строка \(lineNumber): не удалось разобрать «\(line)». Ожидается «Ключ = Значение» или заголовок секции в квадратных скобках.")
            }
            guard section != .none else {
                throw PortalConfigError.structure("Строка \(lineNumber): параметр должен находиться внутри секции [Interface] или [Peer].")
            }

            let rawKey = line[..<equalsIndex].trimmingCharacters(in: .whitespacesAndNewlines)
            let key = rawKey.lowercased()
            let value = line[line.index(after: equalsIndex)...].trimmingCharacters(in: .whitespacesAndNewlines)
            guard !key.isEmpty else {
                throw PortalConfigError.structure("Строка \(lineNumber): пустое имя параметра.")
            }

            let allowedKeys = section == .interfaceSection ? interfaceKeys : peerKeys
            guard allowedKeys.contains(key) else {
                let sectionName = section == .interfaceSection ? "[Interface]" : "[Peer]"
                throw PortalConfigError.structure("Строка \(lineNumber): неизвестный параметр «\(rawKey)» в секции \(sectionName).")
            }

            if let firstLine = block.lines[key] {
                if multiEntryKeys.contains(key) {
                    block.values[key] = (block.values[key] ?? "") + "," + value
                } else {
                    throw PortalConfigError.structure("Строка \(lineNumber): параметр «\(rawKey)» уже задан (строка \(firstLine)).")
                }
            } else {
                block.values[key] = value
                block.lines[key] = lineNumber
            }
        }
        try finishCurrentBlock()

        guard let interfaceRaw = interfaceBlock else {
            throw PortalConfigError.structure("В конфигурации отсутствует секция [Interface].")
        }

        var config = PortalTunnelConfiguration(
            name: name,
            interface: makeInterface(from: interfaceRaw.values),
            peers: peerBlocks.map { makePeer(from: $0.values) }
        )
        try config.validate()
        return config.normalized()
    }

    private static func nonEmpty(_ raw: String?) -> String? {
        return PortalValue.nonEmpty(raw)
    }

    private static func splitList(_ raw: String) -> [String] {
        return PortalValue.splitList(raw)
    }

    private static func makeInterface(from values: [String: String]) -> PortalInterfaceConfiguration {
        var interface = PortalInterfaceConfiguration()
        interface.privateKey = values["privatekey"] ?? ""
        interface.listenPort = nonEmpty(values["listenport"])
        interface.addresses = splitList(values["address"] ?? "")

        let dnsTokens = splitList(values["dns"] ?? "")
        var servers: [String] = []
        var search: [String] = []
        for token in dnsTokens {
            if PortalIP.normalizedIP(token) != nil {
                servers.append(token)
            } else {
                search.append(token)
            }
        }
        interface.dns = servers
        interface.dnsSearch = search

        interface.mtu = nonEmpty(values["mtu"])
        interface.junkPacketCount = nonEmpty(values["jc"])
        interface.junkPacketMinSize = nonEmpty(values["jmin"])
        interface.junkPacketMaxSize = nonEmpty(values["jmax"])
        interface.initPacketJunkSize = nonEmpty(values["s1"])
        interface.responsePacketJunkSize = nonEmpty(values["s2"])
        interface.cookieReplyPacketJunkSize = nonEmpty(values["s3"])
        interface.transportPacketJunkSize = nonEmpty(values["s4"])
        interface.initPacketMagicHeader = nonEmpty(values["h1"])
        interface.responsePacketMagicHeader = nonEmpty(values["h2"])
        interface.underloadPacketMagicHeader = nonEmpty(values["h3"])
        interface.transportPacketMagicHeader = nonEmpty(values["h4"])
        interface.specialJunk1 = nonEmpty(values["i1"])
        interface.specialJunk2 = nonEmpty(values["i2"])
        interface.specialJunk3 = nonEmpty(values["i3"])
        interface.specialJunk4 = nonEmpty(values["i4"])
        interface.specialJunk5 = nonEmpty(values["i5"])
        interface.headerProtectionKey = nonEmpty(values["headerprotectionkey"])
        interface.contentPaddingAddition = nonEmpty(values["contentpaddingaddition"])
        interface.rekeyAfterTime = nonEmpty(values["rekeyaftertime"])
        interface.rekeyTimeout = nonEmpty(values["rekeytimeout"])
        interface.rejectAfterTime = nonEmpty(values["rejectaftertime"])
        interface.keepaliveTimeout = nonEmpty(values["keepalivetimeout"])
        interface.maxHandshakeAttempts = nonEmpty(values["maxhandshakeattempts"])
        interface.randomTrailers = nonEmpty(values["randomtrailers"])
        interface.disableCookies = nonEmpty(values["disablecookies"])
        return interface
    }

    private static func makePeer(from values: [String: String]) -> PortalPeerConfiguration {
        var peer = PortalPeerConfiguration()
        peer.publicKey = values["publickey"] ?? ""
        peer.presharedKey = nonEmpty(values["presharedkey"])
        peer.allowedIPs = splitList(values["allowedips"] ?? "")
        peer.endpoint = nonEmpty(values["endpoint"])
        peer.persistentKeepalive = nonEmpty(values["persistentkeepalive"])
        return peer
    }

    // MARK: - Валидация

    private static func requireUInt(_ raw: String?, field: String, range: ClosedRange<UInt64>) throws -> UInt64? {
        guard let value = PortalValue.nonEmpty(raw) else { return nil }
        guard let parsed = PortalValue.uint(value, max: range.upperBound), parsed >= range.lowerBound else {
            throw PortalConfigError.field(field, "«\(value)» — ожидается целое число от \(range.lowerBound) до \(range.upperBound).")
        }
        return parsed
    }

    /// Проверяет синтаксис и диапазоны всех полей (без требования «пригодности» туннеля).
    public func validate() throws {
        let i = interface

        // PrivateKey
        let privateKeyValue = i.privateKey.trimmingCharacters(in: .whitespacesAndNewlines)
        if privateKeyValue.isEmpty {
            throw PortalConfigError.field("PrivateKey", "не задан приватный ключ интерфейса.")
        }
        guard PortalKey.canonical(privateKeyValue) != nil else {
            throw PortalConfigError.field("PrivateKey", "некорректный ключ: ожидается Base64-строка из 32 байт (44 символа).")
        }

        // ListenPort
        _ = try PortalTunnelConfiguration.requireUInt(i.listenPort, field: "ListenPort", range: 0...65535)

        // Address
        for address in i.addresses {
            guard PortalIP.normalizedCIDR(address) != nil else {
                throw PortalConfigError.field("Address", "«\(address)» не является IP-адресом или CIDR (примеры: 172.16.0.2/32, fd00::1/128).")
            }
        }

        // DNS
        for server in i.dns {
            guard PortalIP.normalizedIP(server) != nil else {
                throw PortalConfigError.field("DNS", "«\(server)» не является IP-адресом.")
            }
        }
        for domain in i.dnsSearch {
            guard PortalIP.isValidSearchDomain(domain) else {
                throw PortalConfigError.field("DNS", "«\(domain)» не является ни IP-адресом, ни корректным доменом поиска.")
            }
        }

        // MTU: 0 — авто, либо 576...65535
        if let mtuValue = PortalValue.nonEmpty(i.mtu) {
            guard let mtu = PortalValue.uint(mtuValue, max: 65535), mtu == 0 || mtu >= 576 else {
                throw PortalConfigError.field("MTU", "«\(mtuValue)» — ожидается 0 (авто) или целое число от 576 до 65535.")
            }
        }

        // AmneziaWG junk packets
        _ = try PortalTunnelConfiguration.requireUInt(i.junkPacketCount, field: "Jc", range: 0...128)
        let jmin = try PortalTunnelConfiguration.requireUInt(i.junkPacketMinSize, field: "Jmin", range: 0...1280)
        let jmax = try PortalTunnelConfiguration.requireUInt(i.junkPacketMaxSize, field: "Jmax", range: 0...1280)
        if let jmin = jmin, let jmax = jmax, jmin > jmax {
            throw PortalConfigError.field("Jmin / Jmax", "Jmin (\(jmin)) не может быть больше Jmax (\(jmax)).")
        }
        _ = try PortalTunnelConfiguration.requireUInt(i.initPacketJunkSize, field: "S1", range: 0...1280)
        _ = try PortalTunnelConfiguration.requireUInt(i.responsePacketJunkSize, field: "S2", range: 0...1280)
        _ = try PortalTunnelConfiguration.requireUInt(i.cookieReplyPacketJunkSize, field: "S3", range: 0...1280)
        _ = try PortalTunnelConfiguration.requireUInt(i.transportPacketJunkSize, field: "S4", range: 0...1280)

        // AmneziaWG magic headers: 32-битные уникальные значения
        let headerFields: [(name: String, value: String?)] = [
            ("H1", i.initPacketMagicHeader),
            ("H2", i.responsePacketMagicHeader),
            ("H3", i.underloadPacketMagicHeader),
            ("H4", i.transportPacketMagicHeader)
        ]
        var seenHeaders: [UInt64: String] = [:]
        for (name, rawValue) in headerFields {
            if let value = try PortalTunnelConfiguration.requireUInt(rawValue, field: name, range: 0...4294967295) {
                if let other = seenHeaders[value] {
                    throw PortalConfigError.field(name, "значение \(value) уже используется параметром \(other); H1–H4 должны быть уникальны.")
                }
                seenHeaders[value] = name
            }
        }

        // AmneziaWG special junk packets I1-I5
        let junkFields: [(name: String, value: String?)] = [
            ("I1", i.specialJunk1), ("I2", i.specialJunk2), ("I3", i.specialJunk3),
            ("I4", i.specialJunk4), ("I5", i.specialJunk5)
        ]
        for (name, rawValue) in junkFields {
            if let value = PortalValue.nonEmpty(rawValue) {
                if value.count > 4096 {
                    throw PortalConfigError.field(name, "слишком длинное значение: \(value.count) символов (максимум 4096).")
                }
                if value.contains(where: { $0.isNewline }) {
                    throw PortalConfigError.field(name, "значение не должно содержать переводы строк.")
                }
            }
        }

        // HeaderProtectionKey
        if let keyValue = PortalValue.nonEmpty(i.headerProtectionKey) {
            guard PortalKey.canonical(keyValue) != nil else {
                throw PortalConfigError.field("HeaderProtectionKey", "некорректный ключ: ожидается Base64-строка из 32 байт (44 символа).")
            }
        }

        // AmneziaWG 3 timings: число или диапазон «N-M»
        let timingFields: [(name: String, value: String?)] = [
            ("ContentPaddingAddition", i.contentPaddingAddition),
            ("RekeyAfterTime", i.rekeyAfterTime),
            ("RekeyTimeout", i.rekeyTimeout),
            ("RejectAfterTime", i.rejectAfterTime),
            ("KeepaliveTimeout", i.keepaliveTimeout),
            ("MaxHandshakeAttempts", i.maxHandshakeAttempts)
        ]
        for (name, rawValue) in timingFields {
            if let value = PortalValue.nonEmpty(rawValue) {
                guard PortalValue.range(value, max: 4294967295) != nil else {
                    throw PortalConfigError.field(name, "«\(value)» — ожидается число или диапазон «N-M» (0 ≤ N ≤ M ≤ 4294967295).")
                }
            }
        }

        // AmneziaWG flags
        let flagFields: [(name: String, value: String?)] = [
            ("RandomTrailers", i.randomTrailers),
            ("DisableCookies", i.disableCookies)
        ]
        for (name, rawValue) in flagFields {
            if let value = PortalValue.nonEmpty(rawValue) {
                guard PortalValue.bool(value) != nil else {
                    throw PortalConfigError.field(name, "«\(value)» — ожидается on/off (также допустимы true/false, 1/0, yes/no).")
                }
            }
        }

        // Peers
        var seenPublicKeys: [String: Int] = [:]
        for (index, peer) in peers.enumerated() {
            let number = index + 1

            let publicKeyRaw = peer.publicKey.trimmingCharacters(in: .whitespacesAndNewlines)
            if publicKeyRaw.isEmpty {
                throw PortalConfigError.field("PublicKey (пир \(number))", "не задан публичный ключ пира.")
            }
            guard let publicKey = PortalKey.canonical(publicKeyRaw) else {
                throw PortalConfigError.field("PublicKey (пир \(number))", "некорректный ключ: ожидается Base64-строка из 32 байт (44 символа).")
            }
            if let existingNumber = seenPublicKeys[publicKey] {
                throw PortalConfigError.field("PublicKey (пир \(number))", "такой же ключ уже используется пиром \(existingNumber).")
            }
            seenPublicKeys[publicKey] = number

            if let pskValue = PortalValue.nonEmpty(peer.presharedKey), PortalKey.canonical(pskValue) == nil {
                throw PortalConfigError.field("PresharedKey (пир \(number))", "некорректный ключ: ожидается Base64-строка из 32 байт (44 символа).")
            }

            for allowed in peer.allowedIPs {
                guard PortalIP.normalizedCIDR(allowed) != nil else {
                    throw PortalConfigError.field("AllowedIPs (пир \(number))", "«\(allowed)» не является IP-адресом или CIDR (примеры: 0.0.0.0/0, ::/0).")
                }
            }

            if let endpointValue = PortalValue.nonEmpty(peer.endpoint), PortalEndpoint.canonical(endpointValue) == nil {
                throw PortalConfigError.field("Endpoint (пир \(number))", "«\(endpointValue)» — ожидается host:port, например 162.159.192.1:2408 или [2606:4700::1]:2408.")
            }

            if let keepaliveValue = PortalValue.nonEmpty(peer.persistentKeepalive), PortalValue.range(keepaliveValue, max: 65535) == nil {
                throw PortalConfigError.field("PersistentKeepalive (пир \(number))", "«\(keepaliveValue)» — ожидается число или диапазон «N-M» от 0 до 65535 (например, 25).")
            }
        }
    }

    /// Дополнительно к `validate()` требует, чтобы конфигурацию можно было реально использовать для подключения.
    public func validateForUse() throws {
        try validate()
        if interface.addresses.isEmpty {
            throw PortalConfigError.field("Address", "укажите хотя бы один IP-адрес интерфейса (например, 172.16.0.2/32).")
        }
        if peers.isEmpty {
            throw PortalConfigError.field("Peer", "добавьте хотя бы одну секцию [Peer] с сервером.")
        }
        for (index, peer) in peers.enumerated() {
            let number = index + 1
            if peer.allowedIPs.isEmpty {
                throw PortalConfigError.field("AllowedIPs (пир \(number))", "укажите хотя бы одну подсеть, например 0.0.0.0/0 и ::/0.")
            }
            if PortalValue.nonEmpty(peer.endpoint) == nil {
                throw PortalConfigError.field("Endpoint (пир \(number))", "укажите адрес и порт сервера, например 162.159.192.1:2408.")
            }
        }
    }

    // MARK: - Нормализация

    /// Каноническая форма: ключи в стандартном Base64, адреса/маски/endpoint/числа приведены к единому виду.
    public func normalized() -> PortalTunnelConfiguration {
        var copy = self
        copy.name = PortalValue.nonEmpty(name)

        var c = copy.interface
        c.privateKey = PortalKey.canonical(c.privateKey) ?? c.privateKey.trimmingCharacters(in: .whitespacesAndNewlines)
        c.listenPort = PortalValue.canonicalUInt(c.listenPort ?? "", max: 65535) ?? PortalValue.nonEmpty(c.listenPort)
        c.addresses = c.addresses.compactMap { PortalValue.nonEmpty($0) }.map { PortalIP.normalizedCIDR($0) ?? $0 }

        var dnsServers: [String] = []
        var searchDomains: [String] = []
        for item in c.dns + c.dnsSearch {
            guard let token = PortalValue.nonEmpty(item) else { continue }
            if let ip = PortalIP.normalizedIP(token) {
                if !dnsServers.contains(ip) { dnsServers.append(ip) }
            } else if !searchDomains.contains(token) {
                searchDomains.append(token)
            }
        }
        c.dns = dnsServers
        c.dnsSearch = searchDomains

        c.mtu = PortalValue.canonicalUInt(c.mtu ?? "", max: 65535) ?? PortalValue.nonEmpty(c.mtu)
        c.junkPacketCount = PortalValue.canonicalUInt(c.junkPacketCount ?? "", max: 128) ?? PortalValue.nonEmpty(c.junkPacketCount)
        c.junkPacketMinSize = PortalValue.canonicalUInt(c.junkPacketMinSize ?? "", max: 1280) ?? PortalValue.nonEmpty(c.junkPacketMinSize)
        c.junkPacketMaxSize = PortalValue.canonicalUInt(c.junkPacketMaxSize ?? "", max: 1280) ?? PortalValue.nonEmpty(c.junkPacketMaxSize)
        c.initPacketJunkSize = PortalValue.canonicalUInt(c.initPacketJunkSize ?? "", max: 1280) ?? PortalValue.nonEmpty(c.initPacketJunkSize)
        c.responsePacketJunkSize = PortalValue.canonicalUInt(c.responsePacketJunkSize ?? "", max: 1280) ?? PortalValue.nonEmpty(c.responsePacketJunkSize)
        c.cookieReplyPacketJunkSize = PortalValue.canonicalUInt(c.cookieReplyPacketJunkSize ?? "", max: 1280) ?? PortalValue.nonEmpty(c.cookieReplyPacketJunkSize)
        c.transportPacketJunkSize = PortalValue.canonicalUInt(c.transportPacketJunkSize ?? "", max: 1280) ?? PortalValue.nonEmpty(c.transportPacketJunkSize)
        c.initPacketMagicHeader = PortalValue.canonicalUInt(c.initPacketMagicHeader ?? "", max: 4294967295) ?? PortalValue.nonEmpty(c.initPacketMagicHeader)
        c.responsePacketMagicHeader = PortalValue.canonicalUInt(c.responsePacketMagicHeader ?? "", max: 4294967295) ?? PortalValue.nonEmpty(c.responsePacketMagicHeader)
        c.underloadPacketMagicHeader = PortalValue.canonicalUInt(c.underloadPacketMagicHeader ?? "", max: 4294967295) ?? PortalValue.nonEmpty(c.underloadPacketMagicHeader)
        c.transportPacketMagicHeader = PortalValue.canonicalUInt(c.transportPacketMagicHeader ?? "", max: 4294967295) ?? PortalValue.nonEmpty(c.transportPacketMagicHeader)
        c.specialJunk1 = PortalValue.nonEmpty(c.specialJunk1)
        c.specialJunk2 = PortalValue.nonEmpty(c.specialJunk2)
        c.specialJunk3 = PortalValue.nonEmpty(c.specialJunk3)
        c.specialJunk4 = PortalValue.nonEmpty(c.specialJunk4)
        c.specialJunk5 = PortalValue.nonEmpty(c.specialJunk5)
        c.headerProtectionKey = PortalKey.canonical(c.headerProtectionKey ?? "") ?? PortalValue.nonEmpty(c.headerProtectionKey)
        c.contentPaddingAddition = PortalValue.canonicalRange(c.contentPaddingAddition ?? "", max: 4294967295) ?? PortalValue.nonEmpty(c.contentPaddingAddition)
        c.rekeyAfterTime = PortalValue.canonicalRange(c.rekeyAfterTime ?? "", max: 4294967295) ?? PortalValue.nonEmpty(c.rekeyAfterTime)
        c.rekeyTimeout = PortalValue.canonicalRange(c.rekeyTimeout ?? "", max: 4294967295) ?? PortalValue.nonEmpty(c.rekeyTimeout)
        c.rejectAfterTime = PortalValue.canonicalRange(c.rejectAfterTime ?? "", max: 4294967295) ?? PortalValue.nonEmpty(c.rejectAfterTime)
        c.keepaliveTimeout = PortalValue.canonicalRange(c.keepaliveTimeout ?? "", max: 4294967295) ?? PortalValue.nonEmpty(c.keepaliveTimeout)
        c.maxHandshakeAttempts = PortalValue.canonicalRange(c.maxHandshakeAttempts ?? "", max: 4294967295) ?? PortalValue.nonEmpty(c.maxHandshakeAttempts)
        c.randomTrailers = PortalValue.canonicalBool(c.randomTrailers ?? "") ?? PortalValue.nonEmpty(c.randomTrailers)
        c.disableCookies = PortalValue.canonicalBool(c.disableCookies ?? "") ?? PortalValue.nonEmpty(c.disableCookies)
        copy.interface = c

        copy.peers = peers.map { peer in
            var p = peer
            p.publicKey = PortalKey.canonical(p.publicKey) ?? p.publicKey.trimmingCharacters(in: .whitespacesAndNewlines)
            p.presharedKey = PortalKey.canonical(p.presharedKey ?? "") ?? PortalValue.nonEmpty(p.presharedKey)
            p.allowedIPs = p.allowedIPs.compactMap { PortalValue.nonEmpty($0) }.map { PortalIP.normalizedCIDR($0) ?? $0 }
            p.endpoint = PortalEndpoint.canonical(p.endpoint ?? "") ?? PortalValue.nonEmpty(p.endpoint)
            p.persistentKeepalive = PortalValue.canonicalRange(p.persistentKeepalive ?? "", max: 65535) ?? PortalValue.nonEmpty(p.persistentKeepalive)
            return p
        }
        return copy
    }

    // MARK: - Сериализация

    /// Текст `.conf` в формате wg-quick / AmneziaWG. Пустые поля опускаются.
    public func serialized() -> String {
        var output: [String] = ["[Interface]"]
        let i = interface

        func add(_ key: String, _ value: String?) {
            guard let value = PortalValue.nonEmpty(value) else { return }
            output.append("\(key) = \(value)")
        }

        add("PrivateKey", i.privateKey)
        add("ListenPort", i.listenPort)
        add("Jc", i.junkPacketCount)
        add("Jmin", i.junkPacketMinSize)
        add("Jmax", i.junkPacketMaxSize)
        add("S1", i.initPacketJunkSize)
        add("S2", i.responsePacketJunkSize)
        add("S3", i.cookieReplyPacketJunkSize)
        add("S4", i.transportPacketJunkSize)
        add("H1", i.initPacketMagicHeader)
        add("H2", i.responsePacketMagicHeader)
        add("H3", i.underloadPacketMagicHeader)
        add("H4", i.transportPacketMagicHeader)
        add("I1", i.specialJunk1)
        add("I2", i.specialJunk2)
        add("I3", i.specialJunk3)
        add("I4", i.specialJunk4)
        add("I5", i.specialJunk5)
        add("HeaderProtectionKey", i.headerProtectionKey)
        add("ContentPaddingAddition", i.contentPaddingAddition)
        add("RekeyAfterTime", i.rekeyAfterTime)
        add("RekeyTimeout", i.rekeyTimeout)
        add("RejectAfterTime", i.rejectAfterTime)
        add("KeepaliveTimeout", i.keepaliveTimeout)
        add("MaxHandshakeAttempts", i.maxHandshakeAttempts)
        add("RandomTrailers", i.randomTrailers)
        add("DisableCookies", i.disableCookies)

        let addressValue = i.addresses
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
            .filter { !$0.isEmpty }
            .joined(separator: ", ")
        add("Address", addressValue)

        let dnsValue = (i.dns + i.dnsSearch)
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
            .filter { !$0.isEmpty }
            .joined(separator: ", ")
        add("DNS", dnsValue)
        add("MTU", i.mtu)

        for peer in peers {
            output.append("")
            output.append("[Peer]")
            add("PublicKey", peer.publicKey)
            add("PresharedKey", peer.presharedKey)
            let allowedValue = peer.allowedIPs
                .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
                .filter { !$0.isEmpty }
                .joined(separator: ", ")
            add("AllowedIPs", allowedValue)
            add("Endpoint", peer.endpoint)
            add("PersistentKeepalive", peer.persistentKeepalive)
        }
        return output.joined(separator: "\n") + "\n"
    }

    // MARK: - Производные свойства

    /// Первый заданный endpoint (в каноническом виде, если корректен).
    public var primaryEndpoint: String? {
        for peer in peers {
            if let raw = PortalValue.nonEmpty(peer.endpoint) {
                return PortalEndpoint.canonical(raw) ?? raw
            }
        }
        return nil
    }

    /// Есть ли признаки обфускации AmneziaWG (ключи Jc/Jmin/Jmax/S*/H*/I*).
    public var usesAmneziaObfuscation: Bool {
        let i = interface
        let fields: [String?] = [
            i.junkPacketCount, i.junkPacketMinSize, i.junkPacketMaxSize,
            i.initPacketJunkSize, i.responsePacketJunkSize, i.cookieReplyPacketJunkSize, i.transportPacketJunkSize,
            i.initPacketMagicHeader, i.responsePacketMagicHeader, i.underloadPacketMagicHeader, i.transportPacketMagicHeader,
            i.specialJunk1, i.specialJunk2, i.specialJunk3, i.specialJunk4, i.specialJunk5,
            i.headerProtectionKey
        ]
        return fields.contains { PortalValue.nonEmpty($0) != nil }
    }
}
