"""Keyboard control via pyautogui with clipboard support for Unicode text."""
from __future__ import annotations

import time


def _pyautogui():
    try:
        import pyautogui
        pyautogui.FAILSAFE = True
        pyautogui.PAUSE = 0.05
        return pyautogui
    except Exception as exc:  # pragma: no cover
        raise RuntimeError(f"Keyboard control unavailable: {exc}") from exc


def type_text(text: str, interval: float = 0.01, permissions=None) -> dict:
    if permissions:
        permissions.check("mouse_keyboard", "Type text", text[:120])
    gui = _pyautogui()
    if text.isascii():
        gui.write(text, interval=interval)
    else:
        # Clipboard paste handles Unicode reliably.
        import pyperclip
        previous = ""
        try:
            previous = pyperclip.paste()
        except Exception:
            pass
        pyperclip.copy(text)
        gui.hotkey("ctrl", "v")
        time.sleep(0.2)
        try:
            pyperclip.copy(previous)
        except Exception:
            pass
    return {"ok": True, "message": f"Typed {len(text)} characters."}


def press(key: str, presses: int = 1, interval: float = 0.05, permissions=None) -> dict:
    if permissions:
        permissions.check("mouse_keyboard", f"Press key '{key}'", key)
    gui = _pyautogui()
    for _ in range(max(1, int(presses))):
        gui.press(key)
        time.sleep(interval)
    return {"ok": True, "message": f"Pressed '{key}' x{presses}."}


def hotkey(keys: list[str], permissions=None) -> dict:
    if permissions:
        permissions.check("mouse_keyboard", f"Press hotkey {'+'.join(keys)}", "+".join(keys))
    gui = _pyautogui()
    gui.hotkey(*keys)
    return {"ok": True, "message": f"Pressed {'+'.join(keys)}."}


def copy_selection(permissions=None) -> dict:
    gui = _pyautogui()
    if permissions:
        permissions.check("mouse_keyboard", "Copy selection", "ctrl+c")
    gui.hotkey("ctrl", "c")
    time.sleep(0.25)
    try:
        import pyperclip
        return {"ok": True, "text": pyperclip.paste(), "message": "Copied selection to clipboard."}
    except Exception as exc:
        return {"ok": False, "message": f"Copied, but could not read clipboard: {exc}"}


def paste_text(permissions=None) -> dict:
    gui = _pyautogui()
    if permissions:
        permissions.check("mouse_keyboard", "Paste", "ctrl+v")
    gui.hotkey("ctrl", "v")
    return {"ok": True, "message": "Pasted clipboard content."}


def set_clipboard(text: str) -> dict:
    try:
        import pyperclip
        pyperclip.copy(text)
        return {"ok": True, "message": f"Clipboard now holds {len(text)} characters."}
    except Exception as exc:
        return {"ok": False, "message": f"Clipboard unavailable: {exc}"}


def get_clipboard() -> dict:
    try:
        import pyperclip
        data = pyperclip.paste()
        return {"ok": True, "text": data, "message": f"Clipboard has {len(data)} characters."}
    except Exception as exc:
        return {"ok": False, "message": f"Clipboard unavailable: {exc}"}
