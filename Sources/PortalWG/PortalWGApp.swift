import SwiftUI
import UIKit

@main
struct PortalWGApp: App {

    @StateObject private var model = AppViewModel()

    init() {
        // Прозрачный фон для многострочных редакторов (TextEditor на iOS 15 не имеет своего модификатора).
        UITextView.appearance().backgroundColor = .clear
    }

    var body: some Scene {
        WindowGroup {
            ContentView()
                .environmentObject(model)
                .onOpenURL { url in
                    model.handleIncomingURL(url)
                }
        }
    }
}
