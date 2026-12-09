"""A template with no grammar character is its own sample set, without parsing."""
import unittest
from unittest import mock

from ovos_spec_tools import MalformedTemplate, expand, expansion, iter_expand
from ovos_spec_tools.expansion import OUTPUT_DIRECTION

PLAIN = [
    "quelle heure est il à montréal",
    "  quelle   heure est il\tà québec  ",
    "gaëtan veut savoir l'heure",
    "wie spät ist es in köln",
    "क्या समय हुआ है",
    "été à montréal",
    "what time is it",
]


class TestPlainSentence(unittest.TestCase):
    def setUp(self):
        expansion._SAMPLE_SETS.clear()
        self.addCleanup(expansion._SAMPLE_SETS.clear)

    def test_a_plain_sentence_is_its_normalized_self(self):
        for sentence in PLAIN:
            with self.subTest(sentence=sentence):
                expected = [" ".join(sentence.split())]
                self.assertEqual(expand(sentence), expected)
                self.assertEqual(list(iter_expand(sentence)), expected)
                self.assertEqual(expand(sentence, direction=OUTPUT_DIRECTION), expected)

    def test_a_plain_sentence_is_not_parsed(self):
        with mock.patch.object(expansion, "_iter_groups") as groups, \
                mock.patch.object(expansion, "_resolve_references") as references:
            self.assertEqual(expand("quelle heure est il à montréal"),
                             ["quelle heure est il à montréal"])
        groups.assert_not_called()
        references.assert_not_called()

    def test_a_template_with_grammar_is_still_parsed(self):
        self.assertEqual(expand("quelle heure est il à (montréal|québec)"),
                         ["quelle heure est il à montréal",
                          "quelle heure est il à québec"])
        self.assertEqual(expand("bonjour {name}"), ["bonjour {name}"])
        with self.assertRaises(MalformedTemplate):
            expand("bonjour gaëtan)")

    def test_an_empty_or_blank_line_still_raises(self):
        for blank in ("", "   ", "\t"):
            with self.subTest(blank=blank):
                with self.assertRaises(MalformedTemplate) as raised:
                    expand(blank)
                self.assertIn("yields an empty sample", str(raised.exception))

    def test_an_unknown_direction_still_raises_first(self):
        with self.assertRaises(ValueError):
            expand("bonjour gaëtan", direction="sideways")
        with self.assertRaises(ValueError):
            list(iter_expand("bonjour gaëtan", direction="sideways"))

    def test_a_plain_vocabulary_member_inlines_as_before(self):
        vocab = {"city": ["montréal", "  québec  "]}
        self.assertEqual(expand("météo à <city>", vocab),
                         ["météo à montréal", "météo à québec"])


if __name__ == "__main__":
    unittest.main()
