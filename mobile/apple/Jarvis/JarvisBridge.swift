import AVFoundation
import Foundation
import WebKit
#if os(iOS)
import UIKit
#else
import AppKit
#endif

/// Native side of the JS bridge for iPhone, iPad and Mac.
/// Speech (SFSpeechRecognizer + AVSpeechSynthesizer), Vision hand gestures and QR scanning,
/// haptics, torch, battery, volume (Mac), apps, calls/messages/shortcuts (iPhone) - all real.
final class JarvisBridge: NSObject {
    private weak var web: WKWebView?
    private let speaker = JarvisSpeaker()
    private let listener = JarvisListener()
    private let camera = JarvisCamera()
    #if os(iOS)
    private let caller = JarvisCaller()
    #endif
    private var wantListen = false
    private var speaking = false
    private var speakGen = 0
    private var pendingSpeakId: Int64 = -1

    init(web: WKWebView) {
        super.init()
        self.web = web
        listener.onText = { [weak self] text, final in self?.emit(["type": "stt", "text": text, "final": final]) }
        listener.onLevel = { [weak self] v in self?.emit(["type": "level", "v": v]) }
        listener.onError = { [weak self] msg in self?.emit(["type": "listenError", "error": msg]) }
        camera.onQr = { [weak self] text in self?.emit(["type": "qr", "text": text]) }
        camera.onGesture = { [weak self] name in self?.emit(["type": "gesture", "name": name]) }
        camera.onHand = { [weak self] x, y in self?.emit(["type": "hand", "x": x, "y": y]) }
        camera.onHandLost = { [weak self] in self?.emit(["type": "hand"]) }
        camera.onError = { [weak self] msg in self?.emit(["type": "gestureError", "error": msg]) }
        #if os(iOS)
        caller.onBusy = { [weak self] busy in
            guard let self = self, self.wantListen else { return }
            if busy { self.listener.stopForSpeech() } else { self.listener.resumeAfterSpeech() }
        }
        #endif
    }

    /* ---------------- native -> JS ---------------- */

    private func emit(_ dict: [String: Any]) {
        let run = { [weak self] in
            guard let self = self, let web = self.web else { return }
            guard let data = try? JSONSerialization.data(withJSONObject: dict, options: []),
                  let json = String(data: data, encoding: .utf8),
                  let litData = try? JSONSerialization.data(withJSONObject: [json], options: []),
                  let arr = String(data: litData, encoding: .utf8) else { return }
            let literal = String(arr.dropFirst().dropLast())
            web.evaluateJavaScript("window.jarvisNative && window.jarvisNative(\(literal))", completionHandler: nil)
        }
        if Thread.isMainThread { run() } else { DispatchQueue.main.async(execute: run) }
    }

    private func reply(_ id: Int64, _ ok: Bool, _ data: [String: Any]? = nil, _ error: String? = nil) {
        var d: [String: Any] = ["type": "reply", "id": id, "ok": ok]
        if ok, let data = data { d["data"] = data }
        if !ok { d["error"] = error ?? "Failed." }
        emit(d)
    }

    /* ---------------- JS -> native ---------------- */

    func handle(_ body: Any) {
        guard let s = body as? String, let data = s.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return }
        let cmd = obj["cmd"] as? String ?? ""
        let id = (obj["id"] as? NSNumber)?.int64Value ?? 0
        DispatchQueue.main.async { [weak self] in self?.route(cmd, id, obj) }
    }

    private func route(_ cmd: String, _ id: Int64, _ m: [String: Any]) {
        switch cmd {
        case "hello": onHello(id)
        case "listen": onListen(id, m["on"] as? Bool ?? false)
        case "speak": onSpeak(id, m["text"] as? String ?? "")
        case "stopSpeak": onStopSpeak(id)
        case "haptic": haptic(m["kind"] as? String ?? "soft"); reply(id, true)
        case "openUrl": openUrl(id, m["url"] as? String ?? "")
        case "openApp": openApp(id, m["name"] as? String ?? "")
        case "dial": openPhoneURL(id, "tel", m["number"] as? String ?? "", nil)
        case "sms": openPhoneURL(id, "sms", m["number"] as? String ?? "", m["body"] as? String ?? "")
        case "shortcut": runShortcut(id, m["name"] as? String ?? "")
        case "torch": onTorch(id, m["on"] as? Bool ?? false)
        case "battery": onBattery(id)
        case "volume": onVolume(id, m["action"] as? String ?? "up")
        case "scanQr": onScan(id)
        case "gestures": onGestures(id, m["on"] as? Bool ?? false)
        case "http": JarvisNative.http(m["url"] as? String ?? "", max: m["max"] as? Int ?? 300_000, done: answer(id))
        case "contact": JarvisNative.contact(m["name"] as? String ?? "", done: answer(id))
        case "saveFile": JarvisNative.save(m["name"] as? String ?? "", m["content"] as? String ?? "", done: answer(id))
        case "remind": JarvisNative.remind(m["text"] as? String ?? "", seconds: (m["seconds"] as? NSNumber)?.doubleValue ?? 60, done: answer(id))
        case "localAsk": JarvisNative.ask(system: m["system"] as? String ?? "", prompt: m["prompt"] as? String ?? "", done: answer(id))
        case "lanIp":
            if let ip = JarvisNative.lanAddress() { reply(id, true, ["ip": ip]) } else { reply(id, false, nil, "Connect to your home Wi-Fi first, sir.") }
        #if os(iOS)
        case "watch":
            caller.link(base: m["base"] as? String ?? "", token: m["token"] as? String ?? "", after: m["after"] as? Int ?? -1)
            reply(id, true)
        case "ring":
            caller.ring(m["text"] as? String ?? "", id: m["callId"] as? Int) { [weak self] ok, err in self?.reply(id, ok, nil, err) }
        #endif
        default: reply(id, false, nil, "Unknown command: \(cmd)")
        }
    }

    private func answer(_ id: Int64) -> JarvisNative.Done {
        return { [weak self] ok, data, error in self?.reply(id, ok, data, error) }
    }

    private func onHello(_ id: Int64) {
        #if os(iOS)
        let platform = "ios"
        let device = (UIDevice.current.model + " " + UIDevice.current.name).trimmingCharacters(in: .whitespaces)
        #else
        let platform = "macos"
        let device = Host.current().localizedName ?? "Mac"
        #endif
        let version = (Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String) ?? ""
        let hasCamera = JarvisCamera.hasCamera
        #if os(iOS)
        let canRing = true
        #else
        let canRing = false
        #endif
        reply(id, true, [
            "platform": platform,
            "device": device,
            "canListen": JarvisListener.available,
            "canSpeak": true,
            "canScan": hasCamera,
            "canGestures": hasCamera,
            "canHttp": true,
            "canRemind": true,
            "canRing": canRing,
            "canThink": JarvisNative.canThink,
            "version": version
        ])
    }

    /* ---------------- speech ---------------- */

    private func onListen(_ id: Int64, _ on: Bool) {
        if on {
            wantListen = true
            listener.start()
            reply(id, true)
        } else {
            wantListen = false
            listener.stop()
            reply(id, true)
        }
    }

    private func onSpeak(_ id: Int64, _ raw: String) {
        let text = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        if text.isEmpty { reply(id, true); return }
        if wantListen { listener.stopForSpeech() }   // do not let the microphone hear JARVIS
        stopSpeechInternal(notify: false)
        speakGen += 1
        let myGen = speakGen
        pendingSpeakId = id
        speaking = true
        emit(["type": "speak", "on": true])
        speaker.onFinish = { [weak self] ok, err in
            guard let self = self, self.speakGen == myGen else { return }
            self.speaking = false
            let pid = self.pendingSpeakId
            self.pendingSpeakId = -1
            self.emit(["type": "speak", "on": false])
            if pid >= 0 { self.reply(pid, ok, nil, err) }
            if self.wantListen { self.listener.resumeAfterSpeech() }
        }
        speaker.speak(text)
    }

    private func stopSpeechInternal(notify: Bool) {
        speakGen += 1
        let pid = pendingSpeakId
        pendingSpeakId = -1
        let was = speaking
        speaking = false
        speaker.onFinish = nil
        speaker.stop()
        if was && notify { emit(["type": "speak", "on": false]) }
        if pid >= 0 { reply(pid, true) }
    }

    private func onStopSpeak(_ id: Int64) {
        stopSpeechInternal(notify: true)
        reply(id, true)
        if wantListen { listener.resumeAfterSpeech() }
    }

    /* ---------------- small native actions ---------------- */

    private func haptic(_ kind: String) {
        #if os(iOS)
        let style: UIImpactFeedbackGenerator.FeedbackStyle
        switch kind {
        case "double": style = .heavy
        case "success": style = .rigid
        default: style = .medium
        }
        UIImpactFeedbackGenerator(style: style).impactOccurred()
        if kind == "success" || kind == "double" {
            UINotificationFeedbackGenerator().notificationOccurred(kind == "success" ? .success : .warning)
        }
        #else
        NSHapticFeedbackManager.defaultPerformer.perform(.generic, performanceTime: .now)
        #endif
    }

    private func openURL(_ url: URL, done: @escaping (Bool) -> Void) {
        #if os(iOS)
        UIApplication.shared.open(url, options: [:]) { ok in done(ok) }
        #else
        done(NSWorkspace.shared.open(url))
        #endif
    }

    private func openUrl(_ id: Int64, _ raw: String) {
        var s = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        if s.isEmpty { reply(id, false, nil, "No web address was given, sir."); return }
        if !s.contains("://") && !s.lowercased().hasPrefix("mailto:") { s = "https://" + s }
        guard let url = URL(string: s) else { reply(id, false, nil, "That address is not valid, sir."); return }
        openURL(url) { [weak self] ok in
            self?.reply(id, ok, nil, ok ? nil : "I could not open that address, sir.")
        }
    }

    private func openPhoneURL(_ id: Int64, _ kind: String, _ number: String, _ body: String?) {
        let digits = number.filter { $0.isNumber || $0 == "+" }
        if digits.filter({ $0.isNumber }).count < 3 {
            reply(id, false, nil, "That phone number is too short, sir.")
            return
        }
        #if os(iOS)
        var urlString: String
        if kind == "tel" {
            urlString = "tel:\(digits)"
        } else {
            urlString = "sms:\(digits)"
            if let b = body, !b.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                let enc = b.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? ""
                urlString += "&body=\(enc)"
            }
        }
        guard let url = URL(string: urlString) else {
            reply(id, false, nil, "I could not build that link, sir.")
            return
        }
        UIApplication.shared.open(url, options: [:]) { [weak self] ok in
            if !ok {
                self?.reply(id, false, nil, "I could not open the phone or messages app, sir.")
                return
            }
            let msg: String
            if kind == "tel" {
                msg = "Calling, sir. Confirm the call if iPhone asks."
            } else {
                msg = (body ?? "").trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? "Message ready, sir." : "Message ready, sir. Press send."
            }
            self?.reply(id, true, ["message": msg])
        }
        #else
        reply(id, false, nil, "Calls and texts are only on iPhone, sir.")
        #endif
    }

    private func runShortcut(_ id: Int64, _ raw: String) {
        let name = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        if name.isEmpty { reply(id, false, nil, "Tell me the name of the shortcut, sir."); return }
        let enc = name.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? ""
        guard let url = URL(string: "shortcuts://run-shortcut?name=\(enc)") else {
            reply(id, false, nil, "That shortcut name is not valid, sir.")
            return
        }
        openURL(url) { [weak self] ok in
            self?.reply(id, ok, ok ? ["message": "Running your shortcut, sir."] : nil,
                        ok ? nil : "The Shortcuts app is not available here, sir.")
        }
    }

    /* ---------------- apps ---------------- */

    #if os(iOS)
    private static let iosSchemes: [String: String] = [
        "spotify": "spotify://",
        "youtube": "youtube://",
        "maps": "maps://",
        "google maps": "comgooglemaps://",
        "whatsapp": "whatsapp://",
        "instagram": "instagram://app",
        "snapchat": "snapchat://",
        "telegram": "tg://",
        "waze": "waze://",
        "uber": "uber://",
        "lyft": "lyft://",
        "mail": "mailto:",
        "email": "mailto:",
        "messages": "sms://",
        "texts": "sms://",
        "phone": "tel://",
        "dialer": "tel://",
        "facetime": "facetime://",
        "photos": "photos-redirect://",
        "photo library": "photos-redirect://",
        "music": "music://",
        "apple music": "music://",
        "calendar": "calshow://",
        "reminders": "x-apple-reminderkit://",
        "notes": "mobilenotes://",
        "files": "shareddocuments://",
        "health": "x-apple-health://",
        "wallet": "shoebox://",
        "podcasts": "podcasts://",
        "app store": "itms-apps://itunes.apple.com",
        "shortcuts": "shortcuts://",
        "weather": "weather://"
    ]
    #endif

    private func openApp(_ id: Int64, _ raw: String) {
        let name = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        let q = name.lowercased().replacingOccurrences(of: "^(the|my)\\s+", with: "", options: .regularExpression)
        if q.isEmpty { reply(id, false, nil, "Name an app to open, sir."); return }
        #if os(iOS)
        var target: String?
        if q == "settings" || q == "phone settings" || q == "system settings" {
            target = UIApplication.openSettingsURLString
        } else if let hit = JarvisBridge.iosSchemes[q] {
            target = hit
        } else if q.contains("shortcut") {
            target = "shortcuts://"
        }
        guard let s = target, let url = URL(string: s) else {
            reply(id, false, nil, "I can't open \(name) directly on iPhone, sir. Make a Shortcuts shortcut for it and say: run shortcut \(name).")
            return
        }
        UIApplication.shared.open(url, options: [:]) { [weak self] ok in
            self?.reply(id, ok, ok ? ["message": "Opening \(name), sir."] : nil,
                        ok ? nil : "I could not open \(name), sir. Is the app installed?")
        }
        #else
        openMacApp(id, name, q)
        #endif
    }

    #if os(macOS)
    private func openMacApp(_ id: Int64, _ raw: String, _ q: String) {
        DispatchQueue.global().async { [weak self] in
            let fm = FileManager.default
            let roots = ["/Applications", "/System/Applications", "/System/Applications/Utilities",
                         NSHomeDirectory() + "/Applications", "/Applications/Utilities"]
            var bestScore = 0
            var bestPath: String?
            var bestLabel = raw
            let compact = q.replacingOccurrences(of: " ", with: "")
            for root in roots {
                guard let items = try? fm.contentsOfDirectory(atPath: root) else { continue }
                for item in items where item.hasSuffix(".app") {
                    let label = String(item.dropLast(4))
                    let lb = label.lowercased()
                    var score = 0
                    if lb == q { score = 100 }
                    else if lb.hasPrefix(q) || q.hasPrefix(lb) { score = 80 }
                    else if lb.contains(q) { score = 60 }
                    else if q.count >= 3 && q.contains(lb) { score = 45 }
                    else if compact.count >= 3 && lb.replacingOccurrences(of: " ", with: "").contains(compact) { score = 35 }
                    if score > bestScore {
                        bestScore = score
                        bestPath = root + "/" + item
                        bestLabel = label
                    }
                }
            }
            if let path = bestPath {
                self?.openURL(URL(fileURLWithPath: path)) { ok in
                    self?.reply(id, ok, ok ? ["message": "Opening \(bestLabel), sir."] : nil,
                                ok ? nil : "I could not open \(raw), sir.")
                }
                return
            }
            // LaunchServices fallback: finds apps installed elsewhere (for example Unreal Engine).
            let p = Process()
            p.executableURL = URL(fileURLWithPath: "/usr/bin/open")
            p.arguments = ["-a", raw]
            p.standardOutput = Pipe()
            p.standardError = Pipe()
            do {
                try p.run()
                p.waitUntilExit()
                if p.terminationStatus == 0 {
                    self?.reply(id, true, ["message": "Opening \(raw), sir."])
                } else {
                    self?.reply(id, false, nil, "I can't find an app called \(raw) on this Mac, sir.")
                }
            } catch {
                self?.reply(id, false, nil, "I can't find an app called \(raw) on this Mac, sir.")
            }
        }
    }
    #endif

    /* ---------------- torch, battery, volume ---------------- */

    private func onTorch(_ id: Int64, _ on: Bool) {
        #if os(iOS)
        guard let device = AVCaptureDevice.default(for: .video), device.hasTorch else {
            reply(id, false, nil, "This device has no torch, sir.")
            return
        }
        do {
            try device.lockForConfiguration()
            defer { device.unlockForConfiguration() }
            if on {
                try device.setTorchModeOn(level: AVCaptureDevice.maxAvailableTorchLevel)
            } else {
                device.torchMode = .off
            }
            reply(id, true)
        } catch {
            reply(id, false, nil, "I could not switch the torch, sir.")
        }
        #else
        reply(id, false, nil, "A Mac has no torch, sir.")
        #endif
    }

    private func onBattery(_ id: Int64) {
        #if os(iOS)
        UIDevice.current.isBatteryMonitoringEnabled = true
        let level = UIDevice.current.batteryLevel
        if level < 0 {
            reply(id, false, nil, "I could not read the battery, sir.")
            return
        }
        let pct = Int((level * 100).rounded())
        let state = UIDevice.current.batteryState
        reply(id, true, ["level": pct, "charging": state == .charging || state == .full])
        #else
        DispatchQueue.global().async { [weak self] in
            let p = Process()
            p.executableURL = URL(fileURLWithPath: "/usr/bin/pmset")
            p.arguments = ["-g", "batt"]
            let pipe = Pipe()
            p.standardOutput = pipe
            do {
                try p.run()
                p.waitUntilExit()
                let data = pipe.fileHandleForReading.readDataToEndOfFile()
                let text = String(data: data, encoding: .utf8) ?? ""
                if let r = text.range(of: "\\d+%", options: .regularExpression),
                   let pct = Int(text[r].replacingOccurrences(of: "%", with: "")) {
                    let charging = (text.contains("charging") && !text.contains("discharging")) || text.contains("AC Power")
                    self?.reply(id, true, ["level": pct, "charging": charging])
                    return
                }
                self?.reply(id, false, nil, "No battery on this Mac, sir.")
            } catch {
                self?.reply(id, false, nil, "I could not read the battery, sir.")
            }
        }
        #endif
    }

    private func onVolume(_ id: Int64, _ action: String) {
        #if os(macOS)
        let script: String
        let message: String
        switch action {
        case "down":
            script = "set volume output volume ((output volume of (get volume settings)) - 10)"
            message = "Volume down, sir."
        case "mute":
            script = "set volume with output muted"
            message = "Muted, sir."
        case "unmute":
            script = "set volume without output muted\nset volume output volume 30"
            message = "Sound back on, sir."
        default:
            script = "set volume output volume ((output volume of (get volume settings)) + 10)"
            message = "Volume up, sir."
        }
        DispatchQueue.global().async { [weak self] in
            let p = Process()
            p.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
            p.arguments = ["-e", script]
            p.standardOutput = Pipe()
            p.standardError = Pipe()
            do {
                try p.run()
                p.waitUntilExit()
                if p.terminationStatus == 0 {
                    self?.reply(id, true, ["message": message])
                } else {
                    self?.reply(id, false, nil, "I could not change the volume, sir.")
                }
            } catch {
                self?.reply(id, false, nil, "I could not change the volume, sir.")
            }
        }
        #else
        reply(id, false, nil, "iPhone does not let apps change the volume, sir. Use the buttons on the side.")
        #endif
    }

    /* ---------------- camera: QR pairing + hand gestures ---------------- */

    private func onScan(_ id: Int64) {
        camera.start(mode: .scanQr, front: false) { [weak self] ok, err in
            if ok { self?.reply(id, true) } else { self?.reply(id, false, nil, err ?? "The camera could not start, sir.") }
        }
    }

    private func onGestures(_ id: Int64, _ on: Bool) {
        if !on {
            camera.stop()
            emit(["type": "hand"])
            reply(id, true)
            return
        }
        camera.start(mode: .gestures, front: true) { [weak self] ok, err in
            if ok { self?.reply(id, true) } else { self?.reply(id, false, nil, err ?? "The camera could not start, sir.") }
        }
    }
}
