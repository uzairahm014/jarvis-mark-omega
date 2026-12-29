import SwiftUI
import WebKit

/// The whole interface is the bundled local page: loading screen, hologram, voice and gestures.
/// The web view is only a surface; every capability comes from the native bridge.
struct JarvisRootView: View {
    var body: some View {
        #if os(iOS)
        if #available(iOS 16.0, *) {
            base.statusBarHidden(true).persistentSystemOverlays(.hidden)
        } else {
            base.statusBarHidden(true)
        }
        #else
        base
        #endif
    }

    private var base: some View {
        JarvisWebView()
            .ignoresSafeArea()
            .background(Color(red: 0.008, green: 0.039, blue: 0.102))
            .preferredColorScheme(.dark)
    }
}

#if os(iOS)
struct JarvisWebView: UIViewRepresentable {
    func makeUIView(context: Context) -> WKWebView { WebEngine.shared.makeWebView() }
    func updateUIView(_ uiView: WKWebView, context: Context) {}
}
#else
struct JarvisWebView: NSViewRepresentable {
    func makeNSView(context: Context) -> WKWebView { WebEngine.shared.makeWebView() }
    func updateNSView(_ nsView: WKWebView, context: Context) {}
}
#endif

final class WebEngine: NSObject, WKScriptMessageHandler {
    static let shared = WebEngine()
    private var web: WKWebView?
    private var bridge: JarvisBridge?

    func makeWebView() -> WKWebView {
        if let existing = web { return existing }
        let config = WKWebViewConfiguration()
        #if os(iOS)
        config.allowsInlineMediaPlayback = true
        config.mediaTypesRequiringUserActionForPlayback = []
        #endif
        let controller = WKUserContentController()
        controller.add(self, name: "jarvis")
        config.userContentController = controller
        let view = WKWebView(frame: .zero, configuration: config)
        #if os(iOS)
        view.backgroundColor = UIColor(red: 0.008, green: 0.039, blue: 0.102, alpha: 1)
        view.isOpaque = true
        view.scrollView.isScrollEnabled = false
        view.scrollView.contentInsetAdjustmentBehavior = .never
        view.scrollView.bounces = false
        #else
        view.underPageBackgroundColor = NSColor(red: 0.008, green: 0.039, blue: 0.102, alpha: 1)
        #endif
        bridge = JarvisBridge(web: view)
        web = view
        if let url = Bundle.main.url(forResource: "index", withExtension: "html", subdirectory: "web") {
            view.loadFileURL(url, allowingReadAccessTo: url.deletingLastPathComponent())
        } else if let url = Bundle.main.url(forResource: "index", withExtension: "html") {
            view.loadFileURL(url, allowingReadAccessTo: url.deletingLastPathComponent())
        } else {
            view.loadHTMLString("<html><body style=\"background:#020a1a;color:#8fe9ff;font-family:-apple-system;text-align:center;padding-top:40vh\">JARVIS could not load its interface.</body></html>", baseURL: nil)
        }
        return view
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        bridge?.handle(message.body)
    }
}
