import Foundation

/// Источник появления профиля.
public enum PortalProfileSource: String, Codable {
    case warp
    case imported
    case manual
    case qr
}

public enum PortalProfileStoreError: Error, LocalizedError {
    case notFound

    public var errorDescription: String? {
        switch self {
        case .notFound:
            return "Профиль не найден."
        }
    }
}

/// Сохранённый профиль: имя, канонический текст `.conf` и вычисленная сводка для списка.
public struct PortalProfile: Codable, Equatable, Identifiable {
    public var id: UUID
    public var name: String
    public var configText: String
    public var source: PortalProfileSource
    public var createdAt: Date
    public var updatedAt: Date
    public var endpointSummary: String
    public var isAmnezia: Bool
    public var peerCount: Int

    public init(id: UUID = UUID(),
                name: String,
                configText: String,
                source: PortalProfileSource = .manual,
                createdAt: Date = Date(),
                updatedAt: Date = Date()) {
        self.id = id
        self.name = name
        self.configText = configText
        self.source = source
        self.createdAt = createdAt
        self.updatedAt = updatedAt
        let parsed = try? PortalTunnelConfiguration.parse(configText)
        self.endpointSummary = parsed?.primaryEndpoint ?? "—"
        self.isAmnezia = parsed?.usesAmneziaObfuscation ?? false
        self.peerCount = parsed?.peers.count ?? 0
    }

    private enum CodingKeys: String, CodingKey {
        case id, name, configText, source, createdAt, updatedAt
        case endpointSummary, isAmnezia, peerCount
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        id = try container.decode(UUID.self, forKey: .id)
        name = try container.decode(String.self, forKey: .name)
        configText = try container.decode(String.self, forKey: .configText)
        source = try container.decodeIfPresent(PortalProfileSource.self, forKey: .source) ?? .manual
        createdAt = try container.decodeIfPresent(Date.self, forKey: .createdAt) ?? Date()
        updatedAt = try container.decodeIfPresent(Date.self, forKey: .updatedAt) ?? createdAt
        let parsed = try? PortalTunnelConfiguration.parse(configText)
        endpointSummary = try container.decodeIfPresent(String.self, forKey: .endpointSummary) ?? parsed?.primaryEndpoint ?? "—"
        isAmnezia = try container.decodeIfPresent(Bool.self, forKey: .isAmnezia) ?? parsed?.usesAmneziaObfuscation ?? false
        peerCount = try container.decodeIfPresent(Int.self, forKey: .peerCount) ?? parsed?.peers.count ?? 0
    }

    /// Разобранная конфигурация профиля (nil, если текст повреждён).
    public var configuration: PortalTunnelConfiguration? {
        return try? PortalTunnelConfiguration.parse(configText)
    }
}

/// Хранилище профилей в `profiles.json` (App Group, либо локальный Application Support).
public final class PortalProfileStore {

    public static let didChangeNotification = Notification.Name("PortalWG.profilesDidChange")

    private struct StoreFile: Codable {
        var profiles: [PortalProfile]
        var selectedProfileID: UUID?
    }

    private let fileURL: URL

    public private(set) var profiles: [PortalProfile] = []
    public private(set) var selectedProfileID: UUID?

    public init(fileURL: URL = PortalPaths.profilesURL) {
        self.fileURL = fileURL
        load()
    }

    // MARK: Чтение

    public var selectedProfile: PortalProfile? {
        guard let selectedProfileID = selectedProfileID else { return nil }
        return profiles.first { $0.id == selectedProfileID }
    }

    public func profile(withID id: UUID) -> PortalProfile? {
        return profiles.first { $0.id == id }
    }

    public func uniqueName(basedOn base: String) -> String {
        let trimmed = base.trimmingCharacters(in: .whitespacesAndNewlines)
        let root = trimmed.isEmpty ? "Профиль" : trimmed
        let existing = Set(profiles.map { $0.name.lowercased() })
        if !existing.contains(root.lowercased()) { return root }
        var index = 2
        while existing.contains("\(root) (\(index))".lowercased()) {
            index += 1
        }
        return "\(root) (\(index))"
    }

    // MARK: Изменение

    /// Добавляет профиль (текст проверяется и приводится к каноническому виду) и делает его выбранным.
    @discardableResult
    public func addProfile(name: String, configText: String, source: PortalProfileSource = .manual) throws -> PortalProfile {
        let canonical = try PortalProfileStore.canonicalConfigText(configText)
        let cleanName = name.trimmingCharacters(in: .whitespacesAndNewlines)
        let profile = PortalProfile(name: cleanName.isEmpty ? "Профиль" : cleanName, configText: canonical, source: source)
        profiles.append(profile)
        selectedProfileID = profile.id
        persist()
        return profile
    }

    @discardableResult
    public func updateProfile(id: UUID, name: String, configText: String) throws -> PortalProfile {
        guard let index = profiles.firstIndex(where: { $0.id == id }) else {
            throw PortalProfileStoreError.notFound
        }
        let canonical = try PortalProfileStore.canonicalConfigText(configText)
        let old = profiles[index]
        let cleanName = name.trimmingCharacters(in: .whitespacesAndNewlines)
        let updated = PortalProfile(id: old.id,
                                    name: cleanName.isEmpty ? old.name : cleanName,
                                    configText: canonical,
                                    source: old.source,
                                    createdAt: old.createdAt,
                                    updatedAt: Date())
        profiles[index] = updated
        persist()
        return updated
    }

    public func deleteProfile(id: UUID) {
        guard let index = profiles.firstIndex(where: { $0.id == id }) else { return }
        profiles.remove(at: index)
        if selectedProfileID == id {
            if index < profiles.count {
                selectedProfileID = profiles[index].id
            } else {
                selectedProfileID = profiles.last?.id
            }
        }
        persist()
    }

    public func selectProfile(id: UUID) {
        guard selectedProfileID != id, profiles.contains(where: { $0.id == id }) else { return }
        selectedProfileID = id
        persist()
    }

    // MARK: Персистентность

    private func load() {
        guard FileManager.default.fileExists(atPath: fileURL.path) else {
            profiles = []
            selectedProfileID = nil
            return
        }
        do {
            let data = try Data(contentsOf: fileURL)
            let decoder = JSONDecoder()
            decoder.dateDecodingStrategy = .iso8601
            let file = try decoder.decode(StoreFile.self, from: data)
            profiles = file.profiles
            if let selected = file.selectedProfileID, profiles.contains(where: { $0.id == selected }) {
                selectedProfileID = selected
            } else {
                selectedProfileID = profiles.first?.id
            }
        } catch {
            PortalLog.error("Profiles", "Не удалось прочитать profiles.json: \(error.localizedDescription)")
            let backup = fileURL.deletingLastPathComponent()
                .appendingPathComponent("profiles.corrupt-\(Int(Date().timeIntervalSince1970)).json")
            try? FileManager.default.moveItem(at: fileURL, to: backup)
            profiles = []
            selectedProfileID = nil
        }
    }

    private func persist() {
        let file = StoreFile(profiles: profiles, selectedProfileID: selectedProfileID)
        do {
            let encoder = JSONEncoder()
            encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
            encoder.dateEncodingStrategy = .iso8601
            let data = try encoder.encode(file)
            try FileManager.default.createDirectory(at: fileURL.deletingLastPathComponent(), withIntermediateDirectories: true, attributes: nil)
            try data.write(to: fileURL, options: .atomic)
        } catch {
            PortalLog.error("Profiles", "Не удалось сохранить profiles.json: \(error.localizedDescription)")
        }
        NotificationCenter.default.post(name: PortalProfileStore.didChangeNotification, object: nil)
    }

    // MARK: Проверка текста

    /// Проверяет конфигурацию (пригодность для подключения) и возвращает канонический текст `.conf`.
    public static func canonicalConfigText(_ text: String) throws -> String {
        let parsed = try PortalTunnelConfiguration.parse(text)
        try parsed.validateForUse()
        return parsed.normalized().serialized()
    }
}

/// Чтение и запись активного конфига, который расширение забирает при старте туннеля.
public enum PortalActiveConfig {

    @discardableResult
    public static func write(_ text: String) -> Bool {
        do {
            let url = PortalPaths.activeConfigURL
            try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true, attributes: nil)
            try text.write(to: url, atomically: true, encoding: .utf8)
            return true
        } catch {
            PortalLog.error("ActiveConfig", "Не удалось записать active.conf: \(error.localizedDescription)")
            return false
        }
    }

    public static func read() -> String? {
        guard let text = try? String(contentsOf: PortalPaths.activeConfigURL, encoding: .utf8) else { return nil }
        return text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? nil : text
    }

    public static func remove() {
        try? FileManager.default.removeItem(at: PortalPaths.activeConfigURL)
    }
}
