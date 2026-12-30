import Foundation

/// Decides when the user has finished a sentence. Apple's live recognition keeps sending growing text and
/// only ends by itself after about a minute, so a command counts as finished once its text stops changing.
final class UtteranceEnd {
    private let quiet: TimeInterval
    private var text = ""
    private var work: DispatchWorkItem?
    var onEnd: ((String) -> Void)?

    init(quiet: TimeInterval = 1.3) { self.quiet = quiet }

    /// Live text. Repeats of the same text do not extend the wait.
    func heard(_ new: String) {
        guard !new.isEmpty, new != text else { return }
        text = new
        work?.cancel()
        let item = DispatchWorkItem { [weak self] in self?.finish() }
        work = item
        DispatchQueue.main.asyncAfter(deadline: .now() + quiet, execute: item)
    }

    /// Ends the sentence now. Does nothing when there is none, so each sentence is reported once.
    func finish() {
        let done = text
        reset()
        if !done.isEmpty { onEnd?(done) }
    }

    func reset() {
        work?.cancel()
        work = nil
        text = ""
    }
}
