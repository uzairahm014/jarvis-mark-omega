import AVFoundation
import Foundation
import Speech

/// British butler voice: picks the best en-GB voice on the device (enhanced / premium Daniel or
/// similar when the user has downloaded it), slower rate and a slightly lower pitch.
final class JarvisSpeaker: NSObject, AVSpeechSynthesizerDelegate {
    private let synth = AVSpeechSynthesizer()
    private(set) var isSpeaking = false
    private var current: AVSpeechUtterance?
    var onFinish: ((Bool, String?) -> Void)?

    override init() {
        super.init()
        synth.delegate = self
    }

    static func bestVoice() -> AVSpeechSynthesisVoice? {
        let voices = AVSpeechSynthesisVoice.speechVoices().filter { $0.language.hasPrefix("en") }
        let preferred = ["Daniel", "Oliver", "Arthur", "Malcolm", "George", "Rishi", "Serena"]
        func score(_ v: AVSpeechSynthesisVoice) -> Int {
            var s = 0
            if v.language == "en-GB" { s += 40 }
            else if v.language.hasPrefix("en-GB") { s += 30 }
            else { s += 5 }
            let name = v.name
            for (i, n) in preferred.enumerated() where name.localizedCaseInsensitiveContains(n) {
                s += 30 - i * 2
                break
            }
            if name.localizedCaseInsensitiveContains("male") { s += 8 }
            if name.localizedCaseInsensitiveContains("female") { s -= 10 }
            if v.quality == .enhanced { s += 12 }
            if #available(iOS 16.0, macOS 13.0, *), v.quality == .premium { s += 20 }
            return s
        }
        return voices.max(by: { score($0) < score($1) })
    }

    func speak(_ text: String) {
        if synth.isSpeaking || synth.isPaused {
            current = nil
            synth.stopSpeaking(at: .immediate)
        }
        let utterance = AVSpeechUtterance(string: text)
        if let voice = JarvisSpeaker.bestVoice() { utterance.voice = voice }
        utterance.rate = 0.49
        utterance.pitchMultiplier = 0.92
        utterance.volume = 1.0
        utterance.preUtteranceDelay = 0.0
        utterance.postUtteranceDelay = 0.0
        current = utterance
        isSpeaking = true
        synth.speak(utterance)
    }

    func stop() {
        current = nil
        isSpeaking = false
        if synth.isSpeaking || synth.isPaused {
            synth.stopSpeaking(at: .immediate)
        }
    }

    func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didStart utterance: AVSpeechUtterance) {}

    func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didFinish utterance: AVSpeechUtterance) {
        // Ignore callbacks from an old sentence that was replaced by a newer one.
        guard let active = current, utterance === active else { return }
        current = nil
        isSpeaking = false
        onFinish?(true, nil)
    }

    func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didCancel utterance: AVSpeechUtterance) {
        guard let active = current, utterance === active else { return }
        current = nil
        isSpeaking = false
        onFinish?(true, nil)
    }
}

/// Always-listening speech recognition with the system recognizer (SFSpeechRecognizer).
/// Emits partial and final transcripts plus a live microphone level for the hologram.
final class JarvisListener {
    private let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "en-US"))
    private let engine = AVAudioEngine()
    private var request: SFSpeechAudioBufferRecognitionRequest?
    private var task: SFSpeechRecognitionTask?
    private var want = false
    private var running = false
    private var gen = 0
    private var restartWork: DispatchWorkItem?
    private let utterance = UtteranceEnd()

    init() {
        // The command is complete: pass it on, then start fresh so the next one does not contain this one.
        utterance.onEnd = { [weak self] text in
            guard let self = self else { return }
            self.onText?(text, true)
            if self.running { self.finished(self.gen) }
        }
    }

    var onText: ((String, Bool) -> Void)?
    var onLevel: ((Float) -> Void)?
    var onError: ((String) -> Void)?

    static var available: Bool {
        SFSpeechRecognizer(locale: Locale(identifier: "en-US")) != nil
    }

    static func requestPermission(_ done: @escaping (Bool) -> Void) {
        SFSpeechRecognizer.requestAuthorization { status in
            DispatchQueue.main.async {
                guard status == .authorized else { done(false); return }
                requestMic { granted in done(granted) }
            }
        }
    }

    private static func requestMic(_ done: @escaping (Bool) -> Void) {
        #if os(iOS)
        AVAudioSession.sharedInstance().requestRecordPermission { granted in
            DispatchQueue.main.async { done(granted) }
        }
        #else
        AVCaptureDevice.requestAccess(for: .audio) { granted in
            DispatchQueue.main.async { done(granted) }
        }
        #endif
    }

    private func configureSession() {
        #if os(iOS)
        let session = AVAudioSession.sharedInstance()
        try? session.setCategory(.playAndRecord, mode: .default, options: [.defaultToSpeaker, .allowBluetooth])
        try? session.setActive(true)
        #endif
    }

    func start() {
        want = true
        guard SFSpeechRecognizer.authorizationStatus() == .authorized else {
            JarvisListener.requestPermission { [weak self] ok in
                guard let self = self else { return }
                if ok && self.want {
                    self.startNow()
                } else if self.want {
                    self.want = false
                    self.onError?("Speech recognition permission is needed for voice commands, sir.")
                }
            }
            return
        }
        startNow()
    }

    private func startNow() {
        guard want, !running else { return }
        cancelRestart()
        do {
            configureSession()
            stopEngine()
            gen += 1
            let myGen = gen
            let req = SFSpeechAudioBufferRecognitionRequest()
            req.shouldReportPartialResults = true
            req.taskHint = .dictation
            if #available(iOS 16.0, macOS 13.0, *) {
                req.addsPunctuation = false
            }
            request = req
            let input = engine.inputNode
            let format = input.outputFormat(forBus: 0)
            if format.channelCount == 0 || format.sampleRate <= 0 {
                fail("The microphone is not available, sir.")
                return
            }
            input.removeTap(onBus: 0)
            input.installTap(onBus: 0, bufferSize: 1024, format: format) { [weak self] buffer, _ in
                req.append(buffer)
                self?.reportLevel(buffer)
            }
            engine.prepare()
            try engine.start()
            running = true
            task = recognizer?.recognitionTask(with: req) { [weak self] result, error in
                guard let self = self else { return }
                let text = result?.bestTranscription.formattedString ?? ""
                let isFinal = result?.isFinal ?? false
                DispatchQueue.main.async {
                    guard self.gen == myGen else { return }
                    if !text.isEmpty {
                        self.utterance.heard(text)
                        if !isFinal { self.onText?(text, false) }
                    }
                    if error != nil || isFinal {
                        self.utterance.finish()          // also saves a command cut off by an error
                        self.finished(myGen)
                    }
                }
            }
        } catch {
            fail("Voice input could not start: \(error.localizedDescription)")
        }
    }

    private func finished(_ myGen: Int) {
        guard myGen == gen else { return }
        gen += 1
        utterance.reset()
        stopEngine()
        if want { scheduleRestart(0.35) }
    }

    private func fail(_ message: String) {
        gen += 1
        stopEngine()
        if want {
            want = false
            onError?(message)
        }
    }

    private func scheduleRestart(_ delay: TimeInterval) {
        cancelRestart()
        let work = DispatchWorkItem { [weak self] in self?.startNow() }
        restartWork = work
        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: work)
    }

    private func cancelRestart() {
        restartWork?.cancel()
        restartWork = nil
    }

    private func stopEngine() {
        running = false
        if engine.isRunning { engine.stop() }
        engine.inputNode.removeTap(onBus: 0)
        request?.endAudio()
        task?.cancel()
        task = nil
        request = nil
    }

    func stop() {
        want = false
        gen += 1
        utterance.reset()
        cancelRestart()
        stopEngine()
    }

    /// Pause the microphone while JARVIS speaks so it never transcribes itself.
    func stopForSpeech() {
        gen += 1
        utterance.reset()
        cancelRestart()
        stopEngine()
    }

    func resumeAfterSpeech() {
        if want { scheduleRestart(0.4) }
    }

    private func reportLevel(_ buffer: AVAudioPCMBuffer) {
        guard let data = buffer.floatChannelData?[0] else { return }
        let n = Int(buffer.frameLength)
        if n == 0 { return }
        var sum: Float = 0
        for i in 0..<n {
            let v = data[i]
            sum += v * v
        }
        let rms = sqrt(sum / Float(n))
        let db = 20 * log10(rms + 0.00001)
        let level = max(0, min(1, (db + 45) / 45))
        DispatchQueue.main.async { [weak self] in self?.onLevel?(level) }
    }
}
