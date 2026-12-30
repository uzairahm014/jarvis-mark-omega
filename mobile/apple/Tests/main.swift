import Foundation

// Plays live recognition text the way Apple sends it and checks that every command ends exactly once.
var ended: [(String, Double)] = []
let start = Date()
let end = UtteranceEnd(quiet: 0.4)
end.onEnd = { ended.append(($0, Date().timeIntervalSince(start))) }
func at(_ t: Double, _ f: @escaping () -> Void) { DispatchQueue.main.asyncAfter(deadline: .now() + t, execute: f) }
at(0.0) { end.heard("Hey") }
at(0.2) { end.heard("Hey Jarvis") }
at(0.5) { end.heard("Hey Jarvis what time") }
at(0.7) { end.heard("Hey Jarvis what time is it") }
at(0.9) { end.heard("Hey Jarvis what time is it") }     // Apple repeats itself: must not delay the end
at(2.0) { end.heard("Hey Jarvis stop"); end.finish(); end.finish() }   // the system ended it: once only
at(2.2) { end.heard("half a sen"); end.reset() }        // JARVIS starts talking: forget it
at(3.2) {
    precondition(ended.map { $0.0 } == ["Hey Jarvis what time is it", "Hey Jarvis stop"], "\(ended)")
    precondition(ended[0].1 > 1.0 && ended[0].1 < 1.6, "\(ended)")
    print("Speech ending works: \(ended.map { $0.0 })")
    exit(0)
}
RunLoop.main.run()
