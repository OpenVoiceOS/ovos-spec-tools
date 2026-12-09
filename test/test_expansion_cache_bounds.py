"""The cache keeps no template that warned, checks direction first, and bounds characters."""
import logging
import threading

import pytest

from ovos_spec_tools import expand, expansion, iter_expand
from ovos_spec_tools.expansion import _SampleSetCache

WARNING_TEMPLATES = {
    "type prefix": "play {song:title} now",
    "single branch": "play (the) song now",
}


def _warnings(caplog):
    return [r for r in caplog.records if "§3.6" in r.getMessage()]


@pytest.mark.parametrize("template", WARNING_TEMPLATES.values(),
                         ids=WARNING_TEMPLATES.keys())
def test_expand_warns_on_every_call(template, caplog):
    caplog.set_level(logging.WARNING, logger="ovos_spec_tools.expansion")
    first = expand(template)
    second = expand(template)
    assert first == second
    assert len(_warnings(caplog)) == 2


@pytest.mark.parametrize("template", WARNING_TEMPLATES.values(),
                         ids=WARNING_TEMPLATES.keys())
def test_iter_expand_after_expand_warns_again(template, caplog):
    caplog.set_level(logging.WARNING, logger="ovos_spec_tools.expansion")
    expand(template)
    list(iter_expand(template))
    list(iter_expand(template))
    assert len(_warnings(caplog)) == 3


def test_template_without_warning_is_still_kept(caplog):
    caplog.set_level(logging.WARNING, logger="ovos_spec_tools.expansion")
    expand("play (a|b) song")
    assert expansion._SAMPLE_SETS.get("play (a|b) song", "input") is not None
    assert not _warnings(caplog)


@pytest.mark.parametrize("direction", [["input"], None, "sideways"])
@pytest.mark.parametrize("template", ["hi", "(a|b) c"])
def test_bad_direction_raises_value_error(template, direction):
    with pytest.raises(ValueError, match="direction must be one of"):
        expand(template, direction=direction)
    # Cached template: the check still runs before the lookup.
    expand(template)
    with pytest.raises(ValueError, match="direction must be one of"):
        expand(template, direction=direction)
    with pytest.raises(ValueError, match="direction must be one of"):
        list(iter_expand(template, direction=direction))


def test_iter_expand_raises_when_iterated_not_when_called():
    generator = iter_expand("hi", direction=["input"])
    with pytest.raises(ValueError):
        next(generator)


def test_long_lines_evict_by_characters():
    cache = _SampleSetCache(max_samples=1000, max_chars=1000)
    for index in range(10):
        cache.put(f"t{index}", "input", [f"{index}" * 100])
    # each entry costs 2 + 100 characters
    assert cache._chars <= 1000
    assert cache.get("t0", "input") is None
    assert cache.get("t9", "input") == ("9" * 100,)
    assert cache._held == len(cache._sets)


def test_entry_over_a_quarter_of_the_character_bound_is_not_kept():
    cache = _SampleSetCache(max_samples=1000, max_chars=1000)
    cache.put("big", "input", ["x" * 300])
    assert cache.get("big", "input") is None
    cache.put("fits", "input", ["x" * 240])
    assert cache.get("fits", "input") == ("x" * 240,)
    assert cache._chars == 4 + 240


def test_clear_resets_both_counters():
    cache = _SampleSetCache(max_samples=1000, max_chars=1000)
    cache.put("a b", "input", ["a b", "a c"])
    assert (cache._held, cache._chars) == (2, 3 + 6)
    cache.clear()
    assert (cache._held, cache._chars) == (0, 0)
    assert cache.get("a b", "input") is None


def test_counters_equal_a_recount_under_threads():
    cache = _SampleSetCache(max_samples=200, max_chars=3000)

    def work(worker):
        for index in range(400):
            size = 1 + (index + worker) % 5
            cache.put(f"w{worker} t{index}", "input",
                      [f"s{index} " + "z" * (index % 40)] * size)
            cache.get(f"w{worker} t{index // 2}", "input")

    threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    held = sum(len(v) for v in cache._sets.values())
    chars = sum(len(k[0]) + sum(map(len, v)) for k, v in cache._sets.items())
    assert (cache._held, cache._chars) == (held, chars)
    assert cache._held <= 200 and cache._chars <= 3000
    assert held > 0
