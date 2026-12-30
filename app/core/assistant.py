"""Conversational assistant: memory-aware, tool-calling, voice-aware."""
from __future__ import annotations

import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from ..ai.model_router import NoProviderError
from ..ai.prompts.system import ASSISTANT_PERSONA, TITLE_PROMPT, build_system_prompt
from ..ai.providers import ChatMessage, ProviderError
from ..core.events import ACTIVITY, ASSISTANT_DELTA, ASSISTANT_MESSAGE, STATE_CHANGED, USER_MESSAGE, bus
from . import everyday
from .tools import ToolRegistry, run_tool_loop


class Assistant:
    def __init__(self, settings, db, router, registry: ToolRegistry, memory, voice=None):
        self.settings = settings
        self.db = db
        self.router = router
        self.registry = registry
        self.memory = memory
        self.voice = voice
        self.tools_enabled = True
        self._cancel = threading.Event()
        self.last_user_text = ""
        self.conversation_id: int | None = None
        self.history: list[ChatMessage] = []
        self._lock = threading.RLock()
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="assistant")
        self._ensure_conversation()

    # -- conversations -----------------------------------------------
    def _ensure_conversation(self) -> None:
        convs = self.memory.conversations(limit=1)
        if convs:
            self.conversation_id = convs[0]["id"]
            self._load_history()
        else:
            self.new_conversation()

    def new_conversation(self) -> int:
        with self._lock:
            self.conversation_id = self.memory.create_conversation("New conversation")
            self.history = []
            bus.emit("conversation.changed", {"id": self.conversation_id})
            return self.conversation_id

    def switch_conversation(self, conversation_id: int) -> None:
        with self._lock:
            self.conversation_id = conversation_id
            self._load_history()
            bus.emit("conversation.changed", {"id": conversation_id})

    def _load_history(self) -> None:
        rows = self.memory.messages(self.conversation_id or 0, limit=40)
        self.history = [
            ChatMessage("user" if row["role"] == "user" else "assistant", row["content"])
            for row in rows if row["role"] in ("user", "assistant")
        ]

    def delete_conversation(self, conversation_id: int) -> None:
        self.memory.delete_conversation(conversation_id)
        if conversation_id == self.conversation_id:
            convs = self.memory.conversations(limit=1)
            if convs:
                self.switch_conversation(convs[0]["id"])
            else:
                self.new_conversation()
        bus.emit("conversation.changed", {"id": self.conversation_id, "deleted": conversation_id})

    # -- public API --------------------------------------------------
    def submit(self, text: str, source: str = "ui") -> None:
        self._executor.submit(self._safe_process, text, source)

    def chat_sync(self, text: str, source: str = "remote") -> str:
        return self._safe_process(text, source)

    def _safe_process(self, text: str, source: str) -> str:
        try:
            return self.process(text, source)
        except Exception as exc:
            traceback.print_exc()
            message = f"Something went wrong while handling that: {exc}"
            bus.emit(ASSISTANT_MESSAGE, {"role": "assistant", "content": message, "error": True})
            bus.emit(STATE_CHANGED, "idle")
            return message

    # -- core --------------------------------------------------------
    def _system_prompt(self, text: str, source: str) -> str:
        memories = []
        if self.settings.get("memory.enabled", True):
            try:
                memories = self.memory.relevant(text, int(self.settings.get("memory.max_context_memories", 8)))
            except Exception:
                memories = []
        context = f"The user is talking to you through: {source}. " + (
            "Keep replies short and spoken-friendly." if source in ("voice", "phone") else "The user can read longer answers."
        )
        try:
            status = self.router.status()
            if status.get("active"):
                context += f" Active model: {status['provider'] if 'provider' in status else status['active']}/{status['model']}."
        except Exception:
            pass
        return build_system_prompt(ASSISTANT_PERSONA, memories, context)

    def cancel(self) -> None:
        """Stop the current generation at the next safe point and stop speech."""
        self._cancel.set()
        if self.voice is not None:
            try:
                self.voice.stop_speaking()
            except Exception:
                pass

    def regenerate(self, source: str = "ui") -> str:
        """Re-run the last user request, replacing the previous answer."""
        text = self.last_user_text
        if not text:
            return ""
        with self._lock:
            if self.voice is not None:
                self.voice.set_busy(True)
            bus.emit(STATE_CHANGED, "thinking")
            # Drop the previous answer for this exchange from history and storage.
            if len(self.history) >= 2 and self.history[-1].role == "assistant" and self.history[-2].role == "user":
                self.history.pop()
            if self.conversation_id is not None:
                row = self.db.query_one("SELECT id FROM messages WHERE conversation_id=? AND role='assistant' ORDER BY id DESC LIMIT 1", (self.conversation_id,))
                if row:
                    self.db.execute("DELETE FROM messages WHERE id=?", (row["id"],))
            return self._generate(text, source, first_exchange=False)

    def process(self, text: str, source: str = "ui") -> str:
        text = (text or "").strip()
        if not text:
            return ""
        with self._lock:
            if self.voice is not None:
                self.voice.set_busy(True)
            bus.emit(STATE_CHANGED, "thinking")
            bus.emit(USER_MESSAGE, {"role": "user", "content": text, "source": source})
            if self.conversation_id is None:
                self._ensure_conversation()
            self.memory.add_message(self.conversation_id, "user", text, {"source": source})
            self.last_user_text = text
            first_exchange = not self.history
            self._cancel.clear()
            self.history.append(ChatMessage("user", text))
            clear = everyday.instant(text)
            if clear and clear[0] in self.registry.tools:
                return self._finish_instant(*clear, source)
            return self._generate(text, source, first_exchange)

    def _finish_instant(self, name: str, args: dict[str, Any], source: str) -> str:
        """Run a completely clear request straight away, without asking an AI."""
        result = self.registry.execute(name, args)
        final = str(result.get("spoken") or result.get("message") or "Done, sir.")
        self.history.append(ChatMessage("assistant", final))
        self.memory.add_message(self.conversation_id, "assistant", final, {"source": source, "instant": name})
        bus.emit(ASSISTANT_MESSAGE, {"role": "assistant", "content": final, "conversation_id": self.conversation_id})
        if self.voice is not None:
            self.voice.set_busy(False)
        if source != "voice" or self.voice is None or not self.voice.speak(final):
            bus.emit(STATE_CHANGED, "idle")
        return final

    def _generate(self, text: str, source: str, first_exchange: bool) -> str:
        with self._lock:
            system_prompt = self._system_prompt(text, source)
            trimmed = self.history[-24:]
            messages = [ChatMessage("system", system_prompt)] + trimmed
            final = ""
            activity = lambda message: bus.emit(ACTIVITY, message)
            try:
                if self.tools_enabled:
                    final, _full = run_tool_loop(
                        self.router, self.registry, "chat", messages,
                        max_iterations=int(self.settings.get("ai.max_tool_iterations", 8)),
                        activity=activity, tools_enabled=True, cancel_event=self._cancel,
                    )
                else:
                    # Plain streaming chat, no tools.
                    chunks: list[str] = []
                    for chunk in self.router.stream("chat", messages):
                        if self._cancel.is_set():
                            break
                        chunks.append(chunk)
                        bus.emit(ASSISTANT_DELTA, chunk)
                    final = "".join(chunks).strip()
            except NoProviderError as exc:
                final = ("I do not have an AI provider connected yet. Open Settings, then AI Providers, and add an API key "
                         "(for example OpenAI, Groq or OpenRouter), or start a local server such as Ollama. Details: " + str(exc))
            except ProviderError as exc:
                final = f"The AI provider returned an error: {exc}"
            except Exception as exc:
                final = f"I hit an error while working on that: {exc}"
            final = final.strip() or "I did not get a usable answer from the model. Please try again."
            self.history.append(ChatMessage("assistant", final))
            self.memory.add_message(self.conversation_id, "assistant", final, {"source": source})
            bus.emit(ASSISTANT_MESSAGE, {"role": "assistant", "content": final, "conversation_id": self.conversation_id})
            if first_exchange:
                self._auto_title(text)
            if self.voice is not None:
                self.voice.set_busy(False)
                spoke = False
                if source == "voice":
                    try:
                        spoke = self.voice.speak(final)
                    except Exception:
                        spoke = False
                if not spoke:
                    bus.emit(STATE_CHANGED, "idle")
            else:
                bus.emit(STATE_CHANGED, "idle")
            return final

    def _auto_title(self, first_user_text: str) -> None:
        title = first_user_text.strip()[:60]
        try:
            response = self.router.complete("fast", [ChatMessage("system", TITLE_PROMPT), ChatMessage("user", first_user_text)],
                                            temperature=0.2, max_tokens=24)
            candidate = response.content.strip().strip('"').strip("'").splitlines()[0][:60]
            if candidate:
                title = candidate
        except Exception:
            pass
        if self.conversation_id is not None:
            self.memory.rename_conversation(self.conversation_id, title)
            bus.emit("conversation.updated", {"id": self.conversation_id, "title": title})

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)
