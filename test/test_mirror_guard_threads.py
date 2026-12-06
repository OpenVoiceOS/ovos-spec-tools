"""The mirror guard under concurrent calls (the bus runs handlers on a thread pool)."""
import sys
import threading
import time
import unittest

from ovos_spec_tools import NamespaceTranslator, mirror_counterpart


class _Msg:
    def __init__(self, msg_type, data=None, context=None):
        self.msg_type = msg_type
        self.data = data or {}
        self.context = context or {}


class _Bare:
    """No ``msg_type``: the guard cannot fingerprint it."""


class TestMirrorGuardThreads(unittest.TestCase):
    def test_concurrent_distinct_messages_raise_nothing(self):
        guard = NamespaceTranslator().new_mirror_guard()
        errors = []
        stop = time.monotonic() + 2

        def run(n):
            i = 0
            while time.monotonic() < stop:
                i += 1
                try:
                    guard(_Msg("speak", {"n": n, "i": i}))
                except Exception as e:
                    errors.append(repr(e))

        threads = [threading.Thread(target=run, args=(n,)) for n in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])

    def test_two_spellings_race_never_both_pass(self):
        topic = "recognizer_loop:utterance"
        counterpart = mirror_counterpart(topic)
        self.assertEqual(counterpart, "ovos.utterance.handle")
        rounds = 10000
        both_false = 0
        old = sys.getswitchinterval()
        sys.setswitchinterval(1e-6)
        try:
            for i in range(rounds):
                guard = NamespaceTranslator().new_mirror_guard()
                data = {"i": i}
                barrier = threading.Barrier(2)
                results = {}

                def call(mtype):
                    barrier.wait()
                    results[mtype] = guard(_Msg(mtype, data))

                threads = [threading.Thread(target=call, args=(m,))
                           for m in (topic, counterpart)]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join()
                if not any(results.values()):
                    both_false += 1
        finally:
            sys.setswitchinterval(old)
        self.assertEqual(both_false, 0)


class TestMirrorGuardSingleThread(unittest.TestCase):
    def test_behaviour_table(self):
        clk = {"t": 0.0}
        guard = NamespaceTranslator(window=1.0).new_mirror_guard(clock=lambda: clk["t"])
        a, b = "recognizer_loop:utterance", "ovos.utterance.handle"
        self.assertFalse(guard(_Msg(a, {"x": 1})))
        self.assertFalse(guard(_Msg(a, {"x": 1})))  # same topic twice
        self.assertTrue(guard(_Msg(b, {"x": 1})))  # counterpart in window
        clk["t"] = 5.0
        self.assertFalse(guard(_Msg(b, {"x": 1})))  # window over
        self.assertFalse(guard(_Bare()))  # unfingerprintable


if __name__ == "__main__":
    unittest.main()
