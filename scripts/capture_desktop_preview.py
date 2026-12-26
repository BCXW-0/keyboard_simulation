"""Render the real Tk UI using synthetic text, with an inert input backend.

Captures only the window this script creates; user settings/history stay untouched.
"""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def capture(hwnd, path):
    u, g = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    u.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u.GetDC.argtypes = [wintypes.HWND]; u.GetDC.restype = wintypes.HDC
    u.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    u.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
    g.CreateCompatibleDC.argtypes = [wintypes.HDC]; g.CreateCompatibleDC.restype = wintypes.HDC
    g.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]; g.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    g.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]; g.SelectObject.restype = wintypes.HGDIOBJ
    g.DeleteObject.argtypes = [wintypes.HGDIOBJ]; g.DeleteDC.argtypes = [wintypes.HDC]
    class Header(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG),
                    ("planes", wintypes.WORD), ("bits", wintypes.WORD), ("compression", wintypes.DWORD),
                    ("image_size", wintypes.DWORD), ("x", wintypes.LONG), ("y", wintypes.LONG),
                    ("used", wintypes.DWORD), ("important", wintypes.DWORD)]
    g.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
                           ctypes.c_void_p, ctypes.POINTER(Header), wintypes.UINT]
    rect = wintypes.RECT(); u.GetClientRect(hwnd, ctypes.byref(rect))
    w, h = rect.right, rect.bottom
    dc = u.GetDC(hwnd); mem = g.CreateCompatibleDC(dc); bmp = g.CreateCompatibleBitmap(dc, w, h)
    old = g.SelectObject(mem, bmp)
    try:
        if not u.PrintWindow(hwnd, mem, 3):
            raise RuntimeError("PrintWindow could not render the owned preview window")
        g.SelectObject(mem, old)
        header = Header(ctypes.sizeof(Header), w, -h, 1, 32, 0, w*h*4, 0, 0, 0, 0)
        pixels = ctypes.create_string_buffer(w*h*4)
        assert g.GetDIBits(mem, bmp, 0, h, pixels, ctypes.byref(header), 0) == h
        raw = pixels.raw; rgb = bytearray(w*h*3)
        rgb[0::3], rgb[1::3], rgb[2::3] = raw[2::4], raw[1::4], raw[0::4]
        rows = b"".join(b"\x00" + rgb[i*w*3:(i+1)*w*3] for i in range(h))
        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind+data))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                         + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
    finally:
        g.DeleteObject(bmp); g.DeleteDC(mem); u.ReleaseDC(hwnd, dc)


def main():
    if os.name != "nt":
        raise SystemExit("The preview capture uses Windows PrintWindow.")
    import keyboard_relay as relay
    class InertBackend(relay.KeyboardBackend):
        name = "界面验证 · 不发送输入"
        supports_focus = True
        def send_char(self, value): raise AssertionError("Preview must not send input")
        def send_key(self, value): raise AssertionError("Preview must not send input")
    with tempfile.TemporaryDirectory(prefix="keyboard-preview-") as isolated:
        relay.CONFIG_DIR = Path(isolated)
        relay.CONFIG_PATH = Path(isolated) / "config.json"
        relay.HISTORY_PATH = Path(isolated) / "history.json"
        relay.create_keyboard_backend = InertBackend
        app = relay.RelayApp()
        app.text.insert("1.0", "准备文本，再将它发送到目标输入框。\n\nHello, Keyboard Simulation!\nUnicode：中文 · 😀 · e\u0301 · 👩\u200d💻\n\n按 F8 暂停 / 继续，按 Esc 停止。\n内容默认仅保留在当前会话。")
        app.update()
        u = ctypes.WinDLL("user32")
        u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]; u.GetAncestor.restype = wintypes.HWND
        hwnd = u.GetAncestor(app.winfo_id(), 2)
        receipt = []
        try:
            for name, geometry in [("windows-default", "1040x820"), ("windows-compact", "860x680"),
                                   ("windows-advanced-compact", "800x620")]:
                if name == "windows-advanced-compact":
                    app._toggle_advanced()
                app.geometry(geometry); app.update()
                assert app.text.winfo_ismapped() and app.text.winfo_height() >= 100, "text viewport was squeezed away"
                controls = {}
                for key in ["start_button", "pause_button", "continue_button", "stop_button"]:
                    widget = getattr(app, key)
                    x, y = widget.winfo_rootx()-app.winfo_rootx(), widget.winfo_rooty()-app.winfo_rooty()
                    bounds = [x, y, widget.winfo_width(), widget.winfo_height()]
                    assert widget.winfo_ismapped() and x >= 0 and y >= 0
                    assert x+widget.winfo_width() <= app.winfo_width() and y+widget.winfo_height() <= app.winfo_height(), (key, bounds)
                    controls[key] = bounds
                capture(hwnd, ROOT / "docs" / "screenshots" / (name+".png"))
                if name == "windows-advanced-compact":
                    settings_hwnd = u.GetAncestor(app._advanced_window.winfo_id(), 2)
                    capture(settings_hwnd, ROOT / "docs" / "screenshots" / "windows-settings.png")
                receipt.append({"name": name, "size": [app.winfo_width(), app.winfo_height()], "controls": controls})
        finally:
            app._on_close()
        (ROOT/"docs"/"desktop-layout-receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
        print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
