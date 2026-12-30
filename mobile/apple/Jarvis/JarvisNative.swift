import AVFoundation
import Contacts
import Foundation
import UserNotifications
#if os(iOS)
import CallKit
import UIKit
#endif
#if canImport(FoundationModels)
import FoundationModels
#endif

/// Device abilities the on-device agent uses: web reading, contacts, files, reminders and Apple's own model.
enum JarvisNative {
    typealias Done = (Bool, [String: Any]?, String?) -> Void

    /* ---------------- web ---------------- */

    /// Pages picked by the AI must be public: never the router, the computer or other home devices.
    static func isPublic(_ url: URL) -> Bool {
        guard let scheme = url.scheme?.lowercased(), scheme == "http" || scheme == "https",
              let host = url.host?.lowercased(), host.contains("."), !host.contains(":") else { return false }
        if host.hasSuffix(".local") || host.hasSuffix(".lan") || host.hasSuffix(".home") { return false }
        let parts = host.split(separator: ".").map { Int($0) }
        if parts.allSatisfy({ $0 != nil }) {
            guard parts.count == 4, let a = parts[0], let b = parts[1] else { return false }
            return !(a == 0 || a == 10 || a == 127 || a >= 224 || (a == 169 && b == 254) || (a == 192 && b == 168)
                     || (a == 172 && (16...31).contains(b)) || (a == 100 && (64...127).contains(b)))
        }
        return true
    }

    private final class PublicOnly: NSObject, URLSessionTaskDelegate {
        func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                        newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
            completionHandler(request.url.map(JarvisNative.isPublic) == true ? request : nil)
        }
    }
    private static let session = URLSession(configuration: .ephemeral, delegate: PublicOnly(), delegateQueue: nil)

    static func http(_ address: String, max: Int, done: @escaping Done) {
        guard let url = URL(string: address), isPublic(url) else { done(false, nil, "That address is not a public web page."); return }
        var request = URLRequest(url: url, timeoutInterval: 20)
        request.setValue("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1", forHTTPHeaderField: "User-Agent")
        session.dataTask(with: request) { data, response, error in
            let status = (response as? HTTPURLResponse)?.statusCode ?? 0
            guard let data = data, error == nil, (200..<300).contains(status) else {
                done(false, nil, error?.localizedDescription ?? "The page answered with error \(status).")
                return
            }
            let part = data.prefix(Swift.min(max, 1_000_000))
            done(true, ["body": String(decoding: part, as: UTF8.self)], nil)
        }.resume()
    }

    static func lanAddress() -> String? {
        var list: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&list) == 0 else { return nil }
        defer { freeifaddrs(list) }
        var found: [String: String] = [:]
        var cursor = list
        while let item = cursor {
            defer { cursor = item.pointee.ifa_next }
            guard let addr = item.pointee.ifa_addr, addr.pointee.sa_family == UInt8(AF_INET) else { continue }
            var host = [CChar](repeating: 0, count: Int(NI_MAXHOST))
            if getnameinfo(addr, socklen_t(addr.pointee.sa_len), &host, socklen_t(host.count), nil, 0, NI_NUMERICHOST) == 0 {
                found[String(cString: item.pointee.ifa_name)] = String(cString: host)
            }
        }
        return found["en0"] ?? found["en1"]
    }

    /* ---------------- people ---------------- */

    static func contact(_ name: String, done: @escaping Done) {
        let store = CNContactStore()
        store.requestAccess(for: .contacts) { granted, _ in
            guard granted else { done(false, nil, "I need access to your contacts for that, sir."); return }
            let keys = [CNContactGivenNameKey, CNContactFamilyNameKey, CNContactNicknameKey, CNContactPhoneNumbersKey] as [CNKeyDescriptor]
            var people = (try? store.unifiedContacts(matching: CNContact.predicateForContacts(matchingName: name), keysToFetch: keys)) ?? []
            people = people.filter { !$0.phoneNumbers.isEmpty }
            guard let person = people.first else { done(false, nil, "I cannot find \(name) in your contacts, sir."); return }
            let mobile = person.phoneNumbers.first { $0.label == CNLabelPhoneNumberMobile || $0.label == CNLabelPhoneNumberiPhone }
            let full = [person.givenName, person.familyName].filter { !$0.isEmpty }.joined(separator: " ")
            done(true, ["name": full.isEmpty ? name : full, "number": (mobile ?? person.phoneNumbers[0]).value.stringValue], nil)
        }
    }

    /* ---------------- files and reminders ---------------- */

    static func save(_ name: String, _ content: String, done: Done) {
        let bad = CharacterSet(charactersIn: "/\\:?%*|\"<>").union(.controlCharacters)
        let clean = name.components(separatedBy: bad).joined(separator: "-").trimmingCharacters(in: CharacterSet(charactersIn: ". "))
        guard !clean.isEmpty, var folder = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask).first else {
            done(false, nil, "That file name does not work, sir."); return
        }
        #if os(macOS)
        folder.appendPathComponent("JARVIS")
        #endif
        do {
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            var file = folder.appendingPathComponent(clean)
            let base = file.deletingPathExtension().lastPathComponent, ext = file.pathExtension
            var n = 2
            while FileManager.default.fileExists(atPath: file.path) {      // never overwrite an earlier file
                file = folder.appendingPathComponent(ext.isEmpty ? "\(base) \(n)" : "\(base) \(n).\(ext)")
                n += 1
            }
            try content.write(to: file, atomically: true, encoding: .utf8)
            #if os(macOS)
            let place = "in Documents, JARVIS"
            #else
            let place = "in the Files app, under JARVIS"
            #endif
            done(true, ["message": "Saved \(file.lastPathComponent) \(place), sir.", "path": file.path], nil)
        } catch {
            done(false, nil, "I could not save that file, sir. \(error.localizedDescription)")
        }
    }

    static func remind(_ text: String, seconds: Double, done: @escaping Done) {
        let center = UNUserNotificationCenter.current()
        center.requestAuthorization(options: [.alert, .sound]) { granted, _ in
            guard granted else { done(false, nil, "I need permission for notifications to remind you, sir."); return }
            let note = UNMutableNotificationContent()
            note.title = "J.A.R.V.I.S."
            note.body = text
            note.sound = .default
            if #available(iOS 15.0, macOS 12.0, *) { note.interruptionLevel = .timeSensitive }
            let when = UNTimeIntervalNotificationTrigger(timeInterval: Swift.max(1, seconds), repeats: false)
            center.add(UNNotificationRequest(identifier: UUID().uuidString, content: note, trigger: when)) { error in
                let f = DateFormatter()
                f.timeStyle = .short
                f.dateStyle = seconds > 64_800 ? .medium : .none
                done(error == nil, ["message": "I will remind you at \(f.string(from: Date().addingTimeInterval(seconds))), sir."], error?.localizedDescription)
            }
        }
    }

    /* ---------------- Apple's on-device model: free, offline, no limits ---------------- */

    static var canThink: Bool {
        #if canImport(FoundationModels)
        if #available(iOS 26.0, macOS 26.0, *) { return SystemLanguageModel.default.isAvailable }
        #endif
        return false
    }

    static func ask(system: String, prompt: String, done: @escaping Done) {
        #if canImport(FoundationModels)
        if #available(iOS 26.0, macOS 26.0, *) {
            Task {
                do {
                    let reply = try await LanguageModelSession(instructions: system).respond(to: prompt)
                    done(true, ["text": reply.content], nil)
                } catch {
                    done(false, nil, error.localizedDescription)
                }
            }
            return
        }
        #endif
        done(false, nil, "This device has no built-in model.")
    }
}

#if os(iOS)
/// "Call me when it is done": the phone rings with the normal incoming call screen, and JARVIS speaks when
/// you answer. While the app is in the background this object asks the linked computer for calls itself,
/// because the page is asleep then. iOS keeps the app alive as long as the microphone session is running.
final class JarvisCaller: NSObject, CXProviderDelegate, AVSpeechSynthesizerDelegate {
    private let provider: CXProvider
    private let calls = CXCallController()
    private let voice = AVSpeechSynthesizer()
    private var waiting: [UUID: String] = [:]
    private var active: UUID?
    private var rung = Set<Int>()
    private var timer: Timer?
    private var base = "", token = "", after = -1
    /// Hands the microphone to the call and takes it back afterwards.
    var onBusy: ((Bool) -> Void)?

    override init() {
        let config = CXProviderConfiguration()
        config.supportsVideo = false
        config.maximumCallsPerCallGroup = 1
        config.supportedHandleTypes = [.generic]
        config.includesCallsInRecents = false
        provider = CXProvider(configuration: config)
        super.init()
        provider.setDelegate(self, queue: .main)
        voice.delegate = self
        let center = NotificationCenter.default
        center.addObserver(self, selector: #selector(sleepNow), name: UIApplication.didEnterBackgroundNotification, object: nil)
        center.addObserver(self, selector: #selector(wakeNow), name: UIApplication.willEnterForegroundNotification, object: nil)
    }

    func link(base: String, token: String, after: Int) {
        if base != self.base { rung.removeAll() }
        (self.base, self.token, self.after) = (base, token, after)
    }

    func ring(_ text: String, id: Int?, done: @escaping (Bool, String?) -> Void) {
        if let id = id, !rung.insert(id).inserted { done(true, nil); return }
        let call = UUID()
        waiting[call] = text
        let update = CXCallUpdate()
        update.remoteHandle = CXHandle(type: .generic, value: "J.A.R.V.I.S.")
        update.localizedCallerName = "J.A.R.V.I.S."
        update.hasVideo = false
        provider.reportNewIncomingCall(with: call, update: update) { [weak self] error in
            if error != nil {                       // Focus or a blocked call: leave a notification instead
                self?.waiting[call] = nil
                JarvisNative.remind(text, seconds: 1) { _, _, _ in }
            }
            done(error == nil, error?.localizedDescription)
        }
    }

    @objc private func sleepNow() {
        guard !base.isEmpty, !token.isEmpty else { return }
        timer?.invalidate()
        timer = Timer.scheduledTimer(withTimeInterval: 8, repeats: true) { [weak self] _ in self?.poll() }
    }

    @objc private func wakeNow() {
        timer?.invalidate()
        timer = nil
    }

    private func poll() {
        guard let url = URL(string: base + "/api/phone/poll?after=\(after)") else { return }
        var request = URLRequest(url: url, timeoutInterval: 6)
        request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        URLSession.shared.dataTask(with: request) { [weak self] data, _, _ in
            guard let data = data, let body = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return }
            DispatchQueue.main.async {
                guard let self = self else { return }
                if let cursor = body["cursor"] as? Int { self.after = Swift.max(self.after, cursor) }
                for item in body["commands"] as? [[String: Any]] ?? [] where item["cmd"] as? String == "call" {
                    let text = (item["args"] as? [String: Any])?["text"] as? String ?? "Your computer has finished, sir."
                    self.ring(text, id: item["id"] as? Int) { _, _ in }
                }
            }
        }.resume()
    }

    /* ---- call screen ---- */

    func providerDidReset(_ provider: CXProvider) {
        waiting.removeAll()
        active = nil
        voice.stopSpeaking(at: .immediate)
        onBusy?(false)
    }

    func provider(_ provider: CXProvider, perform action: CXAnswerCallAction) {
        active = action.callUUID
        onBusy?(true)
        try? AVAudioSession.sharedInstance().setCategory(.playAndRecord, mode: .voiceChat, options: [.allowBluetooth])
        action.fulfill()
    }

    func provider(_ provider: CXProvider, didActivate audioSession: AVAudioSession) {
        guard let call = active, let text = waiting[call] else { return }
        let words = AVSpeechUtterance(string: text)
        words.voice = JarvisSpeaker.bestVoice()
        words.rate = 0.49
        words.pitchMultiplier = 0.92
        words.preUtteranceDelay = 0.5
        voice.speak(words)
    }

    func provider(_ provider: CXProvider, perform action: CXEndCallAction) {
        voice.stopSpeaking(at: .immediate)
        waiting[action.callUUID] = nil
        active = nil
        action.fulfill()
    }

    func provider(_ provider: CXProvider, didDeactivate audioSession: AVAudioSession) {
        onBusy?(false)
    }

    func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didFinish utterance: AVSpeechUtterance) {
        guard let call = active else { return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) { [weak self] in
            self?.calls.request(CXTransaction(action: CXEndCallAction(call: call))) { _ in }
        }
    }
}
#endif
