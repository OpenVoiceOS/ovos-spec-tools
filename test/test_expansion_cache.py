"""expand() keeps the sample sets of the vocabulary-free templates it expanded."""
import threading
import unittest
from unittest import mock

from ovos_spec_tools import MalformedTemplate, expand, expansion, iter_expand
from ovos_spec_tools.expansion import INPUT_DIRECTION, OUTPUT_DIRECTION, _SampleSetCache

FRENCH = "(quelle|quel) heure est il à (montréal|québec) [pour gaëtan]"


class TestExpansionCache(unittest.TestCase):
    def setUp(self):
        expansion._SAMPLE_SETS.clear()
        self.addCleanup(expansion._SAMPLE_SETS.clear)

    def _counting(self):
        """Patch the expander so the test sees how often it really runs."""
        real = expansion._iter_expand
        calls = []

        def counted(*args, **kwargs):
            calls.append(args[0])
            return real(*args, **kwargs)

        patcher = mock.patch.object(expansion, "_iter_expand", side_effect=counted)
        patcher.start()
        self.addCleanup(patcher.stop)
        return calls

    def test_second_expand_does_not_expand_again(self):
        calls = self._counting()
        first = expand(FRENCH)
        second = expand(FRENCH)
        self.assertEqual(first, second)
        self.assertEqual(len(calls), 1)
        self.assertIn("quelle heure est il à montréal pour gaëtan", first)
        self.assertEqual(len(first), 8)

    def test_each_call_gets_its_own_list(self):
        first = expand("turn (on|off) the light")
        first.append("something else")
        first[0] = "changed"
        self.assertEqual(expand("turn (on|off) the light"),
                         ["turn on the light", "turn off the light"])

    def test_vocabularies_are_never_kept(self):
        calls = self._counting()
        vocab = {"greeting": ["bonjour", "salut"]}
        self.assertEqual(expand("<greeting> gaëtan", vocab),
                         ["bonjour gaëtan", "salut gaëtan"])
        vocab["greeting"] = ["allô"]
        self.assertEqual(expand("<greeting> gaëtan", vocab), ["allô gaëtan"])
        # the members of a vocabulary are expanded too: count the template only
        self.assertEqual(calls.count("<greeting> gaëtan"), 2)

    def test_a_malformed_template_raises_every_time(self):
        for _ in range(2):
            with self.assertRaises(MalformedTemplate) as raised:
                expand("quelle heure (est il")
            self.assertIn("quelle heure (est il", str(raised.exception))

    def test_the_direction_is_part_of_the_key(self):
        template = "bonjour {first} {last}"
        self.assertEqual(expand(template, direction=OUTPUT_DIRECTION),
                         ["bonjour {first} {last}"])
        with self.assertRaises(MalformedTemplate):
            expand(template, direction=INPUT_DIRECTION)
        with self.assertRaises(MalformedTemplate):
            expand(template)

    def test_an_unknown_direction_still_raises(self):
        with self.assertRaises(ValueError):
            expand("bonjour", direction="sideways")
        expand("bonjour")
        with self.assertRaises(ValueError):
            expand("bonjour", direction="sideways")

    def test_iter_expand_reads_a_kept_sample_set(self):
        expected = expand(FRENCH)
        calls = self._counting()
        self.assertEqual(list(iter_expand(FRENCH)), expected)
        self.assertEqual(calls, [])

    def test_iter_expand_alone_keeps_nothing(self):
        list(iter_expand(FRENCH))
        self.assertIsNone(expansion._SAMPLE_SETS.get(FRENCH, INPUT_DIRECTION))

    def test_threads_get_the_same_samples(self):
        expected = expand(FRENCH)
        expansion._SAMPLE_SETS.clear()
        results = []

        def worker():
            for _ in range(50):
                results.append(expand(FRENCH))

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(results), 400)
        self.assertTrue(all(result == expected for result in results))


class TestSampleSetCacheBound(unittest.TestCase):
    def test_oldest_sets_leave_first(self):
        cache = _SampleSetCache(max_samples=8)
        cache.put("a", INPUT_DIRECTION, ["a1", "a2"])
        cache.put("b", INPUT_DIRECTION, ["b1", "b2"])
        cache.put("c", INPUT_DIRECTION, ["c1", "c2"])
        self.assertIsNotNone(cache.get("a", INPUT_DIRECTION))  # now the newest
        cache.put("d", INPUT_DIRECTION, ["d1", "d2"])
        cache.put("e", INPUT_DIRECTION, ["e1", "e2"])
        self.assertIsNone(cache.get("b", INPUT_DIRECTION))
        for kept in "acde":
            self.assertIsNotNone(cache.get(kept, INPUT_DIRECTION))

    def test_a_large_set_is_not_kept(self):
        cache = _SampleSetCache(max_samples=8)
        cache.put("big", INPUT_DIRECTION, ["1", "2", "3"])
        self.assertIsNone(cache.get("big", INPUT_DIRECTION))
        cache.put("small", INPUT_DIRECTION, ["1", "2"])
        self.assertEqual(cache.get("small", INPUT_DIRECTION), ("1", "2"))

    def test_clear(self):
        cache = _SampleSetCache(max_samples=8)
        cache.put("a", INPUT_DIRECTION, ["a1"])
        cache.clear()
        self.assertIsNone(cache.get("a", INPUT_DIRECTION))


if __name__ == "__main__":
    unittest.main()
