import SwiftUI

@main
struct JarvisApp: App {
    var body: some Scene {
        WindowGroup {
            content
        }
        #if os(macOS)
        .windowStyle(.hiddenTitleBar)
        .defaultSize(width: 500, height: 820)
        #endif
    }

    @ViewBuilder
    private var content: some View {
        #if os(macOS)
        JarvisRootView().frame(minWidth: 390, minHeight: 640)
        #else
        JarvisRootView()
        #endif
    }
}
