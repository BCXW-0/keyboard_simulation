"""Tk-free checks for queued task handoff and plaintext-history state."""
import queue
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import desktop_ui
import keyboard_relay as relay


class Value:
    def __init__(self, value=None):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class Button:
    def __init__(self):
        self.options = {}

    def configure(self, **options):
        self.options.update(options)


class DesktopHandoffTests(unittest.TestCase):
    def setUp(self):
        self.api = patch.object(desktop_ui, "R", relay, create=True)
        self.api.start()
        self.addCleanup(self.api.stop)

    def test_old_terminal_and_status_messages_cannot_change_new_session(self):
        reset_calls = []
        app = SimpleNamespace(
            _run_generation=2, _ui_queue=queue.Queue(),
            session=SimpleNamespace(target_focus=("new", "field")),
            target_focus=("new", "field"), resume_index=0, _resume_safe=True,
            status_var=Value("new task"), progress_var=Value(0), progress_text_var=Value("new progress"),
            pause_button=Button(), _schedule=lambda *_: None,
            _drain_ui_queue=lambda: None,
            _reset_buttons=lambda: reset_calls.append(True),
        )
        for event in (
            {"kind": "finished", "generation": 1, "done": 99, "total": 100,
             "target": ("old", "field"), "result": "failed", "uncertain": True, "error": "old failure"},
            {"kind": "paused", "generation": 1, "message": "old pause"},
            {"kind": "target", "generation": 1, "message": "old target"},
            {"kind": "progress", "generation": 2, "done": 2, "total": 4, "eta": 1},
        ):
            app._ui_queue.put(event)
        with patch.object(desktop_ui.messagebox, "showerror") as dialog:
            desktop_ui.RelayApp._drain_ui_queue(app)
        dialog.assert_not_called()
        self.assertEqual(reset_calls, [])
        self.assertEqual(app.target_focus, ("new", "field"))
        self.assertEqual(app.resume_index, 2)
        self.assertTrue(app._resume_safe)
        self.assertEqual(app.status_var.get(), "new task")
        self.assertEqual(app.progress_var.get(), 50)
        self.assertEqual(app.pause_button.options, {})

    def test_each_launch_emitter_keeps_its_own_generation(self):
        sessions = []
        def session_factory(backend, actions, settings, emit, **kwargs):
            session = SimpleNamespace(emit=emit, run=lambda: None,
                                      stop_event=threading.Event(), pause_event=threading.Event())
            sessions.append(session)
            return session
        class ThreadStub:
            def __init__(self, **_):
                pass
            def start(self):
                pass
        app = SimpleNamespace(
            _run_generation=0, _ui_queue=queue.Queue(), resume_meta=relay.validate_settings({}),
            resume_actions=[("char", "a")], target_focus=None,
            keyboard_backend=SimpleNamespace(clear_hotkey_state=lambda: None),
            start_button=Button(), test_button=Button(), pause_button=Button(), continue_button=Button(), stop_button=Button(),
            progress_var=Value(), progress_text_var=Value(),
        )
        with patch.object(relay, "RelaySession", side_effect=session_factory), patch.object(desktop_ui.threading, "Thread", ThreadStub):
            desktop_ui.RelayApp._launch_worker(app, 0)
            desktop_ui.RelayApp._launch_worker(app, 0)
        sessions[0].emit({"kind": "finished"})
        sessions[1].emit({"kind": "progress"})
        self.assertEqual(app._ui_queue.get_nowait()["generation"], 1)
        self.assertEqual(app._ui_queue.get_nowait()["generation"], 2)

    def test_failed_expiry_write_retries_even_when_memory_is_already_clean(self):
        app = SimpleNamespace(history_days_var=Value("7"), history_items=[], _history_dirty=True,
                              status_var=Value(), _refresh_history_combo=lambda: None)
        with patch.object(relay, "save_json", side_effect=[OSError("temporary permission failure"), None]) as save:
            desktop_ui.RelayApp._prune_history(app)
            self.assertTrue(app._history_dirty)
            desktop_ui.RelayApp._prune_history(app)
        self.assertFalse(app._history_dirty)
        self.assertEqual(save.call_count, 2)

    def test_header_discloses_actual_inherited_history_choice(self):
        app = SimpleNamespace(save_history_var=Value(True), history_days_var=Value("7"), privacy_var=Value())
        desktop_ui.RelayApp._refresh_privacy_label(app)
        self.assertIn("已开启", app.privacy_var.get())
        self.assertIn("明文", app.privacy_var.get())
        app.save_history_var.set(False)
        desktop_ui.RelayApp._refresh_privacy_label(app)
        self.assertIn("关闭", app.privacy_var.get())

    def test_preflight_discloses_full_send_and_short_test_history_behavior(self):
        app = SimpleNamespace(worker=None, keyboard_backend=object(),
                              _current_settings=lambda: {"save_history": True},
                              _build_actions_from_ui=lambda: [("char", "a")])
        with patch.object(desktop_ui.messagebox, "askyesno", return_value=False) as confirm:
            desktop_ui.RelayApp._prepare_start(app, test=False)
            self.assertIn("本机明文保存", confirm.call_args.args[1])
            desktop_ui.RelayApp._prepare_start(app, test=True)
            self.assertIn("短测试不保存正文历史", confirm.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
