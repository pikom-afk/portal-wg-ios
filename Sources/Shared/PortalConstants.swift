import Foundation

/// Общие константы приложения и сетевого расширения.
public enum PortalConstants {

    // MARK: Идентификаторы

    public static let appGroupID = "group.com.custom.portalwg"
    public static let tunnelBundleIdentifier = "com.custom.portalwg.network-extension"
    public static let tunnelDisplayName = "Portal WG"
    public static let managerLocalizedDescription = "Portal WG"

    // MARK: Файлы

    public static let activeConfigFileName = "active.conf"
    public static let profilesFileName = "profiles.json"
    public static let logFileName = "portalwg.log"
    public static let providerConfigKey = "WgQuickConfig"
    public static let providerProfileNameKey = "profileName"

    // MARK: URL-схема

    public static let urlScheme = "portalwg"
    public static let exportedConfigUTI = "com.custom.portalwg.conf"
}

/// Пути к общим данным. Если App Group недоступна (например, при сборке без
/// entitlements), приложение использует собственный каталог Application Support,
/// а расширение получает конфигурацию через `providerConfiguration`.
public enum PortalPaths {

    /// Каталог App Group, если он доступен в текущем процессе.
    public static var appGroupContainerURL: URL? {
        FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: PortalConstants.appGroupID)
    }

    public static var isAppGroupAvailable: Bool {
        appGroupContainerURL != nil
    }

    /// Собственный каталог процесса (Application Support/PortalWG).
    public static var localSupportDirectoryURL: URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
            ?? URL(fileURLWithPath: NSTemporaryDirectory(), isDirectory: true)
        let directory = base.appendingPathComponent("PortalWG", isDirectory: true)
        try? FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true, attributes: nil)
        return directory
    }

    /// Рабочий каталог: App Group (если есть), иначе локальный Application Support.
    public static var dataDirectoryURL: URL {
        appGroupContainerURL ?? localSupportDirectoryURL
    }

    public static var activeConfigURL: URL {
        dataDirectoryURL.appendingPathComponent(PortalConstants.activeConfigFileName)
    }

    public static var profilesURL: URL {
        dataDirectoryURL.appendingPathComponent(PortalConstants.profilesFileName)
    }

    public static var logFileURL: URL {
        dataDirectoryURL.appendingPathComponent(PortalConstants.logFileName)
    }

    /// Активный конфиг именно в App Group (используется расширением как приоритетный источник).
    public static var appGroupActiveConfigURL: URL? {
        appGroupContainerURL?.appendingPathComponent(PortalConstants.activeConfigFileName)
    }
}
