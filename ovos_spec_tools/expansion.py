"""Reference expander for OVOS-INTENT-1 — the Sentence Template Grammar.

This module is the reference implementation of the **Expander** conformance
role of OVOS-INTENT-1 version 2. It turns a *sentence template* into its
**sample set**: the finite set of sample sentences the template denotes.

The grammar has four tokens:

- literal words;
- ``(a|b|c)`` alternatives;
- ``[x]`` optional segments, equivalent to ``(x|)``;
- ``{name}`` named slots — opaque, carried through unchanged, never expanded.
  The double-brace form ``{{name}}`` is an **equivalent** spelling of the same
  named slot (OVOS-INTENT-1 §3.4): ``{name}`` and ``{{name}}`` denote the same
  slot, so a template may use either spelling and the resulting sample set is
  identical. A slot MAY also carry a **type prefix**, ``{type:name}`` /
  ``{{type:name}}`` (§3.4): the slot's name is still ``name``, and expansion
  emits every slot in its bare ``{name}`` form regardless of whether a prefix
  was written (§4.1), so a typed and an untyped template yield the identical
  sample set;
- ``<name>`` inline vocabulary references — replaced, before expansion, by a
  named slot-free vocabulary (OVOS-INTENT-1 §3.7).

Input is assumed to be already ASR-normalized (OVOS-INTENT-1 §2): lowercase,
alphanumeric word tokens separated by single spaces. This module does **not**
normalize; it expands.

Malformed templates (OVOS-INTENT-1 §3.6) raise :class:`MalformedTemplate`.

Three §3.6 forms are scoped by **direction** (§2): adjacent slots (``{a} {b}``),
which states its own reason — a matcher cannot delimit two touching values —
the slot-only template (``{a}``), which an input-direction template must
not be because it needs a literal word to anchor a match, and the repeated
slot name (``{a} and {a}``), which leaves open which span of the utterance the
one value is. All three hold for an
**input-direction** template only (``.intent``, ``.entity``, ``.voc``,
``.blacklist``, ``.required``). An **output-direction** template
(``.dialog``) is caller-filled and never matched (§5.1, §6), so ``expand``
accepts all three when it is called with ``direction="output"``. Every
other malformed form holds in both directions.
"""
from __future__ import annotations

import logging
import re
import threading
from collections import OrderedDict
from typing import Iterator, Dict, List, Optional, Sequence, Tuple

__all__ = ["expand", "iter_expand", "fold_double_braces",
          "strip_type_prefixes", "MalformedTemplate", "REGISTERED_TYPES",
          "DIRECTIONS", "INPUT_DIRECTION", "OUTPUT_DIRECTION",
          "INPUT_DIRECTION_ROLES", "BARE_PIPE_ROLES", "bare_pipe_reason"]

_log = logging.getLogger(__name__)


class _WarningCount(threading.local):
    """Per-thread count of the §3.6 warnings logged, so that ``expand`` can tell whether a template warned."""
    count = 0


_warnings = _WarningCount()

#: The five input-direction roles (OVOS-INTENT-1 §2): these are held to §2's
#: normalized form, which forbids the grammar metacharacters as literal input.
#: ``.required`` has the format of ``.blacklist`` (OVOS-INTENT-2 §4.5) and is
#: matched against the utterance in the same way, so it is input-direction too.
INPUT_DIRECTION_ROLES = (".intent", ".entity", ".voc", ".blacklist",
                         ".required")

#: The roles of the bare-pipe rule. ``.dialog`` is one of them although it is
#: output-direction: OVOS-INTENT-2 §4.2 makes each ``.dialog`` line a template
#: in which ``|`` is structural. ``.prompt`` is not a template (§4.4).
BARE_PIPE_ROLES = INPUT_DIRECTION_ROLES + (".dialog",)


def bare_pipe_reason(template: str) -> Optional[str]:
    """Why *template* is malformed for a BARE_PIPE_ROLES role, or None.

    OVOS-INTENT-1 §3.6: a ``|`` outside every ``( … )`` and ``[ … ]`` group is
    malformed. §3.2 gives the pipe a meaning inside a group only, and §2
    forbids the metacharacters as literal input. ``plata|argent`` means two
    lines or the group ``(plata|argent)``.

    A pipe inside ``{...}`` or ``<...>`` is not reported: the name rules
    (§3.4, §3.7) reject it.
    """
    depth = 0          # ( ) and [ ] nesting: a pipe in here separates branches
    in_name = 0        # { } and < >: another rule owns what is in here
    for char in template:
        if char in "([":
            depth += 1
        elif char in ")]":
            depth = max(0, depth - 1)
        elif char in "{<":
            in_name += 1
        elif char in "}>":
            in_name = max(0, in_name - 1)
        elif char == "|" and depth == 0 and in_name == 0:
            return ("a pipe outside a group is not a branch separator and "
                    "cannot be literal input: write two lines, or one group "
                    "(a|b) (OVOS-INTENT-1 §3.6; §2, §3.1, §3.2)")
    return None


def _check_bare_pipe(template: str) -> None:
    """Raise MalformedTemplate for a pipe outside a group (§3.6)."""
    reason = bare_pipe_reason(template)
    if reason is not None:
        raise MalformedTemplate(f"{template!r}: {reason}")


# The seven registered typed-slot types (OVOS-INTENT-1 §5.6). Closed set: a
# type outside it is unregistered and degrades to an untyped slot (§3.6).
REGISTERED_TYPES = ("number", "duration", "date", "color",
                    "language", "location", "timezone")

# A slot or vocabulary name: lowercase ASCII letters, digits, underscores;
# never beginning with a digit (OVOS-INTENT-1 §3.4).
_NAME_RE = re.compile(r"[a-z][a-z0-9_]*")
# A named-slot token and an inline-vocabulary-reference token. The interiors
# forbid the matching bracket so a malformed/nested token cannot be matched.
_SLOT_TOKEN_RE = re.compile(r"\{([^{}]*)\}")
_VOC_TOKEN_RE = re.compile(r"<([^<>]*)>")
# ``{{name}}`` (OVOS-INTENT-1 §3.4) is folded to ``{name}`` before any other
# parsing, so it is never read as ``{`` + ``{x}`` + ``}``.
_DOUBLE_SLOT_TOKEN_RE = re.compile(r"\{\{([^{}]*)\}\}")
# A well-formed `type:name` prefix. A malformed prefix (`number:`, `:x`,
# `a:b:c`) does not match, and `_check_names` rejects it.
_TYPE_PREFIX_RE = re.compile(r"\A([a-z][a-z0-9_]*):([a-z][a-z0-9_]*)\Z")
# Any character the grammar gives a meaning to (§3). A template without one is
# a plain sentence.
_GRAMMAR_CHAR_RE = re.compile(r"[()\[\]{}<>|]")
# Two named slots in a sample with only whitespace between them.
_ADJACENT_SLOTS_RE = re.compile(r"\}\s*\{")
# The two template directions of OVOS-INTENT-1 §2: `input` is a template an
# engine trains on and a matcher fills at match time (`.intent`, `.entity`,
# `.voc`, `.blacklist`, `.required`); `output` is a caller-filled template a
# renderer reads (`.dialog`). The §3.6 adjacent-slot rule states its own
# reason — "a matcher cannot tell where one slot's value ends and the next
# begins" — so it holds for the input direction only, and §3.6 scopes the
# slot-only and repeated-slot-name rules to the input direction in so many
# words. §5.1 fills an output-direction slot from the caller, one value per
# slot name, and nothing reads a value back out of the rendered text, so
# touching slots and a repeated name carry no ambiguity there. Every other
# §3.6 form is direction-neutral.
INPUT_DIRECTION = "input"
OUTPUT_DIRECTION = "output"
DIRECTIONS = (INPUT_DIRECTION, OUTPUT_DIRECTION)


class MalformedTemplate(ValueError):
    """A template that violates OVOS-INTENT-1 §3.6.

    Raised for unbalanced metacharacters, single-branch groups, empty samples,
    slot-only templates, adjacent slots, repeated slot names, and undefined or
    cyclic vocabulary references.
    """


def expand(template: str,
           vocabularies: Optional[Dict[str, Sequence[str]]] = None,
           *,
           direction: str = INPUT_DIRECTION) -> List[str]:
    """Expand a template to its sample set (OVOS-INTENT-1 §4).

    Args:
        template: a sentence template in the OVOS-INTENT-1 grammar.
        vocabularies: maps a vocabulary name to its members — a sequence of
            slot-free templates (the lines of a ``.voc``). Required only if
            ``template`` contains ``<name>`` references.
        direction: ``"input"`` (the default) for a template a matcher fills, or
            ``"output"`` for a caller-filled template a renderer reads (§2).
            The adjacent-slot, slot-only and repeated-slot-name rules of §3.6
            hold for the input direction only; every other malformed form
            holds in both.

    Returns:
        The sample set: distinct sample sentences, in first-seen order. Each
        is a single-spaced string of literal words and opaque ``{name}`` slots.

    Raises:
        MalformedTemplate: if the template (or a referenced vocabulary) is
            malformed per OVOS-INTENT-1 §3.6.
        ValueError: if ``direction`` is neither ``"input"`` nor ``"output"``.
    """
    if vocabularies or not isinstance(template, str):
        return _expand(template, dict(vocabularies or {}), (), direction=direction)
    _check_direction(direction)
    known = _SAMPLE_SETS.get(template, direction)
    if known is not None:
        return list(known)
    warned = _warnings.count
    samples = _expand(template, {}, (), direction=direction)
    if _warnings.count == warned:
        # A template that logged a §3.6 warning is not kept, so that every
        # call logs it.
        _SAMPLE_SETS.put(template, direction, samples)
    return samples


class _SampleSetCache:
    """The sample sets of the vocabulary-free templates expanded last.

    One process expands the same template line several times while a skill
    loads: the skill checks it, then the intent engines that receive it
    expand it again. The sample set depends only on the template and the
    direction, so it is kept and handed out as a new list each time.

    Bounded twice, oldest first out: by the number of samples it holds and by
    the number of characters (each template and each sample). A template that
    raised is not kept: it raises again, with the same message.
    """

    def __init__(self, max_samples: int, max_chars: int = 16_000_000):
        self.max_samples = max_samples
        self.max_chars = max_chars
        self._sets: OrderedDict[tuple[str, str], tuple[str, ...]] = OrderedDict()
        self._held = 0
        self._chars = 0
        self._lock = threading.Lock()

    def get(self, template: str, direction: str) -> tuple[str, ...] | None:
        """The kept sample set of ``template``, or None."""
        key = (template, direction)
        with self._lock:
            samples = self._sets.get(key)
            if samples is not None:
                self._sets.move_to_end(key)
            return samples

    def put(self, template: str, direction: str, samples: list[str]) -> None:
        """Keep ``samples``, unless they alone would fill more than a quarter of a bound."""
        chars = len(template) + sum(map(len, samples))
        if len(samples) > self.max_samples // 4 or chars > self.max_chars // 4:
            return
        key = (template, direction)
        with self._lock:
            if key in self._sets:
                return
            self._sets[key] = tuple(samples)
            self._held += len(samples)
            self._chars += chars
            while self._held > self.max_samples or self._chars > self.max_chars:
                (old, _), dropped = self._sets.popitem(last=False)
                self._held -= len(dropped)
                self._chars -= len(old) + sum(map(len, dropped))

    def clear(self) -> None:
        """Forget every kept sample set."""
        with self._lock:
            self._sets.clear()
            self._held = 0
            self._chars = 0


#: At most 100,000 samples and 16,000,000 characters (template keys and
#: samples), about 16 to 64 MB of text depending on the script.
_SAMPLE_SETS = _SampleSetCache(max_samples=100_000)


def _expand(template: str,
            vocabularies: Dict[str, Sequence[str]],
            stack: Tuple[str, ...],
            *,
            direction: str = INPUT_DIRECTION) -> List[str]:
    """Expand ``template``; ``stack`` is the chain of vocabularies being
    resolved, for cycle detection."""
    return list(_iter_expand(template, vocabularies, stack,
                             direction=direction))


def iter_expand(template: str,
                vocabularies: Optional[Dict[str, Sequence[str]]] = None,
                *,
                direction: str = INPUT_DIRECTION) -> Iterator[str]:
    """The samples that :func:`expand` returns, in the same order, one at a time (OVOS-INTENT-1 §4).

    The product is not built in memory, so the first N samples of a large
    template (``itertools.islice``) cost N. A malformed template raises before
    the first sample, and a malformed sample raises when it is reached.
    A template that :func:`expand` already expanded is read from its kept
    sample set.
    """
    if not vocabularies and isinstance(template, str):
        _check_direction(direction)
        known = _SAMPLE_SETS.get(template, direction)
        if known is not None:
            yield from known
            return
    yield from _iter_expand(template, dict(vocabularies or {}), (),
                            direction=direction)


def _iter_expand(template: str,
                 vocabularies: Dict[str, Sequence[str]],
                 stack: Tuple[str, ...],
                 *,
                 direction: str = INPUT_DIRECTION) -> Iterator[str]:
    _check_direction(direction)
    if not isinstance(template, str):
        raise MalformedTemplate(f"template must be a string, got {type(template)!r}")
    if not _GRAMMAR_CHAR_RE.search(template):
        # A plain sentence (most lines an engine receives are already
        # expanded samples) is its own sample set: no token to parse, so only
        # the §4.1 whitespace rule and the §3.6 sample checks apply.
        sentence = " ".join(template.split())
        _check_sample(sentence, template, direction=direction)
        yield sentence
        return
    # §3.4: fold ``{{name}}`` first, so that every check sees one slot form.
    template = fold_double_braces(template)
    template = strip_type_prefixes(template)
    _check_balanced(template)
    _check_names(template)
    _check_bare_pipe(template)
    if (direction == INPUT_DIRECTION
            and _SLOT_TOKEN_RE.fullmatch(template.strip())):
        raise MalformedTemplate(
            f"slot-only template {template!r}: a template must carry at least "
            f"one literal word")
    resolved = _resolve_references(template, vocabularies, stack,
                                   direction=direction)
    converted = _convert_optionals(resolved)
    folded = _fold_single_branch_groups(converted)
    seen = set()
    for sentence in _iter_groups(folded):
        sentence = " ".join(sentence.split())  # normalize whitespace (§4.1)
        if sentence in seen:  # remove duplicates (§4.1)
            continue
        seen.add(sentence)
        _check_sample(sentence, template, direction=direction)
        yield sentence


def fold_double_braces(template: str) -> str:
    """Fold every ``{{name}}`` to ``{name}`` (§3.4).

    The interior is kept verbatim, for the §3.4 name check to reject when it
    is malformed.
    """
    return _DOUBLE_SLOT_TOKEN_RE.sub(lambda m: "{" + m.group(1) + "}", template)


def strip_type_prefixes(template: str) -> str:
    """Fold every ``{type:name}`` to ``{name}`` (§3.4, §4.1). Run it after :func:`fold_double_braces`.

    A type outside :data:`REGISTERED_TYPES` is also stripped, with a warning
    (§3.6). A malformed prefix is left for :func:`_check_names` to reject.
    """
    def _fold(match: "re.Match[str]") -> str:
        content = match.group(1)
        prefix = _TYPE_PREFIX_RE.match(content)
        if prefix is None:
            return match.group(0)
        slot_type, name = prefix.groups()
        if slot_type not in REGISTERED_TYPES:
            _warnings.count += 1
            _log.warning(
                "OVOS-INTENT-1 §3.6: unregistered type prefix %r on slot "
                "{%s}; degrading to the untyped slot {%s}",
                slot_type, content, name)
        return "{" + name + "}"

    return _SLOT_TOKEN_RE.sub(_fold, template)


def _check_balanced(template: str) -> None:
    """Reject unbalanced or malformed metacharacters (§3.6)."""
    # `{name}` and `<name>` are flat tokens — they do not nest. Strip every
    # well-formed token; any bracket left behind is unbalanced or nested.
    residue = _SLOT_TOKEN_RE.sub(" ", template)
    if "{" in residue or "}" in residue:
        raise MalformedTemplate(
            f"unbalanced or nested braces in template {template!r}")
    residue = _VOC_TOKEN_RE.sub(" ", residue)
    if "<" in residue or ">" in residue:
        raise MalformedTemplate(
            f"unbalanced or nested angle brackets in template {template!r}")

    # `(...)` and `[...]` nest; check with a stack.
    opener = {")": "(", "]": "["}
    stack: List[str] = []
    for char in template:
        if char in "([":
            stack.append(char)
        elif char in ")]":
            if not stack or stack[-1] != opener[char]:
                raise MalformedTemplate(
                    f"unbalanced metacharacters in template {template!r}")
            stack.pop()
    if stack:
        raise MalformedTemplate(
            f"unbalanced metacharacters in template {template!r}")


def _check_names(template: str) -> None:
    """Reject slot or vocabulary names outside the §3.4 charset."""
    for match in _SLOT_TOKEN_RE.finditer(template):
        if not _NAME_RE.fullmatch(match.group(1)):
            raise MalformedTemplate(
                f"invalid slot name {{{match.group(1)}}}: a name is lowercase "
                f"letters, digits and underscores, not beginning with a digit")
    for match in _VOC_TOKEN_RE.finditer(template):
        if not _NAME_RE.fullmatch(match.group(1)):
            raise MalformedTemplate(
                f"invalid vocabulary name <{match.group(1)}>: a name is "
                f"lowercase letters, digits and underscores, not beginning "
                f"with a digit")


def _resolve_references(template: str,
                        vocabularies: Dict[str, Sequence[str]],
                        stack: Tuple[str, ...],
                        direction: str = INPUT_DIRECTION) -> str:
    """Resolve every ``<name>`` (§4.1 step 1), recursively, leftmost first."""
    while True:
        match = _VOC_TOKEN_RE.search(template)
        if match is None:
            return template
        name = match.group(1)

        if name in stack:
            raise MalformedTemplate(
                f"cyclic vocabulary reference <{name}> "
                f"(chain: {' -> '.join(stack + (name,))})")
        if name not in vocabularies:
            raise MalformedTemplate(f"undefined vocabulary reference <{name}>")

        members: List[str] = []
        for member_template in vocabularies[name]:
            for member in _expand(member_template, vocabularies,
                                  stack + (name,), direction=direction):
                if "{" in member or "}" in member:
                    raise MalformedTemplate(
                        f"vocabulary <{name}> is not slot-free: member "
                        f"{member!r} contains a named slot")
                if member not in members:
                    members.append(member)
        if not members:
            raise MalformedTemplate(f"empty vocabulary <{name}>")

        # A single-member vocabulary substitutes its bare member; two or more
        # substitute as an alternatives group.
        if len(members) == 1:
            substitution = members[0]
        else:
            substitution = "(" + "|".join(members) + ")"
        template = template[:match.start()] + substitution + template[match.end():]


def _convert_optionals(template: str) -> str:
    """Replace every ``[x]`` with ``(x|)`` (§4.1 step 2)."""
    while "[" in template:
        open_idx = template.rfind("[")
        close_idx = template.find("]", open_idx)
        inner = template[open_idx + 1:close_idx]
        template = (template[:open_idx] + "(" + inner + "|)"
                    + template[close_idx + 1:])
    return template


def _fold_single_branch_groups(template: str) -> str:
    """Fold every single-branch group to its bare branch, with a warning (§3.6): ``(word)`` is ``word``.

    Groups nest (§3.5), so folding runs bottom-up. It runs before any group
    is expanded, so each occurrence warns once.
    """
    output: List[str] = []
    stack: List[List[str]] = []
    current = output
    for char in template:
        if char == "(":
            stack.append(current)
            current = []
        elif char == ")":
            inner = "".join(current)
            current = stack.pop()
            if "|" in inner:
                current.append("(" + inner + ")")
            elif inner.strip() == "":
                raise MalformedTemplate(
                    f"empty group ({inner}) is malformed (OVOS-INTENT-1 "
                    f"§3.6): its one branch is the empty string, so the "
                    f"group expresses no choice at all")
            else:
                _warnings.count += 1
                _log.warning(
                    "OVOS-INTENT-1 §3.6: single-branch group (%s) is "
                    "degenerate; treating as the bare branch %r", inner, inner)
                current.append(inner)
        else:
            current.append(char)
    return "".join(output)


def _iter_groups(template: str) -> Iterator[str]:
    """Yield every ``(...)`` group combination lazily, product order.

    Every group reaching this point already has two or more branches —
    :func:`_fold_single_branch_groups` folds the degenerate ones first.
    """
    open_idx = template.rfind("(")
    if open_idx == -1:
        yield template
        return
    close_idx = template.find(")", open_idx)
    inner = template[open_idx + 1:close_idx]
    prefix = template[:open_idx]
    suffix = template[close_idx + 1:]
    for branch in inner.split("|"):
        yield from _iter_groups(prefix + branch + suffix)


def _check_direction(direction: str) -> None:
    """Reject a direction that is neither of the two of §2."""
    if direction not in DIRECTIONS:
        raise ValueError(
            f"direction must be one of {DIRECTIONS}, got {direction!r}")


def _check_sample(sentence: str, template: str, *,
                  direction: str = INPUT_DIRECTION) -> None:
    """Reject a sample that is malformed per §3.6.

    The adjacent-slot form and the repeated-slot-name form are skipped in the
    output direction: each exists because an engine returns one value per slot
    name from the utterance, and an output-direction template is
    caller-filled and never matched (§2, §5.1, §6). The caller gives one value
    per name and every occurrence of the name takes it.
    """
    if sentence == "":
        raise MalformedTemplate(
            f"template {template!r} yields an empty sample")
    if direction == INPUT_DIRECTION and _ADJACENT_SLOTS_RE.search(sentence):
        raise MalformedTemplate(
            f"adjacent slots in sample {sentence!r} of template {template!r}: "
            f"a literal word must separate any two slots")
    names = _SLOT_TOKEN_RE.findall(sentence)
    if direction == INPUT_DIRECTION and len(names) != len(set(names)):
        raise MalformedTemplate(
            f"repeated slot name in sample {sentence!r} of template "
            f"{template!r}: each slot is defined once per sample")


def inline_keywords(
    template: str,
    vocabularies: Dict[str, Sequence[str]] | None = None,
    *,
    max_values: Optional[int] = None,
) -> str:
    """Inline each ``<keyword>`` reference as a ``(v1|v2|…)`` group and return the template.

    This is OVOS-INTENT-1 §4.1 step 1 alone, for engines such as Padatious
    that expand the template themselves. It does no §3.6 validation, and a
    keyword that ``vocabularies`` does not hold becomes literal text. Use
    :func:`expand` for the validated sample set.

    Raises MalformedTemplate for a reference cycle (§4.1), and for a keyword
    with more than ``max_values`` values: §4.3 permits a limit that refuses,
    not one that truncates. ``None`` inlines every value.

    >>> inline_keywords("<turn_on> [the] {name}",
    ...                 {"turn_on": ["turn on", "switch on"]})
    '(turn on|switch on) [the] {name}'
    """
    if not vocabularies:
        return template
    return _inline_keywords(template, vocabularies, max_values, ())


def _inline_keywords(template: str,
                     vocabularies: Dict[str, Sequence[str]],
                     max_values: Optional[int],
                     stack: Tuple[str, ...]) -> str:
    """Resolve ``<name>`` references recursively, leftmost first, with cycle
    detection (OVOS-INTENT-1 §4.1). ``stack`` is the chain of references being
    resolved; a name already on it is a cycle and is rejected."""
    while True:
        match = _VOC_TOKEN_RE.search(template)
        if match is None:
            return template
        name = match.group(1)

        if name in stack:
            raise MalformedTemplate(
                f"cyclic vocabulary reference <{name}> "
                f"(chain: {' -> '.join(stack + (name,))})")

        vals = vocabularies.get(name)
        if not vals:
            # Lenient: an unknown keyword becomes literal text. Continue past
            # it, so that the scan ends.
            template = (template[:match.start()] + name
                        + template[match.end():])
            continue

        if max_values is not None and len(vals) > max_values:
            raise MalformedTemplate(
                f"vocabulary <{name}> has {len(vals)} values, exceeding the "
                f"max_values bound of {max_values} (OVOS-INTENT-1 §4.3: a limit "
                f"is enforced by refusing, not by truncating)")

        resolved_vals = [
            _inline_keywords(v, vocabularies, max_values, stack + (name,))
            for v in vals
        ]
        substitution = "(" + "|".join(resolved_vals) + ")"
        template = (template[:match.start()] + substitution
                    + template[match.end():])
