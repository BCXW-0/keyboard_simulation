"""Regression tests for interruption, focus boundaries, and ambiguous native failures."""
import threading
import time
import unittest

import keyboard_relay as relay


class FakeBackend(relay.KeyboardBackend):
    supports_focus = True

    def __init__(self):
        self.token = ("target", "field")
        self.sent = []
        self.attempts = []
        self.after_send = None
        self.reject = None
        self.modifiers = False

    def focus_token(self):
        return self.token

    def is_own_window(self, token):
        return token == ("relay", "field")

    def modifiers_down(self):
        return self.modifiers

    def _send(self, kind, value):
        self.attempts.append((kind, value))
        if value == self.reject:
            raise OSError("simulated partial native delivery")
        self.sent.append((kind, value))
        if self.after_send:
            self.after_send()

    def send_char(self, value):
        self._send("char", value)

    def send_key(self, value):
        self._send("key", value)


class RelaySessionTests(unittest.TestCase):
    def create(self, source="abc", **settings):
        backend, events = FakeBackend(), []
        config = {"delay": 1, "interval": 1, "slow_start": False, **settings}
        session = relay.RelaySession(
            backend, relay.iter_output_actions(source, "enter", "unicode", False),
            config, events.append,
        )
        worker = threading.Thread(target=session.run, daemon=True)
        self.addCleanup(lambda: (session.stop(), worker.join(2) if worker.ident else None))
        return backend, events, session, worker

    def wait_for(self, predicate, timeout=4):
        deadline = time.monotonic() + timeout
        while not predicate() and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(predicate(), "session did not reach the expected state")

    def test_focus_change_never_sends_the_next_action_and_restores_same_checkpoint(self):
        backend, events, session, worker = self.create()
        def change_target():
            if len(backend.sent) == 1:
                backend.token = ("different", "field")
        backend.after_send = change_target
        worker.start()
        self.wait_for(session.pause_event.is_set)
        self.assertEqual(backend.sent, [("char", "a")])
        self.assertEqual(session.index, 1)
        backend.token = ("target", "field")
        session.resume(delay=0)
        worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(backend.sent, [("char", c) for c in "abc"])
        self.assertEqual(events[-1]["result"], "completed")

    def test_native_failure_is_not_retried_and_does_not_advance_checkpoint(self):
        backend, events, session, worker = self.create("abc")
        backend.reject = "b"
        worker.start(); worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(backend.attempts, [("char", "a"), ("char", "b")])
        self.assertEqual(session.index, 1)
        self.assertTrue(events[-1]["uncertain"])
        self.assertEqual(events[-1]["result"], "failed")
        self.assertIn("simulated", events[-1]["error"])

    def test_stop_during_countdown_returns_promptly_without_input(self):
        backend, events, session, worker = self.create(delay=3)
        worker.start()
        self.wait_for(lambda: any(event["kind"] == "countdown" for event in events))
        started = time.monotonic()
        session.stop(); worker.join(1)
        self.assertFalse(worker.is_alive())
        self.assertLess(time.monotonic() - started, 1)
        self.assertEqual(backend.sent, [])
        self.assertEqual(events[-1]["result"], "stopped")

    def test_pause_preserves_countdown_instead_of_sending_after_wall_time(self):
        backend, events, session, worker = self.create()
        session.pause()
        worker.start()
        time.sleep(1.1)
        self.assertEqual(backend.sent, [])
        self.assertTrue(worker.is_alive())
        session.stop(); worker.join(1)
        self.assertFalse(worker.is_alive())

    def test_self_target_and_held_modifiers_block_input(self):
        backend, events, session, worker = self.create()
        backend.token = ("relay", "field")
        worker.start()
        self.wait_for(session.pause_event.is_set)
        self.assertEqual(backend.sent, [])
        backend.token = ("target", "field")
        backend.modifiers = True
        session.resume(delay=0)
        self.wait_for(lambda: sum(event["kind"] == "paused" for event in events) >= 2)
        self.assertEqual(backend.sent, [])
        backend.modifiers = False
        session.resume(delay=0)
        worker.join(2)
        self.assertEqual(backend.sent, [("char", c) for c in "abc"])

    def test_segment_confirmation_pauses_at_an_exact_action_boundary(self):
        backend, events, session, worker = self.create("x" * 101, segment_confirm=True, segment_size=100)
        worker.start()
        self.wait_for(session.pause_event.is_set)
        self.assertEqual(len(backend.sent), 100)
        self.assertEqual(session.index, 100)
        session.resume(delay=0); worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(len(backend.sent), 101)
        self.assertEqual(events[-1]["result"], "completed")


if __name__ == "__main__":
    unittest.main()
