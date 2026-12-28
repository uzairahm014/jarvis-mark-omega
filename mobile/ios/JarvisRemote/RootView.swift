import SwiftUI
import UIKit
import WebKit

/// JARVIS Remote for iPhone and iPad: a native SwiftUI shell around the phone app served by
/// the user's own PC. First run asks for the phone link shown in JARVIS (Settings -> Remote
/// Access); the link is saved and later starts go straight to the dashboard.
struct RootView: View {
    @AppStorage("pc_url") private var pcUrl: String = ""

    var body: some View {
        if pcUrl.isEmpty {
            ConnectView()
        } else {
            PhoneView(urlString: pcUrl)
        }
    }
}

struct ConnectView: View {
    @AppStorage("pc_url") private var pcUrl: String = ""
    @State private var draft: String = ""

    var body: some View {
        ZStack {
            Color(red: 0.012, green: 0.027, blue: 0.047).ignoresSafeArea()
            VStack(spacing: 14) {
                Spacer()
                Text("J.A.R.V.I.S.")
                    .font(.system(size: 30, weight: .bold, design: .monospaced))
                    .foregroundColor(.white)
                Text("JARVIS REMOTE FOR IPHONE")
                    .font(.system(size: 11, weight: .semibold, design: .monospaced))
                    .foregroundColor(Color(red: 0, green: 0.83, blue: 1))
                Text("On the PC open JARVIS, go to Settings \u{2192} Remote Access and press START. Type the phone link shown there, for example http://192.168.1.20:8772. You can also scan the QR code with the Camera app and open the link.")
                    .font(.footnote)
                    .foregroundColor(.gray)
                    .multilineTextAlignment(.center)
                    .padding(.top, 6)
                TextField("http://192.168.1.20:8772", text: $draft)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .keyboardType(.URL)
                    .foregroundColor(.white)
                    .padding(14)
                    .background(Color.white.opacity(0.07))
                    .cornerRadius(12)
                Button(action: connect) {
                    Text("CONNECT")
                        .font(.system(size: 13, weight: .bold, design: .monospaced))
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 12)
                }
                .buttonStyle(.borderedProminent)
                .tint(Color(red: 0, green: 0.55, blue: 0.8))
                Spacer()
                Text("Your PC serves this app. Use home Wi-Fi or Tailscale.")
                    .font(.caption2)
                    .foregroundColor(.gray)
            }
            .padding(26)
        }
    }

    private func connect() {
        var value = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        if value.isEmpty { return }
        if !value.lowercased().hasPrefix("http") { value = "http://" + value }
        pcUrl = value
    }
}

struct PhoneView: View {
    let urlString: String
    @AppStorage("pc_url") private var pcUrl: String = ""

    var body: some View {
        ZStack(alignment: .bottomTrailing) {
            WebPane(urlString: urlString).ignoresSafeArea()
            Button(action: { pcUrl = "" }) {
                Image(systemName: "gearshape.fill")
                    .font(.system(size: 15, weight: .semibold))
                    .foregroundColor(Color(red: 0, green: 0.83, blue: 1))
                    .frame(width: 42, height: 42)
                    .background(Color.black.opacity(0.6))
                    .clipShape(Circle())
            }
            .padding(.trailing, 12)
            .padding(.bottom, 84)
            .accessibilityLabel("Change PC")
        }
    }
}

struct WebPane: UIViewRepresentable {
    let urlString: String

    func makeUIView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.allowsInlineMediaPlayback = true
        let web = WKWebView(frame: .zero, configuration: config)
        web.backgroundColor = UIColor(red: 0.012, green: 0.027, blue: 0.047, alpha: 1)
        web.isOpaque = false
        web.scrollView.contentInsetAdjustmentBehavior = .never
        web.allowsBackForwardNavigationGestures = true
        if let url = URL(string: urlString) {
            web.load(URLRequest(url: url))
        }
        return web
    }

    func updateUIView(_ web: WKWebView, context: Context) {
        if web.url == nil, let url = URL(string: urlString) {
            web.load(URLRequest(url: url))
        }
    }
}
