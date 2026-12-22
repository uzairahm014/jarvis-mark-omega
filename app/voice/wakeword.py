"""Wake word matching ("Hey JARVIS") with typo tolerance."""
from __future__ import annotations

import difflib
import re


class WakeWordMatcher:
    def __init__(self, wake_word: str = "jarvis"):
        self.wake_word = (wake_word or "jarvis").lower().strip()
        self.extra_sounds = {self.wake_word, "jervis", "jarvas", "javis", "travis", "service"} if self.wake_word == "jarvis" else {self.wake_word}

    @staticmethod
    def _clean(text: str) -> str:
        return re.sub(r"[^a-z0-9\s]", " ", (text or "").lower()).strip()

    def match(self, text: str) -> tuple[bool, str]:
        """Return (wake_detected, remaining_text)."""
        cleaned = self._clean(text)
        if not cleaned:
            return False, ""
        tokens = cleaned.split()
        for index, token in enumerate(tokens):
            if token in self.extra_sounds or difflib.SequenceMatcher(None, token, self.wake_word).ratio() >= 0.8:
                # If the previous token is "hey"/"ok"/"okay", also consume it.
                start = index + 1
                rest = " ".join(tokens[start:]).strip()
                if index == 0 and len(tokens) > 1 and tokens[1] in ("hey", "ok", "okay"):
                    rest = " ".join(tokens[2:]).strip()
                return True, rest
        return False, ""
