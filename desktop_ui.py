"""Desktop view. Workers publish messages; only the Tk thread touches widgets."""
from __future__ import annotations

import json
import math
import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk


class RelayApp(tk.Tk):
    NEWLINES = {"按 Enter 键": "enter", "发送换行字符": "unicode"}
    TABS = {"发送制表字符": "unicode", "按 Tab 键（可能跳焦点）": "key"}

    def __init__(self):
        global R
        import keyboard_relay as R
        super().__init__()
        self.title(f"键盘中转 · {R.APP_NAME} {R.APP_VERSION}")
        self.geometry(f"{min(1040, self.winfo_screenwidth()-80)}x{min(820, self.winfo_screenheight()-80)}")
        self.minsize(800, 620)
        self._closing, self._advanced_visible, self._estimate_pending = False, False, False
        self._after_ids, self._ui_queue = {}, queue.Queue()
        self._run_generation = 0
        self.worker, self.session, self.target_focus = None, None, None
        self.stop_event, self.pause_event = threading.Event(), threading.Event()
        self.resume_actions, self.resume_index, self.resume_meta = [], 0, {}
        self._resume_safe, self._testing, self._history_window = True, False, None
        self._advanced_window = None
        self._history_dirty = False
        self._last_valid_settings = dict(R.DEFAULT_SETTINGS)
        self.delay_var, self.interval_var = tk.StringVar(value="3"), tk.StringVar(value="15")
        self.newline_mode_var, self.tab_mode_var = tk.StringVar(value="enter"), tk.StringVar(value="unicode")
        self.newline_choice_var, self.tab_choice_var = tk.StringVar(value="按 Enter 键"), tk.StringVar(value="发送制表字符")
        self.program_mode_var, self.humanize_var = tk.BooleanVar(value=False), tk.BooleanVar(value=False)
        self.jitter_var, self.slow_start_var = tk.StringVar(value="20"), tk.BooleanVar(value=True)
        self.save_history_var, self.scene_var = tk.BooleanVar(value=False), tk.StringVar(value="默认")
        self.segment_confirm_var, self.segment_size_var = tk.BooleanVar(value=False), tk.StringVar(value="500")
        self.history_days_var, self.font_size_var = tk.StringVar(value="7"), tk.StringVar(value="12")
        self.wrap_var = tk.BooleanVar(value=True)
        self.status_var = tk.StringVar(value="准备文本 → 检查参数 → 开始后切换到目标输入框。")
        self.progress_var, self.progress_text_var = tk.DoubleVar(value=0), tk.StringVar(value="系统调用已发送 0 / 0 个动作")
        self.estimate_var, self.history_var = tk.StringVar(value="0 字符 · 预计 3 秒"), tk.StringVar(value="")
        self.privacy_var = tk.StringVar(value="")
        try:
            self.keyboard_backend = R.create_keyboard_backend()
        except Exception as exc:
            self.keyboard_backend = None
            self.status_var.set(str(exc))
        self._load_settings()
        raw_history = R.load_json(R.HISTORY_PATH, [])
        self.history_items = R.sanitize_history(raw_history, retention_days=self._last_valid_settings["history_days"])
        if self.history_items != raw_history and R.HISTORY_PATH.exists():
            self._history_dirty = True
            try:
                R.save_json(R.HISTORY_PATH, self.history_items)
                self._history_dirty = False
            except OSError:
                self.status_var.set("过期历史已从列表移除；文件清理失败，请检查本地目录权限。")
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Control-Return>", self._shortcut_start)
        self.bind("<Control-o>", self._shortcut_import)
        self.text.bind("<Control-Return>", self._shortcut_start)
        self.text.bind("<Control-o>", self._shortcut_import)
        self.bind("<F6>", self._focus_next_region)
        self._schedule("hotkeys", 25, self._poll_hotkeys_idle)
        self._schedule("ui", 40, self._drain_ui_queue)
        self._schedule("history", 60_000, self._prune_history_periodically)
        self._refresh_estimate()
        self.text.focus_set()

    def _schedule(self, name, delay, callback):
        if not self._closing:
            previous = self._after_ids.pop(name, None)
            if previous:
                try:
                    self.after_cancel(previous)
                except tk.TclError:
                    pass
            self._after_ids[name] = self.after(delay, callback)

    def _build_ui(self):
        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        self.configure(background="#F3F5F8")
        self.option_add("*Font", ("Microsoft YaHei UI", 10))
        style.configure("TFrame", background="#F3F5F8")
        style.configure("TLabel", background="#F3F5F8", foreground="#17202D")
        style.configure("Muted.TLabel", foreground="#4B596D")
        style.configure("Title.TLabel", font=("Microsoft YaHei UI", 19, "bold"))
        style.configure("TButton", padding=(12, 8), foreground="#17202D")
        style.map("TButton", foreground=[("disabled", "#596579")], background=[("active", "#E1E8F4")])
        style.configure("Primary.TButton", background="#1D4ED8", foreground="white", font=("Microsoft YaHei UI", 10, "bold"))
        style.map("Primary.TButton", background=[("disabled", "#CDD5E3"), ("active", "#173FAF")],
                  foreground=[("disabled", "#4B596D"), ("!disabled", "white")])
        style.configure("Danger.TButton", foreground="#9F1239")
        style.configure("TCheckbutton", background="#F3F5F8", foreground="#17202D", padding=(0, 5))
        for name in ("TEntry", "TCombobox", "TSpinbox"):
            style.configure(name, padding=(6, 5))
        style.configure("TProgressbar", background="#1D4ED8", troughcolor="#DDE4EF", thickness=8)
        root = ttk.Frame(self, padding=(22, 16, 22, 18))
        root.pack(fill="both", expand=True)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(2, weight=1)
        header = ttk.Frame(root)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="把文本，逐字送到目标窗口", style="Title.TLabel",
                  font=("Microsoft YaHei UI", 19, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Label(header, textvariable=self.privacy_var, style="Muted.TLabel").grid(row=1, column=0, sticky="w", pady=(5, 0))
        ttk.Label(header, text="Esc 停止\nF8 暂停 / 继续", justify="right", style="Muted.TLabel").grid(row=0, column=1, rowspan=2, sticky="e")
        basics = ttk.Frame(root)
        basics.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        for col, title in enumerate(("输入场景", "切换等待 · 秒", "动作间隔 · 毫秒", "换行方式")):
            basics.columnconfigure(col, weight=1)
            ttk.Label(basics, text=title).grid(row=0, column=col, sticky="w", padx=(0, 12), pady=(0, 4))
        self.scene_box = ttk.Combobox(basics, state="readonly", textvariable=self.scene_var, values=tuple(R.SCENE_PRESETS), width=15)
        self.scene_box.grid(row=1, column=0, sticky="ew", padx=(0, 12))
        self.scene_box.bind("<<ComboboxSelected>>", lambda _e: self._apply_scene_preset())
        self.delay_entry = ttk.Spinbox(basics, from_=1, to=60, width=9, textvariable=self.delay_var)
        self.delay_entry.grid(row=1, column=1, sticky="ew", padx=(0, 12))
        ttk.Spinbox(basics, from_=1, to=1000, width=9, textvariable=self.interval_var).grid(row=1, column=2, sticky="ew", padx=(0, 12))
        newline = ttk.Combobox(basics, state="readonly", width=16, values=tuple(self.NEWLINES), textvariable=self.newline_choice_var)
        newline.grid(row=1, column=3, sticky="ew")
        newline.bind("<<ComboboxSelected>>", lambda _e: self.newline_mode_var.set(self.NEWLINES[self.newline_choice_var.get()]))
        ttk.Label(basics, text="数值越大，发送越慢；先用短测试确认目标能正确接收。", style="Muted.TLabel").grid(row=2, column=0, columnspan=4, sticky="w", pady=(6, 0))
        edit_frame = ttk.Frame(root)
        edit_frame.grid(row=2, column=0, sticky="nsew")
        edit_frame.columnconfigure(0, weight=1)
        edit_frame.rowconfigure(1, weight=1)
        tools = ttk.Frame(edit_frame)
        tools.grid(row=0, column=0, sticky="ew", pady=(0, 7))
        tools.columnconfigure(5, weight=1)
        ttk.Label(tools, text="待发送文本", font=("Microsoft YaHei UI", 11, "bold")).grid(row=0, column=0, sticky="w", padx=(0, 12))
        for col, label, command in ((1, "导入…", self.import_file), (2, "清洗预览…", self.clean_content),
                                    (3, "清空", self.clear_content), (4, "本地历史…", self.show_history)):
            ttk.Button(tools, text=label, command=command).grid(row=0, column=col, padx=(0, 5))
        ttk.Label(tools, text="Ctrl+Z 撤销", style="Muted.TLabel").grid(row=0, column=5, sticky="e")
        editor = ttk.Frame(edit_frame)
        editor.grid(row=1, column=0, sticky="nsew")
        editor.columnconfigure(0, weight=1)
        editor.rowconfigure(0, weight=1, minsize=100)
        self.text = tk.Text(editor, wrap="word" if self.wrap_var.get() else "none", undo=True, autoseparators=True,
                            maxundo=30, font=("Consolas", int(self.font_size_var.get())), background="white", foreground="#17202D",
                            insertbackground="#1D4ED8", selectbackground="#C7D9FC", selectforeground="#17202D", relief="solid", borderwidth=1,
                            highlightthickness=2, highlightbackground="#CBD5E1", highlightcolor="#1D4ED8", padx=12, pady=10, spacing1=2, spacing3=3)
        self.text.grid(row=0, column=0, sticky="nsew")
        self.text.bind("<<Modified>>", self._on_text_modified)
        ybar, xbar = ttk.Scrollbar(editor, orient="vertical", command=self.text.yview), ttk.Scrollbar(editor, orient="horizontal", command=self.text.xview)
        ybar.grid(row=0, column=1, sticky="ns")
        xbar.grid(row=1, column=0, sticky="ew")
        self.text.configure(yscrollcommand=ybar.set, xscrollcommand=xbar.set)
        ttk.Label(edit_frame, textvariable=self.estimate_var, style="Muted.TLabel").grid(row=2, column=0, sticky="w", pady=(5, 0))
        self.advanced_button = ttk.Button(root, text="高级设置与隐私…", command=self._toggle_advanced)
        self.advanced_button.grid(row=3, column=0, sticky="w", pady=(9, 5))
        self._create_advanced_window()
        progress = ttk.Frame(root)
        progress.grid(row=5, column=0, sticky="ew", pady=(6, 0))
        progress.columnconfigure(0, weight=1)
        ttk.Progressbar(progress, maximum=100, variable=self.progress_var).grid(row=0, column=0, sticky="ew")
        ttk.Label(progress, textvariable=self.progress_text_var).grid(row=1, column=0, sticky="w", pady=(5, 0))
        actions = ttk.Frame(root)
        actions.grid(row=6, column=0, sticky="ew", pady=(10, 0))
        self.start_button = ttk.Button(actions, text="开始发送", style="Primary.TButton", command=self.start)
        self.test_button = ttk.Button(actions, text="短测试…", command=self.start_short_test)
        self.pause_button = ttk.Button(actions, text="暂停 · F8", command=self.toggle_pause, state="disabled")
        self.continue_button = ttk.Button(actions, text="从断点继续", command=self.continue_from_checkpoint, state="disabled")
        self.stop_button = ttk.Button(actions, text="停止 · Esc", style="Danger.TButton", command=self.stop, state="disabled")
        for col, button in enumerate((self.start_button, self.test_button, self.pause_button, self.continue_button, self.stop_button)):
            button.grid(row=0, column=col, padx=(0, 7))
        self.status_label = ttk.Label(root, textvariable=self.status_var, wraplength=950, justify="left")
        self.status_label.grid(row=7, column=0, sticky="ew", pady=(10, 4))
        focus_note = ("保护范围：窗口及原生焦点控件，网页内部字段变化无法保证检测。"
                      if self.keyboard_backend and self.keyboard_backend.supports_focus else "当前后端不提供目标焦点保护，请保持目标输入位置。")
        self.scope_label = ttk.Label(root, text="进度表示系统输入调用成功；请在目标核对内容。" + focus_note,
                                     style="Muted.TLabel", wraplength=950, justify="left")
        self.scope_label.grid(row=8, column=0, sticky="ew")
        root.bind("<Configure>", lambda event: [label.configure(wraplength=max(500, event.width)) for label in (self.status_label, self.scope_label)])
        self._focus_regions = (self.text, self.scene_box, self.start_button)
        for var in (self.delay_var, self.interval_var, self.jitter_var, self.newline_mode_var, self.tab_mode_var):
            var.trace_add("write", lambda *_: self._request_estimate())
        self.font_size_var.trace_add("write", lambda *_: self._apply_editor_view())
        for var in (self.save_history_var, self.history_days_var):
            var.trace_add("write", lambda *_: self._refresh_privacy_label())
        self._refresh_privacy_label()

    def _refresh_privacy_label(self):
        if self.save_history_var.get():
            self.privacy_var.set(f"本地运行 · 正文历史：已开启（本机明文，保留 {self.history_days_var.get()} 天）")
        else:
            self.privacy_var.set("本地运行 · 正文历史：关闭")

    def _create_advanced_window(self):
        # Settings have their own window so opening them never consumes the text
        # viewport or moves the persistent Stop control on a small display.
        window = self._advanced_window = tk.Toplevel(self)
        window.withdraw()
        window.title("高级设置与隐私 · 键盘中转")
        window.transient(self)
        width = min(850, self.winfo_screenwidth() - 80)
        height = min(410, self.winfo_screenheight() - 100)
        window.geometry(f"{width}x{height}")
        window.minsize(min(760, width), min(360, height))
        window.protocol("WM_DELETE_WINDOW", self._close_advanced)
        window.bind("<Escape>", self._close_advanced)
        container = ttk.Frame(window, padding=18)
        container.pack(fill="both", expand=True)
        container.columnconfigure(0, weight=1)
        container.rowconfigure(1, weight=1)
        ttk.Label(container, text="高级设置与隐私", font=("Microsoft YaHei UI", 15, "bold")).grid(
            row=0, column=0, sticky="w", pady=(0, 14))
        self.advanced_frame = ttk.Frame(container)
        self.advanced_frame.grid(row=1, column=0, sticky="new")
        self._build_advanced()
        footer = ttk.Frame(container)
        footer.grid(row=2, column=0, sticky="ew", pady=(14, 0))
        footer.columnconfigure(0, weight=1)
        ttk.Label(footer, text="设置即时应用到下次发送；已在发送的任务沿用原参数。\nEsc 关闭设置，Tab / Shift+Tab 移动焦点。",
                  style="Muted.TLabel", justify="left", wraplength=580).grid(row=0, column=0, sticky="w")
        ttk.Button(footer, text="完成", command=self._close_advanced).grid(row=0, column=1, sticky="e", padx=(16, 0))

    def _build_advanced(self):
        self.advanced_frame.columnconfigure(0, weight=1)
        self.advanced_frame.columnconfigure(1, weight=1)
        left, right = ttk.Frame(self.advanced_frame), ttk.Frame(self.advanced_frame)
        left.grid(row=0, column=0, sticky="nw", padx=(0, 16))
        right.grid(row=0, column=1, sticky="nw")
        ttk.Label(left, text="Tab 方式").grid(row=0, column=0, sticky="w")
        tab = ttk.Combobox(left, state="readonly", width=25, textvariable=self.tab_choice_var, values=tuple(self.TABS))
        self.advanced_tab_box = tab
        tab.grid(row=0, column=1, sticky="w", padx=(8, 0))
        tab.bind("<<ComboboxSelected>>", lambda _e: self.tab_mode_var.set(self.TABS[self.tab_choice_var.get()]))
        ttk.Checkbutton(left, text="清理自动缩进（选中并删除行首）", variable=self.program_mode_var, command=self._refresh_estimate).grid(row=1, column=0, columnspan=2, sticky="w")
        timing = ttk.Frame(left)
        timing.grid(row=2, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(timing, text="慢启动", variable=self.slow_start_var, command=self._refresh_estimate).pack(side="left")
        ttk.Checkbutton(timing, text="随机间隔 ±", variable=self.humanize_var, command=self._refresh_estimate).pack(side="left", padx=(10, 0))
        ttk.Spinbox(timing, from_=0, to=80, width=4, textvariable=self.jitter_var).pack(side="left")
        ttk.Label(timing, text="%").pack(side="left")
        segment = ttk.Frame(left)
        segment.grid(row=3, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(segment, text="每段人工核对", variable=self.segment_confirm_var).pack(side="left")
        ttk.Spinbox(segment, from_=100, to=5000, increment=100, width=6, textvariable=self.segment_size_var).pack(side="left", padx=(8, 5))
        ttk.Label(segment, text="动作 / 段").pack(side="left")
        privacy = ttk.Frame(right)
        privacy.grid(row=0, column=0, sticky="w")
        ttk.Checkbutton(privacy, text="保存正文历史", variable=self.save_history_var).pack(side="left")
        ttk.Spinbox(privacy, from_=1, to=30, width=3, textvariable=self.history_days_var).pack(side="left", padx=(8, 4))
        ttk.Label(privacy, text="天后过期").pack(side="left")
        view = ttk.Frame(right)
        view.grid(row=1, column=0, sticky="w")
        ttk.Checkbutton(view, text="自动折行", variable=self.wrap_var, command=self._apply_editor_view).pack(side="left")
        ttk.Label(view, text="字号").pack(side="left", padx=(10, 5))
        ttk.Spinbox(view, from_=10, to=24, width=3, textvariable=self.font_size_var, command=self._apply_editor_view).pack(side="left")
        profiles = ttk.Frame(right)
        profiles.grid(row=2, column=0, sticky="w", pady=(3, 0))
        ttk.Button(profiles, text="导出参数…", command=self.export_settings).pack(side="left", padx=(0, 5))
        ttk.Button(profiles, text="导入参数…", command=self.import_settings).pack(side="left")
        ttk.Label(right, text=self.keyboard_backend.name if self.keyboard_backend else "后端不可用", style="Muted.TLabel").grid(row=3, column=0, sticky="w", pady=(5, 0))

    def _focus_next_region(self, _event=None):
        try:
            index = self._focus_regions.index(self.focus_get())
        except ValueError:
            index = -1
        self._focus_regions[(index + 1) % len(self._focus_regions)].focus_set()
        return "break"

    def _shortcut_start(self, _event=None):
        self.start()
        return "break"

    def _shortcut_import(self, _event=None):
        self.import_file()
        return "break"

    def _toggle_advanced(self):
        if self._advanced_visible:
            self._close_advanced()
            return
        self._advanced_visible = True
        self._advanced_window.deiconify()
        self._advanced_window.lift()
        self.advanced_tab_box.focus_set()

    def _close_advanced(self, _event=None):
        self._advanced_visible = False
        if self._advanced_window and self._advanced_window.winfo_exists():
            self._advanced_window.withdraw()
        if not self._closing:
            self.advanced_button.focus_set()
        return "break"

    def _apply_editor_view(self):
        if not hasattr(self, "text"):
            return
        try:
            size = int(self.font_size_var.get())
            if 10 <= size <= 24:
                self.text.configure(font=("Consolas", size))
        except ValueError:
            pass
        self.text.configure(wrap="word" if self.wrap_var.get() else "none")

    def _on_text_modified(self, _event=None):
        if self.text.edit_modified():
            self.text.edit_modified(False)
            self._request_estimate()

    def _request_estimate(self):
        if not self._estimate_pending and not self._closing:
            self._estimate_pending = True
            self._schedule("estimate", 120, self._refresh_estimate)

    def _current_settings(self):
        fields = {"delay": self.delay_var, "interval": self.interval_var, "newline_mode": self.newline_mode_var,
                  "tab_mode": self.tab_mode_var, "program_mode": self.program_mode_var, "humanize": self.humanize_var,
                  "jitter": self.jitter_var, "slow_start": self.slow_start_var, "save_history": self.save_history_var,
                  "scene": self.scene_var, "segment_confirm": self.segment_confirm_var, "segment_size": self.segment_size_var,
                  "history_days": self.history_days_var, "font_size": self.font_size_var, "wrap_text": self.wrap_var}
        return {**{key: var.get() for key, var in fields.items()}, "schema_version": 2}

    def _apply_settings(self, data):
        settings = R.validate_settings(data)
        fields = {"delay": self.delay_var, "interval": self.interval_var, "newline_mode": self.newline_mode_var,
                  "tab_mode": self.tab_mode_var, "program_mode": self.program_mode_var, "humanize": self.humanize_var,
                  "jitter": self.jitter_var, "slow_start": self.slow_start_var, "save_history": self.save_history_var,
                  "scene": self.scene_var, "segment_confirm": self.segment_confirm_var, "segment_size": self.segment_size_var,
                  "history_days": self.history_days_var, "font_size": self.font_size_var, "wrap_text": self.wrap_var}
        for key, var in fields.items():
            value = settings[key]
            var.set(f"{value:g}" if isinstance(value, float) else value)
        self.newline_choice_var.set(next(label for label, mode in self.NEWLINES.items() if mode == settings["newline_mode"]))
        self.tab_choice_var.set(next(label for label, mode in self.TABS.items() if mode == settings["tab_mode"]))
        self._last_valid_settings = settings
        self._apply_editor_view()

    def _load_settings(self):
        data = R.load_json(R.CONFIG_PATH, {})
        if isinstance(data, dict) and data:
            if data.get("schema_version") != 2:
                data["save_history"] = False
            try:
                self._apply_settings(data)
            except ValueError:
                self.status_var.set("本地参数格式无效，已使用默认参数；正文历史保持关闭。")

    def _save_settings(self):
        settings = R.validate_settings(self._current_settings())
        R.save_json(R.CONFIG_PATH, settings)
        self._last_valid_settings = settings
        if hasattr(self, "history_items"):
            self._prune_history()

    def _apply_scene_preset(self):
        settings = self._current_settings()
        settings.update(R.SCENE_PRESETS.get(self.scene_var.get(), {}))
        self._apply_settings(settings)
        self._refresh_estimate()
        self.status_var.set(f"已应用“{self.scene_var.get()}”；建议先做短测试。")

    def export_settings(self):
        try:
            settings = R.validate_settings(self._current_settings())
        except ValueError as exc:
            messagebox.showerror("参数需要修改", str(exc), parent=self)
            return
        path = filedialog.asksaveasfilename(parent=self, title="导出参数（不含正文）", defaultextension=".json", filetypes=(("JSON 参数", "*.json"),))
        if path:
            try:
                R.save_json(Path(path), settings)
                self.status_var.set("参数已导出，文件不包含正文。")
            except OSError as exc:
                messagebox.showerror("导出失败", str(exc), parent=self)

    def import_settings(self):
        path = filedialog.askopenfilename(parent=self, title="导入参数", filetypes=(("JSON 参数", "*.json"),))
        if not path:
            return
        try:
            self._apply_settings(json.loads(Path(path).read_text(encoding="utf-8")))
            self._refresh_estimate()
            self.status_var.set("参数已载入；正文保持原样。开始前请再次检查参数。")
        except (OSError, ValueError, TypeError) as exc:
            messagebox.showerror("导入参数失败", str(exc), parent=self)

    def _history_labels(self):
        return [f"{item['time']}  ·  {item['preview'][:45]}" for item in self.history_items]

    def _refresh_history_combo(self):
        if self._history_window and self._history_window.winfo_exists():
            self._history_list.delete(0, "end")
            for label in self._history_labels():
                self._history_list.insert("end", label)

    def _push_history(self, content):
        if not self.save_history_var.get():
            return
        items = R.sanitize_history([{"timestamp": time.time(), "content": content}] + self.history_items,
                                   retention_days=int(self.history_days_var.get()))
        R.save_json(R.HISTORY_PATH, items)
        self._history_dirty = False
        self.history_items = items
        self._refresh_history_combo()

    def show_history(self):
        self._prune_history()
        if self._history_window and self._history_window.winfo_exists():
            self._history_window.lift()
            return
        window = self._history_window = tk.Toplevel(self)
        window.title("本地历史 · 可单条删除")
        window.geometry("720x380")
        window.minsize(550, 300)
        frame = ttk.Frame(window, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="仅显示主动保存的正文；过期项自动清理。关闭保存不删除已有记录。", wraplength=650).pack(anchor="w", pady=(0, 10))
        self._history_list = tk.Listbox(frame, activestyle="dotbox", font=("Microsoft YaHei UI", 10), background="white",
                                       foreground="#17202D", selectbackground="#1D4ED8", selectforeground="white")
        self._history_list.pack(fill="both", expand=True)
        self._history_list.bind("<Double-Button-1>", lambda _e: self._load_selected_history())
        self._history_list.bind("<Return>", lambda _e: self._load_selected_history())
        self._history_list.bind("<Delete>", lambda _e: self.delete_selected_history())
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(12, 0))
        for label, command in (("载入选中正文", self._load_selected_history), ("删除选中", self.delete_selected_history), ("清除全部…", self.clear_history)):
            ttk.Button(buttons, text=label, command=command).pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="关闭", command=window.destroy).pack(side="right")
        self._refresh_history_combo()
        self._history_list.focus_set()

    def _prune_history(self):
        try:
            days = int(self.history_days_var.get())
            if not 1 <= days <= 30:
                return
        except ValueError:
            return
        kept = R.sanitize_history(self.history_items, retention_days=days)
        if kept != self.history_items or self._history_dirty:
            self.history_items = kept
            self._history_dirty = True
            self._refresh_history_combo()
            try:
                R.save_json(R.HISTORY_PATH, kept)
            except OSError:
                self.status_var.set("过期历史文件清理失败，请检查本地目录权限。")
                return
            self._history_dirty = False

    def _prune_history_periodically(self):
        self._prune_history()
        self._schedule("history", 60_000, self._prune_history_periodically)

    def _selected_history_index(self):
        if hasattr(self, "_history_list") and self._history_list.winfo_exists():
            selected = self._history_list.curselection()
            if selected:
                return selected[0]
        return None

    def _load_selected_history(self):
        index = self._selected_history_index()
        if index is not None:
            self._replace_text(self.history_items[index]["content"])
            self.status_var.set("已载入历史正文；发送参数和隐私选择保持当前值。Ctrl+Z 可撤销。")

    def delete_selected_history(self):
        index = self._selected_history_index()
        if index is None:
            return
        items = self.history_items[:index] + self.history_items[index+1:]
        try:
            R.save_json(R.HISTORY_PATH, items)
        except OSError as exc:
            messagebox.showerror("历史删除失败", str(exc), parent=self)
            return
        self.history_items = items
        self._history_dirty = False
        self._refresh_history_combo()
        self.status_var.set("选中的本地历史已删除。")

    def clear_history(self):
        if not messagebox.askyesno("清除全部历史", "永久删除全部本地正文历史？当前编辑区不会清空。", parent=self):
            return
        try:
            R.save_json(R.HISTORY_PATH, [])
        except OSError as exc:
            messagebox.showerror("清除失败", str(exc), parent=self)
            return
        self.history_items = []
        self._history_dirty = False
        self._refresh_history_combo()
        self.status_var.set("本地正文历史已全部清除。")

    def _replace_text(self, content):
        self.text.edit_separator()
        self.text.delete("1.0", "end")
        self.text.insert("1.0", content)
        self.text.edit_separator()
        self._refresh_estimate()

    def import_file(self):
        path = filedialog.askopenfilename(parent=self, title="导入文本", filetypes=(("文本文件", "*.txt;*.py;*.md;*.json;*.csv;*.log"), ("所有文件", "*.*")))
        if not path:
            return
        try:
            if Path(path).stat().st_size > R.MAX_CONTENT_LENGTH * 4:
                raise ValueError("文件过大；单次最多 200,000 个字符，请先分段。")
            raw = Path(path).read_bytes()
            try:
                content = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                content = raw.decode("gb18030")
                if not messagebox.askyesno("确认文件编码", "文件不是 UTF-8，已按 GB18030 解码。载入后请检查文字；继续载入？", parent=self):
                    return
            if len(content) > R.MAX_CONTENT_LENGTH:
                raise ValueError("单次最多 200,000 个字符，请先分段。")
        except (OSError, ValueError, UnicodeError) as exc:
            messagebox.showerror("导入失败", str(exc), parent=self)
            return
        self._replace_text(content)
        self.status_var.set(f"已导入 {Path(path).name}；Ctrl+Z 可撤销。")

    def clean_content(self):
        before = self.text.get("1.0", "end-1c")
        if not before:
            self.status_var.set("请先输入文本，再预览清洗结果。")
            return
        window = tk.Toplevel(self)
        window.title("清洗预览 · 分别选择选项")
        window.geometry("840x500")
        window.minsize(650, 400)
        window.transient(self)
        frame = ttk.Frame(window, padding=16)
        frame.pack(fill="both", expand=True)
        for col in (0, 1):
            frame.columnconfigure(col, weight=1)
        frame.rowconfigure(2, weight=1)
        normalize, invisible, trailing = tk.BooleanVar(value=True), tk.BooleanVar(value=False), tk.BooleanVar(value=False)
        options = ttk.Frame(frame)
        options.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        for label, var in (("统一换行", normalize), ("移除 BOM / 零宽空格", invisible), ("移除行尾空白", trailing)):
            ttk.Checkbutton(options, text=label, variable=var).pack(side="left", padx=(0, 14))
        panes = []
        for col, label in ((0, "原文（控制字符以标记显示）"), (1, "预览（保留连接符和 emoji）")):
            ttk.Label(frame, text=label).grid(row=1, column=col, sticky="w", pady=(0, 6))
            pane = tk.Text(frame, wrap="word", font=("Consolas", 11), background="white", foreground="#17202D", padx=8, pady=8)
            pane.grid(row=2, column=col, sticky="nsew", padx=(0, 8) if col == 0 else (8, 0))
            panes.append(pane)
        change_label = ttk.Label(frame)
        change_label.grid(row=3, column=0, sticky="w", pady=(10, 0))
        def cleaned():
            return R.clean_text(before, normalize=normalize.get(), remove_invisible=invisible.get(), trim_trailing=trailing.get())
        def refresh(*_):
            after = cleaned()
            for pane, content in zip(panes, (before, after)):
                shown = content[:12000].replace("\r", "⟨CR⟩").replace("\t", "⟨TAB⟩").replace("\ufeff", "⟨BOM⟩").replace("\u200b", "⟨ZWSP⟩")
                pane.configure(state="normal")
                pane.delete("1.0", "end")
                pane.insert("1.0", shown)
                pane.configure(state="disabled")
            change_label.configure(text=f"{len(before)} → {len(after)} 字符" + (" · 仅预览前 12,000 字符" if len(before) > 12000 else ""))
        for var in (normalize, invisible, trailing):
            var.trace_add("write", refresh)
        def apply():
            self._replace_text(cleaned())
            self.status_var.set("已应用选中的清洗项；Ctrl+Z 可一次撤销。")
            window.destroy()
        buttons = ttk.Frame(frame)
        buttons.grid(row=3, column=1, sticky="e", pady=(10, 0))
        ttk.Button(buttons, text="取消", command=window.destroy).pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="应用所选项", style="Primary.TButton", command=apply).pack(side="left")
        refresh()
        window.grab_set()

    def clear_content(self):
        self._replace_text("")
        self.status_var.set("已清空编辑区；Ctrl+Z 可撤销。")

    def copy_settings_summary(self):
        self.clipboard_clear()
        self.clipboard_append(json.dumps(self._current_settings(), ensure_ascii=False, indent=2))
        self.status_var.set("参数摘要已复制，不含正文。")

    def _refresh_estimate(self):
        self._estimate_pending = False
        if not hasattr(self, "text"):
            return
        content = self.text.get("1.0", "end-1c")
        try:
            settings = R.validate_settings(self._current_settings())
            self._last_valid_settings = settings
        except ValueError as exc:
            self.estimate_var.set(str(exc))
            return
        if len(content) > R.MAX_CONTENT_LENGTH:
            self.estimate_var.set("正文超过 200,000 字符，请拆分后发送。")
            return
        count = len(R.iter_output_actions(content, settings["newline_mode"], settings["tab_mode"], settings["program_mode"]))
        duration = R.estimate_duration_seconds(count, settings["delay"], settings["interval"], settings["humanize"], settings["jitter"], settings["slow_start"])
        self.estimate_var.set(f"{len(content):,} 字符 · {count:,} 个动作 · 预计 {R.format_duration(duration)}（不含暂停）")

    def _build_actions_from_ui(self):
        content = self.text.get("1.0", "end-1c")
        if not content:
            messagebox.showinfo("还没有文本", "请先输入或导入需要发送的文本。", parent=self)
            return None
        if len(content) > R.MAX_CONTENT_LENGTH:
            messagebox.showerror("正文过长", "单次最多 200,000 字符，请拆分后发送。", parent=self)
            return None
        return R.iter_output_actions(content, self.newline_mode_var.get(), self.tab_mode_var.get(), self.program_mode_var.get())

    def start(self):
        self._prepare_start(test=False)

    def start_short_test(self):
        self._prepare_start(test=True)

    def _prepare_start(self, test=False):
        if self.worker and self.worker.is_alive():
            return
        if not self.keyboard_backend:
            messagebox.showerror("输入后端不可用", self.status_var.get(), parent=self)
            return
        try:
            settings = R.validate_settings(self._current_settings())
        except ValueError as exc:
            messagebox.showerror("参数需要修改", str(exc), parent=self)
            return
        actions = self._build_actions_from_ui()
        if not actions:
            return
        if test:
            actions = actions[:20]
        enter_count = sum(action == ("key", R.KEY_ENTER) for action in actions)
        tab_count = sum(action == ("key", R.KEY_TAB) for action in actions)
        duration = R.estimate_duration_seconds(len(actions), settings["delay"], settings["interval"], settings["humanize"], settings["jitter"], settings["slow_start"])
        summary = f"{'短测试：前 20 个动作以内' if test else '发送预检'}\n\n{len(actions):,} 个动作 · 预计 {R.format_duration(duration)}\n切换等待 {settings['delay']:g} 秒 · 动作间隔 {settings['interval']:g} 毫秒\nEnter {enter_count} 次 · Tab 键 {tab_count} 次"
        summary += ("\n本次短测试不保存正文历史。" if test else
                    f"\n本次正文历史：本机明文保存，保留 {settings['history_days']} 天。" if settings["save_history"]
                    else "\n本次正文历史：关闭。")
        if enter_count or tab_count:
            summary += "\n目标可能把 Enter 当作提交，把 Tab 当作跳到下个字段。"
        if settings["program_mode"]:
            summary += "\n自动缩进清理会选中并删除行首；请先在空白测试区验证。"
        if settings["segment_confirm"]:
            summary += f"\n每 {settings['segment_size']} 个动作暂停，人工核对后再继续。"
        if not messagebox.askyesno("确认短测试" if test else "确认发送", summary + "\n\n确认后切换到目标输入框。Esc 停止；F8 暂停/继续。", parent=self):
            return
        try:
            self._save_settings()
            if not test:
                self._push_history(self.text.get("1.0", "end-1c"))
        except (OSError, ValueError) as exc:
            messagebox.showerror("本地设置保存失败", f"尚未开始发送：{exc}", parent=self)
            return
        self._testing, self.resume_actions, self.resume_meta = test, actions, settings
        self.resume_index, self.target_focus, self._resume_safe = 0, None, True
        self._launch_worker(0, use_delay=True)

    def continue_from_checkpoint(self):
        if self.worker and self.worker.is_alive():
            return
        if not self._resume_safe or not self.resume_actions or self.resume_index >= len(self.resume_actions):
            return
        if messagebox.askyesno("从断点继续", f"系统调用已发送 {self.resume_index}/{len(self.resume_actions)} 个动作。\n请先核对目标内容和光标，续发使用原正文与原参数。\n将重新倒计时，并要求回到原目标窗口。", parent=self):
            self._launch_worker(self.resume_index, use_delay=True)

    def _launch_worker(self, start_index, use_delay=True):
        settings = dict(self.resume_meta)
        if start_index:
            settings["delay"] = max(3.0, settings["delay"])
        self.keyboard_backend.clear_hotkey_state()
        self._run_generation += 1
        generation = self._run_generation
        # A worker may finish before its queued terminal message reaches Tk. Tag
        # every message so a newly launched task cannot consume the previous one.
        def emit(event):
            self._ui_queue.put({**event, "generation": generation})
        self.session = R.RelaySession(self.keyboard_backend, self.resume_actions, settings, emit,
                                      start_index=start_index, target_focus=self.target_focus)
        self.stop_event, self.pause_event = self.session.stop_event, self.session.pause_event
        self.start_button.configure(state="disabled")
        self.test_button.configure(state="disabled")
        self.pause_button.configure(state="normal", text="暂停 · F8")
        self.continue_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.progress_var.set(100 * start_index / len(self.resume_actions))
        self.progress_text_var.set(f"系统调用已发送 {start_index} / {len(self.resume_actions)} 个动作")
        self.worker = threading.Thread(target=self.session.run, name="keyboard-relay", daemon=False)
        self.worker.start()

    def stop(self):
        if self.session and self.worker and self.worker.is_alive():
            self.session.stop()
            self.status_var.set("正在停止；已发出的系统输入无法撤回。")

    def toggle_pause(self, from_hotkey=False):
        if not self.session or not self.worker or not self.worker.is_alive():
            return
        if self.pause_event.is_set():
            current = self.keyboard_backend.focus_token()
            direct = from_hotkey and self.target_focus is not None and current == self.target_focus
            self.session.resume(delay=0 if direct else max(3.0, self.resume_meta["delay"]))
            self.pause_button.configure(text="暂停 · F8")
        else:
            self.session.pause()
            self.pause_button.configure(text="继续 · F8")

    def _poll_hotkeys_idle(self):
        # Sole consumer of edge state. Workers never poll hotkeys.
        if self.worker and self.worker.is_alive() and self.keyboard_backend:
            if self.keyboard_backend.stop_is_down():
                self.stop()
            elif self.keyboard_backend.pause_is_down():
                self.toggle_pause(from_hotkey=True)
        self._schedule("hotkeys", 25, self._poll_hotkeys_idle)

    def _drain_ui_queue(self):
        for _ in range(200):
            try:
                event = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            if event.get("generation") != self._run_generation:
                continue
            kind = event["kind"]
            if kind in ("paused", "resuming", "countdown", "target"):
                self.status_var.set(event["message"])
                if kind == "paused":
                    self.pause_button.configure(text="继续 · F8")
                elif kind == "resuming":
                    self.pause_button.configure(text="暂停 · F8")
                if kind == "target" and self.session:
                    self.target_focus = self.session.target_focus
            elif kind == "progress":
                done, total = event["done"], event["total"]
                self.resume_index = done
                self.progress_var.set(100 * done / total if total else 100)
                self.progress_text_var.set(f"系统调用已发送 {done:,} / {total:,} 个动作 · 预计剩余 {R.format_duration(event['eta'])}")
            elif kind == "finished":
                self.resume_index, self.target_focus = event["done"], event["target"]
                self._resume_safe = not event["uncertain"]
                done, total = event["done"], event["total"]
                self.progress_var.set(100 * done / total if total else 0)
                self.progress_text_var.set(f"系统调用已发送 {done:,} / {total:,} 个动作")
                if event["result"] == "completed":
                    self.status_var.set("短测试发送完成；请核对目标文字与换行，再决定开始全文。" if self._testing else "系统输入调用已全部完成；请在目标核对收到的内容。")
                elif event["result"] == "failed":
                    self.status_var.set(f"发送失败，已停止于 {done}/{total}；未自动重试。请核对可能部分发出的动作，重新准备剩余正文。")
                    messagebox.showerror("发送失败 · 未自动重试", event["error"] or "未知错误", parent=self)
                else:
                    self.status_var.set(f"已停止 · 系统调用已发送 {done}/{total} 个动作；核对后可从断点继续。")
                self._reset_buttons()
        self._schedule("ui", 40, self._drain_ui_queue)

    def _set_status(self, text):
        self._ui_queue.put({"kind": "resuming", "message": text, "generation": self._run_generation})

    def _reset_buttons(self):
        self.start_button.configure(state="normal")
        self.test_button.configure(state="normal")
        self.pause_button.configure(state="disabled", text="暂停 · F8")
        self.stop_button.configure(state="disabled")
        can_continue = self._resume_safe and bool(self.resume_actions) and self.resume_index < len(self.resume_actions)
        self.continue_button.configure(state="normal" if can_continue else "disabled")

    def _send_with_retry(self, action, value, retries=0):
        # Compatibility name: intentionally exactly one attempt.
        if action == "key":
            self.keyboard_backend.send_key(value)
        else:
            self.keyboard_backend.send_char(value)

    def _on_close(self):
        if self._closing:
            return
        self._closing = True
        if self.session:
            self.session.stop()
        for callback_id in self._after_ids.values():
            try:
                self.after_cancel(callback_id)
            except tk.TclError:
                pass
        try:
            self._save_settings()
        except (OSError, ValueError):
            pass
        self.status_var.set("正在停止发送并释放输入监听…")
        self._finish_close()

    def _finish_close(self):
        if self.worker and self.worker.is_alive():
            self.after(25, self._finish_close)
            return
        if self.keyboard_backend:
            self.keyboard_backend.close()
        self.resume_actions, self.resume_meta, self.history_items = [], {}, []
        self.destroy()
