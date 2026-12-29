import AVFoundation
import Foundation
import Vision
import CoreMedia
import QuartzCore

/// Native camera on iPhone, iPad and Mac for two jobs:
///  - scanQr:    reads the QR code shown in JARVIS on the PC (back camera)
///  - gestures:  Vision hand pose on the front camera, classified into open_palm, fist, pinch,
///               point, thumb_up, thumb_down, swipe_left and swipe_right, plus the hand position.
final class JarvisCamera: NSObject, AVCaptureVideoDataOutputSampleBufferDelegate {
    enum Mode { case off, scanQr, gestures }

    private let session = AVCaptureSession()
    private let sessionQueue = DispatchQueue(label: "jarvis.camera.session")
    private let framesQueue = DispatchQueue(label: "jarvis.camera.frames")
    private var mode: Mode = .off
    private var frames = 0
    private var lastGestureAt: TimeInterval = 0
    private var lastGesture = ""
    private var swipeStartX: CGFloat = -1
    private var swipeAt: TimeInterval = 0
    private var lastHandAt: TimeInterval = 0
    private var handVisible = false

    var onQr: ((String) -> Void)?
    var onGesture: ((String) -> Void)?
    var onHand: ((CGFloat, CGFloat) -> Void)?
    var onHandLost: (() -> Void)?
    var onError: ((String) -> Void)?

    static var hasCamera: Bool { AVCaptureDevice.default(for: .video) != nil }

    func start(mode: Mode, front: Bool, completion: @escaping (Bool, String?) -> Void) {
        let auth = AVCaptureDevice.authorizationStatus(for: .video)
        if auth == .authorized {
            configure(mode: mode, front: front, completion: completion)
            return
        }
        if auth == .notDetermined {
            AVCaptureDevice.requestAccess(for: .video) { [weak self] granted in
                DispatchQueue.main.async {
                    if granted {
                        self?.configure(mode: mode, front: front, completion: completion)
                    } else {
                        completion(false, "Camera permission is needed for hand gestures and QR codes, sir.")
                    }
                }
            }
            return
        }
        completion(false, "Camera permission is needed, sir. Turn it on in Settings.")
    }

    private func configure(mode: Mode, front: Bool, completion: @escaping (Bool, String?) -> Void) {
        sessionQueue.async { [weak self] in
            guard let self = self else { return }
            if self.session.isRunning { self.session.stopRunning() }
            self.session.beginConfiguration()
            for input in self.session.inputs { self.session.removeInput(input) }
            for output in self.session.outputs { self.session.removeOutput(output) }
            let wanted: AVCaptureDevice.Position = front ? .front : .back
            let device = AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: wanted)
                ?? AVCaptureDevice.default(for: .video)
            guard let cam = device else {
                self.session.commitConfiguration()
                DispatchQueue.main.async { completion(false, "This device has no camera, sir.") }
                return
            }
            do {
                let input = try AVCaptureDeviceInput(device: cam)
                guard self.session.canAddInput(input) else {
                    throw NSError(domain: "jarvis", code: 1, userInfo: [NSLocalizedDescriptionKey: "Camera input was refused."])
                }
                self.session.addInput(input)
                self.session.sessionPreset = .medium
                let output = AVCaptureVideoDataOutput()
                output.alwaysDiscardsLateVideoFrames = true
                output.setSampleBufferDelegate(self, queue: self.framesQueue)
                guard self.session.canAddOutput(output) else {
                    throw NSError(domain: "jarvis", code: 2, userInfo: [NSLocalizedDescriptionKey: "Camera output was refused."])
                }
                self.session.addOutput(output)
                #if os(iOS)
                if let connection = output.connection(with: .video) {
                    if connection.isVideoOrientationSupported { connection.videoOrientation = .portrait }
                    if front && connection.isVideoMirroringSupported {
                        connection.automaticallyAdjustsVideoMirroring = false
                        connection.isVideoMirrored = true
                    }
                }
                #endif
                self.session.commitConfiguration()
                self.session.startRunning()
                self.lastGesture = ""
                self.lastGestureAt = 0
                self.swipeStartX = -1
                self.handVisible = false
                self.frames = 0
                self.mode = mode
                DispatchQueue.main.async { completion(true, nil) }
            } catch {
                self.session.commitConfiguration()
                DispatchQueue.main.async { completion(false, "Camera could not start: \(error.localizedDescription)") }
            }
        }
    }

    func stop() {
        sessionQueue.async { [weak self] in
            guard let self = self else { return }
            self.mode = .off
            if self.session.isRunning { self.session.stopRunning() }
            self.handVisible = false
        }
    }

    func captureOutput(_ output: AVCaptureOutput, didOutput sampleBuffer: CMSampleBuffer, from connection: AVCaptureConnection) {
        let current = mode
        if current == .off { return }
        guard let pixelBuffer = CMSampleBufferGetImageBuffer(sampleBuffer) else { return }
        frames += 1
        if current == .scanQr {
            if frames % 8 != 0 { return }
            let request = VNDetectBarcodesRequest()
            request.symbologies = [.qr]
            let handler = VNImageRequestHandler(cvPixelBuffer: pixelBuffer, orientation: .up, options: [:])
            try? handler.perform([request])
            if let payload = request.results?.compactMap({ $0.payloadStringValue }).first(where: { !$0.isEmpty }) {
                mode = .off
                sessionQueue.async { [weak self] in
                    if self?.session.isRunning == true { self?.session.stopRunning() }
                }
                onQr?(payload)
            }
            return
        }
        // hand gestures: about 15 frames per second is enough
        if frames % 2 != 0 { return }
        let request = VNDetectHumanHandPoseRequest()
        request.maximumHandCount = 1
        let handler = VNImageRequestHandler(cvPixelBuffer: pixelBuffer, orientation: .up, options: [:])
        try? handler.perform([request])
        guard let observation = request.results?.first else {
            handLostIfNeeded()
            return
        }
        analyze(observation)
    }

    private func handLostIfNeeded() {
        let now = CACurrentMediaTime()
        if handVisible && now - lastHandAt > 0.22 {
            handVisible = false
            lastGesture = ""
            swipeStartX = -1
            onHandLost?()
        }
    }

    private static func dist(_ a: CGPoint, _ b: CGPoint) -> CGFloat {
        hypot(a.x - b.x, a.y - b.y)
    }

    private func analyze(_ observation: VNHumanHandPoseObservation) {
        guard let points = try? observation.recognizedPoints(.all) else {
            handLostIfNeeded()
            return
        }
        func pt(_ name: VNHumanHandPoseObservation.JointName) -> CGPoint? {
            guard let p = points[name], p.confidence > 0.25 else { return nil }
            return p.location
        }
        guard let wrist = pt(.wrist), let thumbBase = pt(.thumbMP), let thumbTip = pt(.thumbTip),
              let indexMcp = pt(.indexMCP), let indexPip = pt(.indexPIP), let indexTip = pt(.indexTip),
              let middleMcp = pt(.middleMCP), let middlePip = pt(.middlePIP), let middleTip = pt(.middleTip),
              let ringPip = pt(.ringPIP), let ringTip = pt(.ringTip),
              let littleMcp = pt(.littleMCP), let littlePip = pt(.littlePIP), let littleTip = pt(.littleTip) else {
            handLostIfNeeded()
            return
        }
        let d = JarvisCamera.dist
        let palm = max(0.03, d(wrist, middleMcp))
        let index = d(indexTip, wrist) > d(indexPip, wrist) * 1.12
        let middle = d(middleTip, wrist) > d(middlePip, wrist) * 1.12
        let ring = d(ringTip, wrist) > d(ringPip, wrist) * 1.12
        let little = d(littleTip, wrist) > d(littlePip, wrist) * 1.12
        let count = (index ? 1 : 0) + (middle ? 1 : 0) + (ring ? 1 : 0) + (little ? 1 : 0)
        let thumbOut = d(thumbTip, indexMcp) > palm * 0.95
        let pinch = d(thumbTip, indexTip) < palm * 0.34 && d(indexTip, indexMcp) > palm * 0.85

        var gesture = ""
        if count == 0 {
            if thumbOut && d(thumbTip, thumbBase) > palm * 0.9 {
                // Vision's y grows upward: a thumb tip above its base is a thumbs up.
                gesture = thumbTip.y > thumbBase.y ? "thumb_up" : "thumb_down"
            } else {
                gesture = "fist"
            }
        } else if pinch {
            gesture = "pinch"
        } else if count >= 4 {
            gesture = "open_palm"
        } else if index && !middle && !ring && !little {
            gesture = "point"
        }

        let now = CACurrentMediaTime()
        let hx = (indexMcp.x + littleMcp.x) * 0.5
        let hy = (wrist.y + middleMcp.y) * 0.5
        handVisible = true
        if now - lastHandAt > 0.1 {
            lastHandAt = now
            // Flip y so (0,0) is the top-left corner of the screen, like the page expects.
            onHand?(max(0, min(1, hx)), max(0, min(1, 1 - hy)))
        }

        if gesture == "open_palm" {
            if swipeStartX < 0 {
                swipeStartX = hx
                swipeAt = now
            } else if now - swipeAt > 0.07 {
                let dx = hx - swipeStartX
                if abs(dx) > 0.20 && now - swipeAt < 0.52 && now - lastGestureAt > 0.5 {
                    lastGestureAt = now
                    lastGesture = ""
                    swipeStartX = -1
                    onGesture?(dx > 0 ? "swipe_right" : "swipe_left")
                    return
                }
                if now - swipeAt > 0.45 {
                    swipeStartX = hx
                    swipeAt = now
                }
            }
        } else {
            swipeStartX = -1
        }

        if !gesture.isEmpty {
            let changed = gesture != lastGesture
            if changed || now - lastGestureAt > 1.4 {
                lastGesture = gesture
                lastGestureAt = now
                onGesture?(gesture)
            }
        }
    }
}
