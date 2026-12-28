"""MetaTrader 5 bridge: status, quotes, orders and an autonomous XAUUSD trader.

Talks to a MetaTrader 5 terminal on this PC through the official MetaTrader5
Python package. Nothing here places an order unless:

* the user turned trading ON in settings (``trading.enabled``);
* a real (live) account also needs ``trading.allow_live``;
* algorithmic trading is enabled inside the MetaTrader 5 terminal;
* the ``trading.trade`` / ``trading.auto`` permission allows it.

Every market order needs a stop loss and a take profit. The auto-trader is a
simple trend-following rule (EMA fast/slow cross on closed bars, one position
at a time). It is not a promise of profit: test it on a demo account first.
"""
from __future__ import annotations

import threading
import time
from typing import Any

from ..core.events import ACTIVITY, NOTIFY, bus

TRADE_MODES = {0: "demo", 1: "contest", 2: "real"}
_mt5_module = None          # tests replace this with a fake module
_auto: "AutoTrader | None" = None
_auto_lock = threading.RLock()


def _mt5():
    global _mt5_module
    if _mt5_module is not None:
        return _mt5_module
    try:
        import MetaTrader5 as mt5  # type: ignore
    except Exception as exc:
        raise RuntimeError(
            "The MetaTrader5 Python package is not installed. Install it with: pip install MetaTrader5"
        ) from exc
    return mt5


def _connect():
    mt5 = _mt5()
    try:
        ok = mt5.initialize()
    except Exception as exc:
        raise RuntimeError(f"MetaTrader 5 could not start: {exc}") from exc
    if not ok:
        code, msg = mt5.last_error()
        raise RuntimeError(
            "MetaTrader 5 terminal is not running or cannot be reached. Start MetaTrader 5, log in, "
            "and turn on Tools -> Options -> Expert Advisors -> Allow algorithmic trading. "
            f"(error {code}: {msg})"
        )
    return mt5


def _setting(settings, key: str, default: Any) -> Any:
    if settings is None:
        return default
    try:
        value = settings.get(f"trading.{key}", default)
    except Exception:
        return default
    return default if value is None else value


def _symbol(settings, symbol: str = "") -> str:
    sym = str(symbol or "").strip() or str(_setting(settings, "symbol", "XAUUSD"))
    return sym.strip().upper()


def _preflight(settings) -> tuple[Any, str]:
    """Return (mt5, error). Enforces the JARVIS trading switches and the terminal switch."""
    if not bool(_setting(settings, "enabled", False)):
        return None, "Trading is OFF in JARVIS. Turn on Settings -> Trading first."
    try:
        mt5 = _connect()
        acct = mt5.account_info()
        term = mt5.terminal_info()
    except Exception as exc:
        return None, str(exc)
    if acct is None:
        return None, "MetaTrader 5 is running but no account is logged in."
    mode = TRADE_MODES.get(int(getattr(acct, "trade_mode", -1)), "unknown")
    if mode != "demo" and not bool(_setting(settings, "allow_live", False)):
        return None, f"Blocked: account {getattr(acct, 'login', '?')} is a {mode} account and live trading is OFF in JARVIS settings."
    if term is not None and not bool(getattr(term, "trade_allowed", False)):
        return None, ("Blocked: algorithmic trading is OFF in the MetaTrader 5 terminal "
                      "(Tools -> Options -> Expert Advisors -> Allow algorithmic trading).")
    return mt5, ""


# ---------------------------------------------------------------------------
# Read-only helpers
# ---------------------------------------------------------------------------
def status(settings=None) -> dict[str, Any]:
    try:
        mt5 = _connect()
        acct = mt5.account_info()
        term = mt5.terminal_info()
    except Exception as exc:
        return {"ok": False, "message": str(exc)}
    if acct is None:
        return {"ok": False, "message": "MetaTrader 5 is running but no account is logged in."}
    mode = TRADE_MODES.get(int(getattr(acct, "trade_mode", -1)), "unknown")
    algo = bool(getattr(term, "trade_allowed", False)) if term is not None else False
    enabled = bool(_setting(settings, "enabled", False))
    allow_live = bool(_setting(settings, "allow_live", False))
    balance = float(getattr(acct, "balance", 0.0) or 0.0)
    equity = float(getattr(acct, "equity", 0.0) or 0.0)
    message = (
        f"MetaTrader 5: account {getattr(acct, 'login', '?')} on {getattr(acct, 'server', '?')} ({mode}), "
        f"balance {balance:.2f} {getattr(acct, 'currency', '')}, equity {equity:.2f}. "
        f"Terminal algorithmic trading: {'ON' if algo else 'OFF'}. "
        f"JARVIS trading: {'ON' if enabled else 'OFF'}; live trading: {'allowed' if allow_live else 'blocked'}."
    )
    return {
        "ok": True, "message": message, "mode": mode, "demo": mode == "demo", "algo_trading": algo,
        "enabled": enabled, "allow_live": allow_live, "symbol": _symbol(settings),
        "account": {"login": getattr(acct, "login", None), "server": getattr(acct, "server", ""),
                    "currency": getattr(acct, "currency", ""), "balance": balance, "equity": equity,
                    "leverage": getattr(acct, "leverage", None)},
    }


def quote(settings=None, symbol: str = "") -> dict[str, Any]:
    sym = _symbol(settings, symbol)
    try:
        mt5 = _connect()
        info = mt5.symbol_info(sym)
        if info is None:
            return {"ok": False, "message": f"Symbol {sym} was not found in MetaTrader 5. Use the exact broker name, for example XAUUSD or XAUUSD.m."}
        if not getattr(info, "visible", True):
            mt5.symbol_select(sym, True)
        tick = mt5.symbol_info_tick(sym)
        if tick is None or not tick.ask or not tick.bid:
            return {"ok": False, "message": f"No live price for {sym} yet. Open Market Watch in MetaTrader 5 for this symbol."}
        bid, ask = float(tick.bid), float(tick.ask)
        digits = int(getattr(info, "digits", 2))
        spread = ask - bid
        return {"ok": True, "symbol": sym, "bid": bid, "ask": ask, "spread": spread, "digits": digits,
                "message": f"{sym}: bid {bid:.{digits}f}  ask {ask:.{digits}f}  spread {spread:.{digits}f}"}
    except Exception as exc:
        return {"ok": False, "message": str(exc)}


def positions(settings=None, symbol: str = "") -> dict[str, Any]:
    sym = (symbol or "").strip().upper()
    try:
        mt5 = _connect()
        rows = mt5.positions_get(symbol=sym) if sym else mt5.positions_get()
    except Exception as exc:
        return {"ok": False, "message": str(exc)}
    items: list[dict[str, Any]] = []
    total = 0.0
    for p in list(rows or []):
        profit = float(getattr(p, "profit", 0.0) or 0.0)
        total += profit
        items.append({
            "ticket": int(getattr(p, "ticket", 0)), "symbol": str(getattr(p, "symbol", "")),
            "side": "buy" if int(getattr(p, "type", 0)) == 0 else "sell",
            "volume": float(getattr(p, "volume", 0.0) or 0.0), "open": float(getattr(p, "price_open", 0.0) or 0.0),
            "sl": float(getattr(p, "sl", 0.0) or 0.0), "tp": float(getattr(p, "tp", 0.0) or 0.0),
            "profit": profit, "comment": str(getattr(p, "comment", "")),
        })
    if not items:
        return {"ok": True, "positions": [], "profit": 0.0,
                "message": "No open MetaTrader 5 positions" + (f" for {sym}." if sym else ".")}
    lines = [f"#{i['ticket']} {i['side'].upper()} {i['volume']} {i['symbol']} @ {i['open']}  SL {i['sl']}  TP {i['tp']}  profit {i['profit']:+.2f}" for i in items]
    lines.append(f"Floating profit: {total:+.2f}")
    return {"ok": True, "positions": items, "profit": total, "message": "\n".join(lines)}


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------
def _send_order(mt5, settings, info, tick, side: str, sym: str, volume: float = 0.0,
                sl_usd: float = 0.0, tp_usd: float = 0.0, comment: str = "JARVIS") -> dict[str, Any]:
    digits = int(getattr(info, "digits", 2))
    point = float(getattr(info, "point", 0.01) or 0.01)
    step = float(getattr(info, "volume_step", 0.01) or 0.01)
    vmin = float(getattr(info, "volume_min", 0.01) or 0.01)
    vmax = min(float(getattr(info, "volume_max", 100.0) or 100.0), float(_setting(settings, "max_lot", 0.10)))
    want = float(volume or 0.0) or float(_setting(settings, "lot", 0.01))
    want = max(vmin, min(vmax, want))
    lots = round(round(want / step) * step, 3)
    if lots < vmin:
        lots = vmin
    sl_d = float(sl_usd or 0.0) or float(_setting(settings, "sl_usd", 6.0))
    tp_d = float(tp_usd or 0.0) or float(_setting(settings, "tp_usd", 12.0))
    if sl_d <= 0 or tp_d <= 0:
        return {"ok": False, "message": "A stop loss and a take profit are required (sl_usd > 0 and tp_usd > 0)."}
    stops = float(int(getattr(info, "trade_stops_level", 0) or 0)) * point
    if stops and sl_d < stops:
        sl_d = stops + point
    if stops and tp_d < stops:
        tp_d = stops + point
    if side == "buy":
        price = float(tick.ask)
        sl, tp = price - sl_d, price + tp_d
        otype = getattr(mt5, "ORDER_TYPE_BUY", 0)
    else:
        price = float(tick.bid)
        sl, tp = price + sl_d, price - tp_d
        otype = getattr(mt5, "ORDER_TYPE_SELL", 1)
    filling_mode = int(getattr(info, "filling_mode", 0) or 0)
    if filling_mode & 2:
        filling = getattr(mt5, "ORDER_FILLING_IOC", 1)
    else:
        filling = getattr(mt5, "ORDER_FILLING_FOK", 0)
    request = {
        "action": getattr(mt5, "TRADE_ACTION_DEAL", 1),
        "symbol": sym,
        "volume": lots,
        "type": otype,
        "price": round(price, digits),
        "sl": round(sl, digits),
        "tp": round(tp, digits),
        "deviation": 20,
        "magic": int(_setting(settings, "magic", 777001)),
        "comment": str(comment)[:26],
        "type_time": getattr(mt5, "ORDER_TIME_GTC", 0),
        "type_filling": filling,
    }
    res = mt5.order_send(request)
    if res is None:
        code, msg = mt5.last_error()
        return {"ok": False, "message": f"MetaTrader 5 rejected the request (error {code}: {msg})."}
    retcode = int(getattr(res, "retcode", -1))
    ok = retcode == int(getattr(mt5, "TRADE_RETCODE_DONE", 10009))
    message = (f"{side.upper()} {lots} {sym} at {request['price']}  SL {request['sl']}  TP {request['tp']} -> "
               f"{'filled' if ok else 'rejected'} (retcode {retcode} {getattr(res, 'comment', '')})").strip()
    out: dict[str, Any] = {"ok": ok, "message": message, "ticket": int(getattr(res, "order", 0) or 0),
                           "price": float(getattr(res, "price", 0) or 0), "volume": lots,
                           "sl": request["sl"], "tp": request["tp"], "side": side, "symbol": sym}
    if not ok:
        out["retcode"] = retcode
    return out


def _market(mt5, settings, side: str, sym: str, volume: float = 0.0, sl_usd: float = 0.0,
            tp_usd: float = 0.0, comment: str = "JARVIS") -> dict[str, Any]:
    info = mt5.symbol_info(sym)
    if info is None:
        return {"ok": False, "message": f"Symbol {sym} was not found in MetaTrader 5."}
    try:
        if not getattr(info, "visible", True):
            mt5.symbol_select(sym, True)
    except Exception:
        pass
    tick = mt5.symbol_info_tick(sym)
    if tick is None or not tick.ask or not tick.bid:
        return {"ok": False, "message": f"No live price for {sym}."}
    return _send_order(mt5, settings, info, tick, side, sym, volume, sl_usd, tp_usd, comment)


def order(settings, permissions=None, side: str = "", symbol: str = "", volume: float = 0.0,
          sl_usd: float = 0.0, tp_usd: float = 0.0, comment: str = "JARVIS") -> dict[str, Any]:
    side = str(side).strip().lower()
    if side not in ("buy", "sell"):
        return {"ok": False, "message": "side must be buy or sell."}
    sym = _symbol(settings, symbol)
    if permissions is not None:
        permissions.check("trading.trade", f"{side.upper()} {sym}", f"volume={volume}, sl_usd={sl_usd}, tp_usd={tp_usd}")
    mt5, err = _preflight(settings)
    if err:
        return {"ok": False, "message": err}
    return _market(mt5, settings, side, sym, volume, sl_usd, tp_usd, comment)


def close_all(settings, permissions=None, symbol: str = "") -> dict[str, Any]:
    sym = (symbol or "").strip().upper()
    if permissions is not None:
        permissions.check("trading.trade", f"Close positions {sym or 'all'}", "")
    mt5, err = _preflight(settings)
    if err:
        return {"ok": False, "message": err}
    try:
        rows = list((mt5.positions_get(symbol=sym) if sym else mt5.positions_get()) or [])
    except Exception as exc:
        return {"ok": False, "message": str(exc)}
    if not rows:
        return {"ok": True, "message": "No open MetaTrader 5 positions to close.", "closed": 0, "failed": 0}
    closed = failed = 0
    lines: list[str] = []
    for p in rows:
        psym = str(getattr(p, "symbol", ""))
        info = mt5.symbol_info(psym)
        tick = mt5.symbol_info_tick(psym)
        if info is None or tick is None:
            failed += 1
            lines.append(f"#{getattr(p, 'ticket', '?')} {psym}: no price, not closed")
            continue
        digits = int(getattr(info, "digits", 2))
        is_buy = int(getattr(p, "type", 0)) == 0
        price = float(tick.bid) if is_buy else float(tick.ask)
        request = {
            "action": getattr(mt5, "TRADE_ACTION_DEAL", 1),
            "symbol": psym,
            "volume": float(getattr(p, "volume", 0.0) or 0.0),
            "type": getattr(mt5, "ORDER_TYPE_SELL", 1) if is_buy else getattr(mt5, "ORDER_TYPE_BUY", 0),
            "position": int(getattr(p, "ticket", 0)),
            "price": round(price, digits),
            "deviation": 30,
            "magic": int(_setting(settings, "magic", 777001)),
            "comment": "JARVIS close",
            "type_time": getattr(mt5, "ORDER_TIME_GTC", 0),
            "type_filling": getattr(mt5, "ORDER_FILLING_IOC", 1),
        }
        res = mt5.order_send(request)
        ok = res is not None and int(getattr(res, "retcode", -1)) == int(getattr(mt5, "TRADE_RETCODE_DONE", 10009))
        if ok:
            closed += 1
        else:
            failed += 1
        lines.append(f"#{getattr(p, 'ticket', '?')} {psym}: {'closed' if ok else 'failed (retcode ' + str(getattr(res, 'retcode', '?')) + ')'}")
    return {"ok": failed == 0, "closed": closed, "failed": failed,
            "message": f"Closed {closed} of {len(rows)} position(s).\n" + "\n".join(lines)}


# ---------------------------------------------------------------------------
# Autonomous trader
# ---------------------------------------------------------------------------
def ema(values: list[float], period: int) -> list[float]:
    if not values:
        return []
    k = 2.0 / (period + 1.0)
    out = [float(values[0])]
    for value in values[1:]:
        out.append(float(value) * k + out[-1] * (1.0 - k))
    return out


def cross_signal(closes: list[float], fast: int = 9, slow: int = 21) -> str:
    """Return 'buy', 'sell' or '' from the last two closed bars of an EMA fast/slow cross."""
    if len(closes) < slow + 2:
        return ""
    f = ema(closes, fast)
    s = ema(closes, slow)
    if f[-2] <= s[-2] and f[-1] > s[-1]:
        return "buy"
    if f[-2] >= s[-2] and f[-1] < s[-1]:
        return "sell"
    return ""


class AutoTrader:
    """Autonomous XAUUSD trader: EMA fast/slow cross on closed bars, one position at a time."""

    def __init__(self, settings, permissions=None):
        self.settings = settings
        self.permissions = permissions
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self.state: dict[str, Any] = {"running": False, "symbol": "", "timeframe": "", "last_signal": "",
                                      "trades": 0, "last_error": "", "started_at": 0.0, "last_bar": 0, "events": []}

    # -- helpers ------------------------------------------------------
    def _note(self, text: str) -> None:
        with self._lock:
            self.state["events"] = (self.state["events"] + [f"{time.strftime('%H:%M:%S')} {text}"])[-12:]
        try:
            bus.emit(ACTIVITY, f"Auto-trader: {text}")
        except Exception:
            pass

    def _fail(self, text: str) -> None:
        with self._lock:
            self.state["last_error"] = str(text)[:300]

    # -- public control ------------------------------------------------
    def start(self, symbol: str = "") -> dict[str, Any]:
        with self._lock:
            if self.state["running"]:
                return {"ok": True, "message": f"Auto-trader is already running on {self.state['symbol']} ({self.state['timeframe']})."}
        sym = _symbol(self.settings, symbol)
        if self.permissions is not None:
            self.permissions.check("trading.auto", f"Start autonomous trader on {sym}", "EMA cross, M5 bars")
        mt5, err = _preflight(self.settings)
        if err:
            return {"ok": False, "message": err}
        info = mt5.symbol_info(sym)
        if info is None:
            return {"ok": False, "message": f"Symbol {sym} was not found in MetaTrader 5."}
        tf_name = str(_setting(self.settings, "timeframe", "M5")).upper()
        tf = getattr(mt5, f"TIMEFRAME_{tf_name}", None)
        if tf is None:
            return {"ok": False, "message": f"Unknown timeframe {tf_name}. Use M1, M5, M15, M30, H1 or H4."}
        try:
            mt5.shutdown()
        except Exception:
            pass
        self._stop.clear()
        with self._lock:
            self.state.update({"running": True, "symbol": sym, "timeframe": tf_name, "last_error": "",
                               "started_at": time.time(), "last_bar": 0})
        self._thread = threading.Thread(target=self._loop, args=(sym, tf), name="jarvis-autotrader", daemon=True)
        self._thread.start()
        fast, slow = int(_setting(self.settings, "fast", 9)), int(_setting(self.settings, "slow", 21))
        lot = _setting(self.settings, "lot", 0.01)
        sl_usd, tp_usd = _setting(self.settings, "sl_usd", 6.0), _setting(self.settings, "tp_usd", 12.0)
        message = (f"Auto-trader started on {sym} {tf_name}: EMA {fast}/{slow} cross on closed bars, {lot} lot, "
                   f"SL ${sl_usd}, TP ${tp_usd}, one position at a time. It stops when you press stop or close JARVIS.")
        self._note(message)
        return {"ok": True, "message": message}

    def stop(self) -> dict[str, Any]:
        with self._lock:
            was = self.state["running"]
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=3)
        with self._lock:
            self.state["running"] = False
        if was:
            self._note("Auto-trader stopped.")
        return {"ok": True, "message": "Auto-trader stopped." if was else "Auto-trader was not running."}

    def status(self) -> dict[str, Any]:
        with self._lock:
            st = dict(self.state)
        st["events"] = list(self.state["events"])
        st["ok"] = True
        head = f"Auto-trader: {'RUNNING' if st['running'] else 'stopped'}" + (f" on {st['symbol']} {st['timeframe']}" if st["symbol"] else "")
        tail = f"Trades placed: {st['trades']}  Last signal: {st['last_signal'] or 'none'}" + (f"  Last error: {st['last_error']}" if st["last_error"] else "")
        st["message"] = head + "\n" + tail + ("\n" + "\n".join(st["events"][-3:]) if st["events"] else "")
        return st

    # -- worker ---------------------------------------------------------
    def _loop(self, sym: str, tf: int) -> None:
        fast = int(_setting(self.settings, "fast", 9))
        slow = int(_setting(self.settings, "slow", 21))
        poll = max(2.0, float(_setting(self.settings, "poll_seconds", 5.0)))
        max_spread = float(_setting(self.settings, "max_spread", 0.8))
        while not self._stop.is_set():
            try:
                mt5 = _connect()
            except Exception as exc:
                self._fail(str(exc))
                self._stop.wait(max(5.0, poll))
                continue
            try:
                while not self._stop.is_set():
                    try:
                        self._step(mt5, sym, tf, fast, slow, max_spread)
                    except Exception as exc:
                        self._fail(str(exc))
                    self._stop.wait(poll)
            finally:
                try:
                    mt5.shutdown()
                except Exception:
                    pass
        with self._lock:
            self.state["running"] = False

    def _step(self, mt5, sym: str, tf: int, fast: int, slow: int, max_spread: float) -> None:
        rates = mt5.copy_rates_from_pos(sym, tf, 0, max(slow * 3, 60))
        if rates is None or len(rates) < slow + 2:
            self._fail(f"Not enough price bars yet for {sym}.")
            return
        bars = list(rates)[:-1]          # drop the bar that is still forming
        last_bar = int(bars[-1]["time"])
        if last_bar == self.state["last_bar"]:
            return                       # same closed bar; wait for the next one
        info = mt5.symbol_info(sym)
        tick = mt5.symbol_info_tick(sym)
        if info is None or tick is None or not tick.ask or not tick.bid:
            self._fail(f"Symbol {sym} or its price is not available.")
            return
        spread = float(tick.ask) - float(tick.bid)
        if spread > max_spread:
            self._note(f"Spread {spread:.2f} is above the limit {max_spread:.2f}; waiting for the next bar.")
            return
        with self._lock:
            self.state["last_bar"] = last_bar
        signal = cross_signal([float(b["close"]) for b in bars], fast, slow)
        if not signal:
            return
        with self._lock:
            self.state["last_signal"] = f"{signal.upper()} @ {time.strftime('%H:%M:%S')}"
        self._note(f"Signal {signal.upper()} on {sym} at the close of the {time.strftime('%H:%M', time.localtime(last_bar))} bar.")
        if not bool(_setting(self.settings, "enabled", False)):
            self._fail("Trading was turned off in JARVIS; the auto-trader stopped.")
            self._stop.set()
            return
        acct = mt5.account_info()
        mode = TRADE_MODES.get(int(getattr(acct, "trade_mode", -1)), "unknown") if acct is not None else "unknown"
        if mode != "demo" and not bool(_setting(self.settings, "allow_live", False)):
            self._fail("Live trading is OFF in JARVIS; the auto-trader stopped.")
            self._stop.set()
            return
        magic = int(_setting(self.settings, "magic", 777001))
        open_rows = list(mt5.positions_get(symbol=sym) or [])
        if any(int(getattr(p, "magic", 0) or 0) in (0, magic) for p in open_rows):
            self._note(f"A position is already open on {sym}; one position at a time. Signal skipped.")
            return
        result = _send_order(mt5, self.settings, info, tick, signal, sym, 0.0, 0.0, 0.0, "JARVIS auto")
        if result.get("ok"):
            with self._lock:
                self.state["trades"] += 1
            self._note("Order placed: " + result["message"])
            try:
                bus.emit(NOTIFY, {"title": "JARVIS auto-trader", "message": result["message"]})
            except Exception:
                pass
        else:
            self._fail(result.get("message", "Order failed."))
            self._note("Order not placed: " + result.get("message", ""))


def get_autotrader(settings, permissions=None) -> AutoTrader:
    global _auto
    with _auto_lock:
        if _auto is None:
            _auto = AutoTrader(settings, permissions)
        else:
            _auto.settings = settings
            if permissions is not None:
                _auto.permissions = permissions
    return _auto
