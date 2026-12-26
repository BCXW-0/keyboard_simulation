"""Optional Windows integration smoke against a disposable, owned native Windows target.

This briefly focuses two test fields. Never directs input at an existing user app.
Run from the repository root: python scripts/verify_windows_runtime.py
"""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def target():
    from ctypes import wintypes as W
    u, k = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    PROC = ctypes.WINFUNCTYPE(W.LPARAM, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
    class CLASS(ctypes.Structure):
        _fields_ = [("style", W.UINT), ("proc", PROC), ("cls", ctypes.c_int), ("wnd", ctypes.c_int),
                    ("instance", W.HINSTANCE), ("icon", W.HICON), ("cursor", W.HANDLE),
                    ("brush", W.HBRUSH), ("menu", W.LPCWSTR), ("name", W.LPCWSTR)]
    k.GetModuleHandleW.argtypes = [W.LPCWSTR]; k.GetModuleHandleW.restype = W.HINSTANCE
    u.DefWindowProcW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]; u.DefWindowProcW.restype = W.LPARAM
    u.RegisterClassW.argtypes = [ctypes.POINTER(CLASS)]
    u.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID]
    u.CreateWindowExW.restype = W.HWND
    u.SetForegroundWindow.argtypes = [W.HWND]; u.SetFocus.argtypes = [W.HWND]; u.SetFocus.restype = W.HWND
    u.SendMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]; u.SendMessageW.restype = W.LPARAM
    u.GetWindowTextLengthW.argtypes = [W.HWND]; u.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, ctypes.c_int]
    u.DestroyWindow.argtypes = [W.HWND]; u.SetTimer.argtypes = [W.HWND, ctypes.c_size_t, W.UINT, ctypes.c_void_p]
    u.GetMessageW.argtypes = [ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT]
    u.TranslateMessage.argtypes = [ctypes.POINTER(W.MSG)]; u.DispatchMessageW.argtypes = [ctypes.POINTER(W.MSG)]
    u.DispatchMessageW.restype = W.LPARAM
    inbox, fields = queue.Queue(), []
    deadline = time.monotonic() + 30
    @PROC
    def procedure(hwnd, message, wp, lp):
        if message == 0x113:
            if time.monotonic() > deadline:
                u.DestroyWindow(hwnd); return 0
            while not inbox.empty():
                command = inbox.get_nowait()
                if command["action"] == "focus":
                    u.SetForegroundWindow(hwnd); u.SetFocus(fields[command["index"]])
                    u.SendMessageW(fields[command["index"]], 0xB1, -1, -1)
                    print(json.dumps({"ok": True}), flush=True)
                elif command["action"] == "read":
                    values = []
                    for field in fields:
                        buffer = ctypes.create_unicode_buffer(u.GetWindowTextLengthW(field)+1)
                        u.GetWindowTextW(field, buffer, len(buffer)); values.append(buffer.value.replace("\r\n", "\n"))
                    print(json.dumps({"text": values}), flush=True)
                elif command["action"] == "close":
                    u.DestroyWindow(hwnd); return 0
            return 0
        if message == 2:
            u.PostQuitMessage(0); return 0
        return u.DefWindowProcW(hwnd, message, wp, lp)
    instance = k.GetModuleHandleW(None)
    name = "KeyboardSimulationVerification" + str(os.getpid())
    cls = CLASS(0, procedure, 0, 0, instance, None, None, 6, None, name)
    assert u.RegisterClassW(ctypes.byref(cls))
    hwnd = u.CreateWindowExW(0, name, "Keyboard Simulation - disposable native test", 0x10CF0000,
                             80, 80, 550, 320, None, None, instance, None)
    assert hwnd
    for index in range(2):
        fields.append(u.CreateWindowExW(0x200, "EDIT", "", 0x50A110C4, 10, 10+index*130, 510, 115,
                                        hwnd, index+1, instance, None))
    def read_commands():
        for line in sys.stdin:
            inbox.put(json.loads(line))
    threading.Thread(target=read_commands, daemon=True).start()
    u.SetTimer(hwnd, 1, 10, None)
    print(json.dumps({"ready": True, "hwnd": hwnd, "pid": os.getpid()}), flush=True)
    message = W.MSG()
    while u.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
        u.TranslateMessage(ctypes.byref(message)); u.DispatchMessageW(ctypes.byref(message))


def verify():
    if os.name != "nt":
        raise SystemExit("This integration check requires Windows.")
    import keyboard_relay as relay
    child = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "--target"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    replies = queue.Queue()
    def read_replies():
        for line in child.stdout:
            replies.put(json.loads(line))
    threading.Thread(target=read_replies, daemon=True).start()
    def request(action, **payload):
        child.stdin.write(json.dumps({"action": action, **payload}) + "\n"); child.stdin.flush()
        return replies.get(timeout=5)
    backend = relay.WindowsKeyboardBackend()
    receipt = {"platform": "Windows", "checks": []}
    try:
        ready = replies.get(timeout=8)
        request("focus", index=0)
        expected = backend.focus_token()
        assert expected and expected[0] == ready["hwnd"], "test window did not gain focus; no input sent"
        pid = ctypes.c_ulong()
        backend.user32.GetWindowThreadProcessId(expected[0], ctypes.byref(pid))
        assert pid.value == child.pid, "focus does not belong to the disposable child"
        assert not backend.is_own_window(expected)
        sample = "键盘 😀 e\u0301 👩\u200d💻\nTab\tOK"
        events = []
        session = relay.RelaySession(
            backend, relay.iter_output_actions(sample, "enter", "unicode", False),
            {"delay": 1, "interval": 15, "slow_start": False}, events.append, target_focus=expected,
        )
        worker = threading.Thread(target=session.run, daemon=True); worker.start(); worker.join(8)
        if worker.is_alive():
            session.stop(); worker.join(1)
            raise AssertionError("target lost focus or input stalled; integration stopped without redirecting")
        assert events[-1]["result"] == "completed", events[-1]
        time.sleep(0.15)
        reply = request("read")
        actual = reply["text"]
        assert actual == [sample, ""], "disposable target mismatch: " + ascii(reply)
        receipt["checks"].append("real SendInput Unicode, emoji, combining marks, Enter and literal Tab received exactly")
        request("focus", index=1)
        second = backend.focus_token()
        assert second[0] == expected[0] and second[1] != expected[1], "child field focus not distinguished"
        events = []
        session = relay.RelaySession(backend, [("char", "X")], {"delay": 1}, events.append, target_focus=expected)
        worker = threading.Thread(target=session.run, daemon=True); worker.start()
        deadline = time.monotonic() + 4
        while not session.pause_event.is_set() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert session.pause_event.is_set(), "focus mismatch did not pause"
        session.stop(); worker.join(1)
        assert session.index == 0
        assert request("read")["text"] == [sample, ""], "focus-protected action leaked into the second field"
        receipt["checks"].append("same-window native field focus change paused before the next action")
        output = ROOT / "docs" / "windows-runtime-receipt.json"
        output.write_text(json.dumps(receipt, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(receipt, ensure_ascii=False, indent=2))
    finally:
        backend.close()
        if child.poll() is None:
            try:
                child.stdin.write('{"action":"close"}\n'); child.stdin.flush(); child.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                child.terminate(); child.wait(timeout=3)


if __name__ == "__main__":
    target() if "--target" in sys.argv else verify()
