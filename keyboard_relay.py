# -*- coding: utf-8 -*-
"""Keyboard Simulation - cross-platform keyboard relay tool."""

from __future__ import annotations

import json
import math
import os
import platform
import queue
import random
import re
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import List, Optional, Sequence, Tuple

APP_NAME = "Keyboard Simulation"
APP_VERSION = "1.2.0"
CONFIG_DIR = Path.home() / ".keyboard_simulation"
CONFIG_PATH = CONFIG_DIR / "config.json"
HISTORY_PATH = CONFIG_DIR / "history.json"
MAX_HISTORY = 20
MAX_CONTENT_LENGTH = 200_000

DEFAULT_SETTINGS = {
    "delay": 3.0, "interval": 15.0, "newline_mode": "enter", "tab_mode": "unicode",
    "program_mode": False, "humanize": False, "jitter": 20.0, "slow_start": True,
    "save_history": False, "scene": "默认", "segment_confirm": False, "segment_size": 500,
    "history_days": 7, "font_size": 12, "wrap_text": True, "schema_version": 2,
}

KEY_ENTER = "enter"
KEY_TAB = "tab"
KEY_CLEAR_AUTO_INDENT = "clear_auto_indent"

Action = Tuple[str, str]

SCENE_PRESETS = {
    "默认": {
        "delay": "3",
        "interval": "15",
        "newline_mode": "enter",
        "tab_mode": "unicode",
        "program_mode": False,
        "humanize": False,
        "jitter": "20",
        "slow_start": True,
    },
    "表单/考试": {
        "delay": "3",
        "interval": "25",
        "newline_mode": "enter",
        "tab_mode": "unicode",
        "program_mode": False,
        "humanize": True,
        "jitter": "30",
        "slow_start": True,
    },
    "代码/IDE": {
        "delay": "3",
        "interval": "15",
        "newline_mode": "enter",
        "tab_mode": "unicode",
        "program_mode": True,
        "humanize": False,
        "jitter": "10",
        "slow_start": True,
    },
    "长文稳定": {
        "delay": "3",
        "interval": "20",
        "newline_mode": "enter",
        "tab_mode": "unicode",
        "program_mode": False,
        "humanize": False,
        "jitter": "15",
        "slow_start": True,
    },
}


def ensure_config_dir() -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)


def load_json(path: Path, default):
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return default


def save_json(path: Path, data) -> None:
    """Replace atomically, including when callers use a non-default directory."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    finally:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass


def validate_settings(data: dict) -> dict:
    """Validate the actual sending values; never silently clamp malformed input."""
    if not isinstance(data, dict):
        raise ValueError("参数必须是对象。")
    result = dict(DEFAULT_SETTINGS)
    result.update({key: value for key, value in data.items() if key in result})
    numeric = {
        "delay": ("切换等待", 1, 60), "interval": ("动作间隔", 1, 1000),
        "jitter": ("随机幅度", 0, 80), "segment_size": ("每段动作", 100, 5000),
        "history_days": ("历史保留天数", 1, 30), "font_size": ("正文字号", 10, 24),
    }
    for key, (label, lower, upper) in numeric.items():
        value = result[key]
        try:
            if isinstance(value, bool):
                raise ValueError
            number = float(value)
        except (ValueError, TypeError, OverflowError) as exc:
            raise ValueError(f"{label} ({key}) 必须是 {lower}–{upper} 范围内的数字。") from exc
        if not math.isfinite(number) or not lower <= number <= upper:
            raise ValueError(f"{label} ({key}) 必须是 {lower}–{upper} 范围内的有限数字。")
        if key in ("segment_size", "history_days", "font_size"):
            if not number.is_integer():
                raise ValueError(f"{label} ({key}) 必须是整数。")
            number = int(number)
        result[key] = number
    for key in ("program_mode", "humanize", "slow_start", "save_history", "segment_confirm", "wrap_text"):
        if not isinstance(result[key], bool):
            raise ValueError(f"{key} 必须是布尔值。")
    for key, modes in (("newline_mode", ("enter", "unicode")), ("tab_mode", ("unicode", "key"))):
        if result[key] not in modes:
            raise ValueError(f"{key} 不是支持的选项。")
    if not isinstance(result["scene"], str) or result["scene"] not in SCENE_PRESETS:
        result["scene"] = "默认"
    result["schema_version"] = 2
    return result


def sanitize_history(items, *, now=None, retention_days=7) -> list:
    """Drop malformed, oversized, expired, and implausibly future-dated entries."""
    now = time.time() if now is None else float(now)
    if not isinstance(items, list):
        return []
    kept, seen = [], set()
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("content"), str):
            continue
        content = item["content"]
        if not content or len(content) > MAX_CONTENT_LENGTH or content in seen:
            continue
        try:
            stamp = item.get("timestamp")
            if stamp is None:
                stamp = time.mktime(time.strptime(item.get("time", ""), "%Y-%m-%d %H:%M:%S"))
            stamp = float(stamp)
            if not math.isfinite(stamp) or stamp < now - retention_days * 86400 or stamp > now + 300:
                continue
        except (ValueError, TypeError, OverflowError):
            continue
        kept.append({"timestamp": stamp, "time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stamp)),
                     "preview": content[:80].replace("\n", " "), "content": content})
        seen.add(content)
    kept.sort(key=lambda item: item["timestamp"], reverse=True)
    return kept[:MAX_HISTORY]


def normalize_newlines(content: str) -> str:
    return content.replace("\r\n", "\n").replace("\r", "\n")


def clean_text(content: str, *, normalize=True, remove_invisible=False, trim_trailing=False) -> str:
    """Lossy changes are opt-in; joining controls remain meaningful text."""
    text = normalize_newlines(content) if normalize else content
    if remove_invisible:
        # Never remove U+200C/U+200D/U+2060: scripts, emoji, and line breaking use them.
        text = re.sub(r"[\u200b\ufeff]", "", text)
    if trim_trailing:
        text = re.sub(r"[ \t]+(?=\r?\n|\r|$)", "", text)
    return text


def iter_plain_output_actions(content: str, newline_mode: str, tab_mode: str):
    for ch in normalize_newlines(content):
        if ch == "\n" and newline_mode == "enter":
            yield ("key", KEY_ENTER)
        elif ch == "\t" and tab_mode == "key":
            yield ("key", KEY_TAB)
        else:
            yield ("char", ch)


def emit_text_actions(text: str, tab_mode: str):
    for ch in text:
        if ch == "\t" and tab_mode == "key":
            yield ("key", KEY_TAB)
        else:
            yield ("char", ch)


def iter_program_output_actions(content: str, tab_mode: str):
    lines = normalize_newlines(content).split("\n")
    if not lines:
        return
    yield from emit_text_actions(lines[0], tab_mode)
    for index in range(1, len(lines)):
        yield ("key", KEY_ENTER)
        yield ("key", KEY_CLEAR_AUTO_INDENT)
        yield from emit_text_actions(lines[index], tab_mode)


def iter_output_actions(content: str, newline_mode: str, tab_mode: str, program_mode: bool) -> List[Action]:
    if program_mode and newline_mode == "enter":
        return list(iter_program_output_actions(content, tab_mode))
    return list(iter_plain_output_actions(content, newline_mode, tab_mode))


def estimate_duration_seconds(
    action_count: int,
    delay: float,
    interval_ms: float,
    humanize: bool,
    jitter_percent: float,
    slow_start: bool,
) -> float:
    delay = max(0.0, delay)
    if action_count <= 0:
        return delay
    base = max(0.0, interval_ms) / 1000.0
    # Symmetric uniform jitter has zero mean. Match the runner's actual warm-up.
    total = delay + action_count * base
    if slow_start and action_count > 0:
        total += base * sum(1.2 - index * 0.12 for index in range(min(8, action_count)))
        total += base * min(8, max(0, action_count - 8)) * 0.3
    return total


def format_duration(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    if seconds < 60:
        return f"{seconds}s"
    minutes, sec = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m{sec:02d}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h{minutes:02d}m"

class KeyboardBackend:
    name = "unknown"
    supports_focus = False

    def send_char(self, ch: str) -> None:
        raise NotImplementedError

    def send_key(self, key_name: str) -> None:
        raise NotImplementedError

    def stop_is_down(self) -> bool:
        return False

    def pause_is_down(self) -> bool:
        return False

    def focus_token(self):
        return None

    def is_own_window(self, token) -> bool:
        return False

    def modifiers_down(self) -> bool:
        return False

    def clear_hotkey_state(self) -> None:
        pass

    def close(self) -> None:
        pass


class WindowsKeyboardBackend(KeyboardBackend):
    name = "Windows SendInput"
    supports_focus = True

    def __init__(self) -> None:
        import ctypes

        self.ctypes = ctypes
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.INPUT_KEYBOARD = 1
        self.KEYEVENTF_KEYUP = 0x0002
        self.KEYEVENTF_UNICODE = 0x0004
        self.VK_ESCAPE = 0x1B
        self.VK_F8 = 0x77
        self.VK_RETURN = 0x0D
        self.VK_TAB = 0x09
        self.VK_SHIFT = 0x10
        self.VK_HOME = 0x24
        self.VK_DELETE = 0x2E
        self.ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong
        backend = self

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = (
                ("wVk", ctypes.c_ushort),
                ("wScan", ctypes.c_ushort),
                ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong),
                ("dwExtraInfo", backend.ULONG_PTR),
            )

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = (
                ("dx", ctypes.c_long),
                ("dy", ctypes.c_long),
                ("mouseData", ctypes.c_ulong),
                ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong),
                ("dwExtraInfo", backend.ULONG_PTR),
            )

        class HARDWAREINPUT(ctypes.Structure):
            _fields_ = (
                ("uMsg", ctypes.c_ulong),
                ("wParamL", ctypes.c_ushort),
                ("wParamH", ctypes.c_ushort),
            )

        class INPUT_UNION(ctypes.Union):
            _fields_ = (
                ("ki", KEYBDINPUT),
                ("mi", MOUSEINPUT),
                ("hi", HARDWAREINPUT),
            )

        class INPUT(ctypes.Structure):
            _fields_ = (("type", ctypes.c_ulong), ("union", INPUT_UNION))

        self.KEYBDINPUT = KEYBDINPUT
        self.INPUT_UNION = INPUT_UNION
        self.INPUT = INPUT
        self._pause_was_down = False
        self.user32.GetForegroundWindow.restype = ctypes.c_void_p
        self.user32.GetWindowThreadProcessId.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong))
        self.user32.GetWindowThreadProcessId.restype = ctypes.c_ulong
        self.user32.SendInput.argtypes = (ctypes.c_uint, ctypes.POINTER(INPUT), ctypes.c_int)
        self.user32.SendInput.restype = ctypes.c_uint

        class RECT(ctypes.Structure):
            _fields_ = [(name, ctypes.c_long) for name in ("left", "top", "right", "bottom")]

        class GUITHREADINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_ulong), ("flags", ctypes.c_ulong)] + [
                (name, ctypes.c_void_p) for name in
                ("hwndActive", "hwndFocus", "hwndCapture", "hwndMenuOwner", "hwndMoveSize", "hwndCaret")
            ] + [("rcCaret", RECT)]

        self.GUITHREADINFO = GUITHREADINFO
        self.user32.GetGUIThreadInfo.argtypes = (ctypes.c_ulong, ctypes.POINTER(GUITHREADINFO))
        self.user32.GetGUIThreadInfo.restype = ctypes.c_int

    def _keyboard_input(self, vk: int = 0, scan: int = 0, flags: int = 0):
        return self.INPUT(
            type=self.INPUT_KEYBOARD,
            union=self.INPUT_UNION(ki=self.KEYBDINPUT(vk, scan, flags, 0, 0)),
        )

    def _send_input(self, *inputs) -> None:
        array_type = self.INPUT * len(inputs)
        sent = self.user32.SendInput(len(inputs), array_type(*inputs), self.ctypes.sizeof(self.INPUT))
        if sent != len(inputs):
            # Release only unmatched key-down events from our accepted prefix.
            held = {}
            for event in inputs[:sent]:
                key = (event.union.ki.wVk, event.union.ki.wScan, event.union.ki.dwFlags & self.KEYEVENTF_UNICODE)
                if event.union.ki.dwFlags & self.KEYEVENTF_KEYUP:
                    held.pop(key, None)
                else:
                    held[key] = key
            releases = [self._keyboard_input(vk=vk, scan=scan, flags=flags | self.KEYEVENTF_KEYUP)
                        for vk, scan, flags in held]
            if releases:
                self.user32.SendInput(len(releases), (self.INPUT * len(releases))(*releases), self.ctypes.sizeof(self.INPUT))
            code = self.ctypes.get_last_error()
            raise RuntimeError(f"系统接受了 {sent}/{len(inputs)} 个输入事件（错误码 {code}）；该动作可能部分发送，未自动重试。")

    def _send_vk(self, vk: int) -> None:
        self._send_input(self._keyboard_input(vk=vk), self._keyboard_input(vk=vk, flags=self.KEYEVENTF_KEYUP))

    def _send_shift_home_delete(self) -> None:
        self._send_input(
            self._keyboard_input(vk=self.VK_SHIFT),
            self._keyboard_input(vk=self.VK_HOME),
            self._keyboard_input(vk=self.VK_HOME, flags=self.KEYEVENTF_KEYUP),
            self._keyboard_input(vk=self.VK_SHIFT, flags=self.KEYEVENTF_KEYUP),
        )
        self._send_vk(self.VK_DELETE)

    def _send_utf16_unit(self, unit: int) -> None:
        self._send_input(
            self._keyboard_input(scan=unit, flags=self.KEYEVENTF_UNICODE),
            self._keyboard_input(scan=unit, flags=self.KEYEVENTF_UNICODE | self.KEYEVENTF_KEYUP),
        )

    def send_char(self, ch: str) -> None:
        encoded = ch.encode("utf-16-le", errors="surrogatepass")
        events = []
        for index in range(0, len(encoded), 2):
            unit = int.from_bytes(encoded[index:index + 2], "little")
            events.extend((self._keyboard_input(scan=unit, flags=self.KEYEVENTF_UNICODE),
                           self._keyboard_input(scan=unit, flags=self.KEYEVENTF_UNICODE | self.KEYEVENTF_KEYUP)))
        if events:
            self._send_input(*events)

    def send_key(self, key_name: str) -> None:
        if key_name == KEY_ENTER:
            self._send_vk(self.VK_RETURN)
        elif key_name == KEY_TAB:
            self._send_vk(self.VK_TAB)
        elif key_name == KEY_CLEAR_AUTO_INDENT:
            self._send_shift_home_delete()
        else:
            raise ValueError(f"Unsupported key action: {key_name}")

    def _key_down(self, vk: int) -> bool:
        return bool(self.user32.GetAsyncKeyState(vk) & 0x8000)

    def stop_is_down(self) -> bool:
        return self._key_down(self.VK_ESCAPE)

    def pause_is_down(self) -> bool:
        down = self._key_down(self.VK_F8)
        edge = down and not self._pause_was_down
        self._pause_was_down = down
        return edge

    def focus_token(self):
        hwnd = self.user32.GetForegroundWindow()
        if not hwnd:
            return None
        thread = self.user32.GetWindowThreadProcessId(hwnd, None)
        info = self.GUITHREADINFO()
        info.cbSize = self.ctypes.sizeof(info)
        child = info.hwndFocus if self.user32.GetGUIThreadInfo(thread, self.ctypes.byref(info)) else None
        return (hwnd, child)

    def is_own_window(self, token) -> bool:
        if token is None:
            return False
        hwnd = token[0] if isinstance(token, tuple) else token
        pid = self.ctypes.c_ulong()
        self.user32.GetWindowThreadProcessId(hwnd, self.ctypes.byref(pid))
        return pid.value == os.getpid()

    def modifiers_down(self) -> bool:
        return any(self._key_down(vk) for vk in (0x10, 0x11, 0x12, 0x5B, 0x5C, 0x01, 0x02))

    def clear_hotkey_state(self) -> None:
        self._pause_was_down = self._key_down(self.VK_F8)


class PynputKeyboardBackend(KeyboardBackend):
    def __init__(self) -> None:
        try:
            from pynput import keyboard
        except ImportError as exc:
            raise RuntimeError("macOS/Linux 需要先安装 pynput：python3 -m pip install pynput") from exc

        self.keyboard = keyboard
        self.controller = keyboard.Controller()
        self.name = f"{platform.system()} pynput"
        self._stop_flag = False
        self._pause_edge = False
        self._held = set()
        self._hotkey_lock = threading.Lock()
        self._listener = keyboard.Listener(on_press=self._on_press, on_release=self._on_release)
        self._listener.daemon = True
        self._listener.start()

    def _on_press(self, key) -> None:
        with self._hotkey_lock:
            if key in self._held:
                return
            self._held.add(key)
            if key == self.keyboard.Key.esc:
                self._stop_flag = True
            elif key == self.keyboard.Key.f8:
                self._pause_edge = True

    def _on_release(self, key) -> None:
        with self._hotkey_lock:
            self._held.discard(key)

    def send_char(self, ch: str) -> None:
        self.controller.type(ch)

    def send_key(self, key_name: str) -> None:
        key = self.keyboard.Key
        if key_name == KEY_ENTER:
            self.controller.press(key.enter)
            self.controller.release(key.enter)
        elif key_name == KEY_TAB:
            self.controller.press(key.tab)
            self.controller.release(key.tab)
        elif key_name == KEY_CLEAR_AUTO_INDENT:
            self._clear_auto_indent()
        else:
            raise ValueError(f"Unsupported key action: {key_name}")

    def _clear_auto_indent(self) -> None:
        key = self.keyboard.Key
        system = platform.system()
        if system == "Darwin":
            with self.controller.pressed(key.shift):
                with self.controller.pressed(key.cmd):
                    self.controller.press(key.left)
                    self.controller.release(key.left)
        else:
            with self.controller.pressed(key.shift):
                self.controller.press(key.home)
                self.controller.release(key.home)
        self.controller.press(key.delete)
        self.controller.release(key.delete)

    def stop_is_down(self) -> bool:
        with self._hotkey_lock:
            result = self._stop_flag
            self._stop_flag = False
            return result

    def pause_is_down(self) -> bool:
        with self._hotkey_lock:
            result = self._pause_edge
            self._pause_edge = False
            return result

    def clear_hotkey_state(self) -> None:
        with self._hotkey_lock:
            self._stop_flag = False
            self._pause_edge = False

    def close(self) -> None:
        try:
            self._listener.stop()
            self._listener.join(timeout=0.5)
        except Exception:
            pass


def create_keyboard_backend() -> KeyboardBackend:
    system = platform.system()
    if system == "Windows":
        return WindowsKeyboardBackend()
    if system in ("Darwin", "Linux"):
        return PynputKeyboardBackend()
    raise RuntimeError(f"暂不支持当前系统：{system}")


class RelaySession:
    """UI-free state machine. emit receives dictionaries and must not call Tk."""

    def __init__(self, backend, actions, settings, emit, start_index=0, target_focus=None):
        self.backend, self.actions = backend, tuple(actions)
        self.settings, self.emit = validate_settings(settings), emit
        self.index, self.target_focus = start_index, target_focus
        self._target_captured = target_focus is not None
        self.stop_event, self.pause_event = threading.Event(), threading.Event()
        self._lock, self._resume_delay = threading.Lock(), 0.0
        self.phase, self.delivery_uncertain = "ready", False

    def _publish(self, kind, **payload):
        self.emit({"kind": kind, **payload})

    def stop(self):
        self.stop_event.set()
        self.pause_event.clear()

    def pause(self, reason="已暂停。切回原目标后按 F8；点击继续会重新倒计时。"):
        if not self.pause_event.is_set():
            self.pause_event.set()
            self._publish("paused", message=reason)

    def resume(self, delay=3.0):
        with self._lock:
            self._resume_delay = max(0.0, float(delay))
            self.pause_event.clear()
        self._publish("resuming", message="正在准备继续；请切回原目标位置。")

    def _take_resume_delay(self):
        with self._lock:
            delay, self._resume_delay = self._resume_delay, 0.0
        return delay

    def _wait_unpaused(self):
        while self.pause_event.is_set() and not self.stop_event.is_set():
            self.stop_event.wait(0.025)
        return not self.stop_event.is_set()

    def _countdown(self, seconds):
        """Paused time never consumes countdown; UI resume adds switching time."""
        remaining, last_display = max(0.0, seconds), None
        self.phase = "countdown"
        while not self.stop_event.is_set():
            if not self._wait_unpaused():
                return False
            remaining = max(remaining, self._take_resume_delay())
            if remaining <= 0:
                return True
            display = math.ceil(remaining)
            if display != last_display:
                self._publish("countdown", seconds=display,
                              message=f"{display} 秒后发送 · 请切换到目标输入位置，松开鼠标和修饰键。")
                last_display = display
            started = time.monotonic()
            self.stop_event.wait(min(0.025, remaining))
            remaining -= time.monotonic() - started
        return False

    def _gate(self):
        while not self.stop_event.is_set():
            if not self._wait_unpaused():
                return False
            delay = self._take_resume_delay()
            if delay and not self._countdown(delay):
                return False
            current = self.backend.focus_token()
            requires_focus = bool(getattr(self.backend, "supports_focus", False))
            if (requires_focus and current is None) or self.backend.is_own_window(current):
                self.pause("尚未获得外部目标窗口，已暂停。切到目标输入位置后按 F8。")
                continue
            if not self._target_captured:
                self.target_focus = current
                self._target_captured = True
                self._publish("target", message="已记录目标窗口；请保持该输入位置。" if current is not None
                              else "当前后端不提供焦点保护；请保持目标输入位置。")
            elif current != self.target_focus:
                self.pause("目标窗口或原生控件已变化，已暂停。切回原目标后按 F8，或停止后重新开始。")
                continue
            if self.backend.modifiers_down():
                self.pause("检测到鼠标键或 Ctrl / Shift / Alt / Win 仍按住，已暂停。松开后按 F8。")
                continue
            if self.pause_event.is_set() or self.stop_event.is_set():
                continue
            self.phase = "sending"
            return True
        return False

    def _interval(self, index):
        base = self.settings["interval"] / 1000.0
        if self.settings["slow_start"]:
            if index < 8:
                base *= 2.2 - index * 0.12
            elif index < 16:
                base *= 1.3
        if self.settings["humanize"]:
            base *= 1 + random.uniform(-1, 1) * self.settings["jitter"] / 100
        return max(0.0, base)

    def run(self):
        result, error = "stopped", None
        total, last_progress = len(self.actions), 0.0
        try:
            if self._countdown(self.settings["delay"]):
                while self.index < total and self._gate():
                    action, value = self.actions[self.index]
                    try:
                        # A failed native call may be partially delivered. Never retry it.
                        if action == "key":
                            self.backend.send_key(value)
                        elif action == "char":
                            self.backend.send_char(value)
                        else:
                            raise ValueError("不支持的输入动作。")
                    except Exception:
                        self.delivery_uncertain = True
                        raise
                    self.index += 1
                    now = time.monotonic()
                    if now - last_progress >= 0.08 or self.index == total:
                        self._publish("progress", done=self.index, total=total,
                                      eta=(total - self.index) * self.settings["interval"] / 1000)
                        last_progress = now
                    if (self.settings["segment_confirm"] and self.index < total
                            and self.index % self.settings["segment_size"] == 0):
                        self.pause(f"已发送 {self.index}/{total} 个动作；本段结束。核对目标内容后按 F8。")
                    if self.stop_event.wait(self._interval(self.index - 1)):
                        break
                if self.index == total:
                    result = "completed"
        except Exception as exc:
            result, error = "failed", str(exc)
        finally:
            self.phase = result
            self._publish("finished", result=result, error=error, done=self.index, total=total,
                          uncertain=self.delivery_uncertain, target=self.target_focus)


# Import after the native backends are defined; the UI imports this module only
# when constructing a window, so importing pure helpers never creates Tk state.
import sys as _sys
_sys.modules.setdefault("keyboard_relay", _sys.modules[__name__])
from desktop_ui import RelayApp


if __name__ == "__main__":
    app = RelayApp()
    app.mainloop()

