"""The keyword intent model of OVOS-INTENT-4 §5: :class:`IntentBuilder` and :class:`Intent`.

The classes hold the structure of a keyword intent: the vocabulary names that
are required, optional, one-of or excluded. They have no matching logic and no
``adapt`` dependency. A producer inlines the samples of each vocabulary when it
builds the ``ovos.intent.register.keyword`` payload (§5.1).

The API is source-compatible with the ``ovos-workshop`` classes of the same names.
"""
from __future__ import annotations

import logging
import math
import re
from functools import lru_cache
from numbers import Real
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ovos_spec_tools.expansion import REGISTERED_TYPES

_log = logging.getLogger(__name__)

__all__ = [
    "Intent",
    "IntentBuilder",
    "MalformedIntent",
    "MalformedTypedSlots",
    "drop_unregistered_typed_slots",
    "open_intent_envelope",
    "validate_typed_slots",
    "voc_match",
]

# OVOS-INTENT-1 §5.6 `date`: an RFC 3339 timestamp. RFC 3339 literals are
# case-insensitive, so `t` and `z` are accepted.
_RFC3339_RE = re.compile(
    r"\A\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(\.\d+)?([Zz]|[+-]\d{2}:\d{2})\Z")
# `color`'s `hex` field (§5.6): a lowercase `#rrggbb` string.
_HEX_COLOR_RE = re.compile(r"\A#[0-9a-f]{6}\Z")
# `location`'s `kind` field (§5.6): a place is a city, a country or a region.
_LOCATION_KINDS = ("city", "country", "region")
# `language`'s `code` field (§5.6): a well-formed BCP-47 tag in lowercase. No
# registry is consulted, because the registries of producer and consumer differ.
_BCP47_RE = re.compile(r"\A([a-z]{2,8}|x)(-[a-z0-9]{1,8})*\Z")
# `timezone`'s `tz` field (§5.6): the shape of an IANA zone name. The zone
# table is not consulted, because the tzdata of producer and consumer differ.
_IANA_TZ_RE = re.compile(r"\A[A-Z][A-Za-z0-9_+-]*(?:/[A-Z][A-Za-z0-9._+-]*)*\Z")


class MalformedTypedSlots(ValueError):
    """A ``data.typed_slots`` map that breaks OVOS-INTENT-1 §5.6."""

# A keyword role entry as the legacy adapt/workshop classes stored it:
# ``(entity_type, attribute_name)`` for required/optional, a bare entity type
# for excludes, and a tuple of entity types for each one_of group.
RoleEntry = Tuple[str, str]


class MalformedIntent(ValueError):
    """A keyword intent that breaks OVOS-INTENT-3 §4.2.

    It has no ``required`` and no ``one-of`` constraint, or it lists one
    vocabulary under two roles.
    """


class Intent:
    """A keyword intent definition: a name and four role lists (OVOS-INTENT-4 §5.2). It has no matching logic.

    - ``requires``: ``[(entity_type, attribute_name)]``, each must occur.
    - ``at_least_one``: ``[(entity_type, ...)]``, one member of each group must occur.
    - ``optional``: ``[(entity_type, attribute_name)]``, captured when present.
    - ``excludes``: ``[entity_type]``, any occurrence suppresses the match.

    ``requires`` and ``optional`` also accept a bare ``entity_type``, and
    ``excludes`` also accepts a pair.
    """

    def __init__(self, name: str = "",
                 requires: Optional[Sequence] = None,
                 at_least_one: Optional[Sequence] = None,
                 optional: Optional[Sequence] = None,
                 excludes: Optional[Sequence] = None):
        self.name = name
        self.requires: List[RoleEntry] = [self._as_pair(r)
                                          for r in (requires or [])]
        self.at_least_one: List[Tuple[str, ...]] = [tuple(self._as_name(e)
                                                          for e in group)
                                                    for group in
                                                    (at_least_one or [])]
        self.optional: List[RoleEntry] = [self._as_pair(o)
                                         for o in (optional or [])]
        self.excludes: List[str] = [self._as_name(e) for e in (excludes or [])]

    @staticmethod
    def _as_pair(entry) -> RoleEntry:
        """``entry`` as ``(entity_type, attribute_name)``. A bare string names both."""
        if isinstance(entry, str):
            return (entry, entry)
        entity_type, attribute_name = entry[0], entry[1]
        return (entity_type, attribute_name or entity_type)

    @staticmethod
    def _as_name(entry) -> str:
        """Reduce an entry to its bare entity-type name."""
        if isinstance(entry, str):
            return entry
        return entry[0]

    # -- OVOS-INTENT-3 §4.2 well-formedness ----------------------------------

    def validate(self) -> "Intent":
        """Raise MalformedIntent for an intent that breaks OVOS-INTENT-3 §4.2, else return ``self``.

        §4.2 requires at least one ``required`` or ``one-of`` constraint, and
        each vocabulary under at most one role.
        """
        if not self.requires and not self.at_least_one:
            raise MalformedIntent(
                f"keyword intent {self.name!r} declares no required and no "
                "one-of constraint — it has nothing that must be present "
                "(OVOS-INTENT-3 §4.2)")

        # A one-of vocabulary counts once, in however many groups it is.
        roles: Dict[str, set] = {}
        for name, _ in self.requires:
            roles.setdefault(name, set()).add("required")
        for name, _ in self.optional:
            roles.setdefault(name, set()).add("optional")
        for group in self.at_least_one:
            for name in group:
                roles.setdefault(name, set()).add("one_of")
        for name in self.excludes:
            roles.setdefault(name, set()).add("excluded")
        clashes = {name: sorted(r) for name, r in roles.items() if len(r) > 1}
        if clashes:
            detail = "; ".join(f"{name!r} under {roles}"
                               for name, roles in sorted(clashes.items()))
            raise MalformedIntent(
                f"keyword intent {self.name!r} lists a vocabulary under more "
                f"than one role — {detail} (OVOS-INTENT-3 §4.2)")
        return self

    # -- OVOS-INTENT-4 §5 emission -------------------------------------------

    @staticmethod
    def _descriptor(name: str,
                    samples: Optional[Dict[str, List[str]]]) -> Dict[str, Any]:
        """The §5.1 descriptor of vocabulary ``name``, with its ``samples`` when the map has them."""
        descriptor: Dict[str, Any] = {"name": name}
        if samples and name in samples:
            descriptor["samples"] = list(samples[name])
        return descriptor

    def to_keyword_payload(self, skill_id: Optional[str] = None,
                           lang: Optional[str] = None,
                           samples: Optional[Dict[str, List[str]]] = None
                           ) -> Dict[str, Any]:
        """The OVOS-INTENT-4 §5.2 keyword registration payload.

        The four role keys ``required``, ``optional``, ``one_of`` and
        ``excluded`` are always present (§5.2). ``skill_id`` and ``lang``
        (§3.2) are included when given. ``samples`` maps a vocabulary name to
        its expanded samples. Without it a descriptor holds the name only, and
        the producer inlines the samples (§5.1).

        A malformed intent (OVOS-INTENT-3 §4.2) logs a warning and is still emitted.
        """
        try:
            self.validate()
        except MalformedIntent as err:
            _log.warning("emitting register payload for malformed intent %r "
                         "(OVOS-INTENT-3 §4.2): %s", self.name, err)
        payload: Dict[str, Any] = {}
        if skill_id is not None:
            payload["skill_id"] = skill_id
        payload["intent_name"] = self.name
        if lang is not None:
            payload["lang"] = lang
        payload["required"] = [self._descriptor(t, samples)
                               for t, _ in self.requires]
        payload["optional"] = [self._descriptor(t, samples)
                               for t, _ in self.optional]
        payload["one_of"] = [[self._descriptor(t, samples) for t in group]
                             for group in self.at_least_one]
        payload["excluded"] = [self._descriptor(t, samples)
                               for t in self.excludes]
        return payload

    def __repr__(self) -> str:
        return (f"Intent(name={self.name!r}, requires={self.requires!r}, "
                f"at_least_one={self.at_least_one!r}, "
                f"optional={self.optional!r}, excludes={self.excludes!r})")

    def __eq__(self, other) -> bool:
        if not isinstance(other, Intent):
            return NotImplemented
        return (self.name == other.name and
                self.requires == other.requires and
                self.at_least_one == other.at_least_one and
                self.optional == other.optional and
                self.excludes == other.excludes)


class IntentBuilder:
    """Fluent builder of a keyword :class:`Intent`, source-compatible with the ``adapt`` ``IntentBuilder``.

    Example:
        >>> intent = (IntentBuilder("SetBrightness")
        ...           .require("Set")
        ...           .require("Brightness")
        ...           .one_of("Up", "Down")
        ...           .optionally("Politely")
        ...           .exclude("Question")
        ...           .build())
        >>> intent.to_keyword_payload()["required"]
        [{'name': 'Set'}, {'name': 'Brightness'}]
    """

    def __init__(self, intent_name: str):
        self.name = intent_name
        self.requires: List[RoleEntry] = []
        self.at_least_one: List[Tuple[str, ...]] = []
        self.optional: List[RoleEntry] = []
        self.excludes: List[str] = []

    def require(self, entity_type: str, attribute_name: Optional[str] = None,
                optional: bool = False) -> "IntentBuilder":
        """Require a vocabulary. ``attribute_name`` defaults to ``entity_type``.

        ``optional=True`` is :meth:`optionally`, as in the legacy signature.
        """
        if not attribute_name:
            attribute_name = entity_type
        if optional:
            self.optional.append((entity_type, attribute_name))
        else:
            self.requires.append((entity_type, attribute_name))
        return self

    def optionally(self, entity_type: str,
                   attribute_name: Optional[str] = None) -> "IntentBuilder":
        """Capture a vocabulary when it is present (OVOS-INTENT-4 §5.2 ``optional``)."""
        if not attribute_name:
            attribute_name = entity_type
        self.optional.append((entity_type, attribute_name))
        return self

    def one_of(self, *args: str) -> "IntentBuilder":
        """Require at least one of the given vocabularies (§5.2 ``one_of``). Each call adds one group."""
        self.at_least_one.append(tuple(args))
        return self

    def exclude(self, entity_type: str) -> "IntentBuilder":
        """Forbid a vocabulary (§5.2 ``excluded``)."""
        self.excludes.append(entity_type)
        return self

    def build(self) -> Intent:
        """The accumulated roles as an :class:`Intent`.

        A malformed intent (OVOS-INTENT-3 §4.2) logs a warning and is still returned.
        """
        intent = Intent(self.name, self.requires, self.at_least_one,
                        self.optional, self.excludes)
        try:
            intent.validate()
        except MalformedIntent as err:
            _log.warning("built intent %r is malformed per OVOS-INTENT-3 "
                         "§4.2: %s", self.name, err)
        return intent


def open_intent_envelope(message) -> Intent:
    """The :class:`Intent` in ``message.data``, or in a raw dict.

    It reads the legacy keys (``name``, ``requires``, ``at_least_one``,
    ``optional``, ``excludes``) and the OVOS-INTENT-4 §5.2 wire keys
    (``intent_name``, ``required``, ``one_of``, ``optional``, ``excluded``).
    Of a §5.2 descriptor it keeps the ``name`` only.
    """
    data = getattr(message, "data", None)
    if data is None:
        data = message

    name = data.get("name") or data.get("intent_name") or ""

    def _names(role) -> List[str]:
        out = []
        for entry in role or []:
            if isinstance(entry, dict):
                out.append(entry.get("name"))
            elif isinstance(entry, str):
                out.append(entry)
            else:  # (entity_type, attribute_name)
                out.append(entry[0])
        return out

    requires = data.get("requires")
    if requires is None:
        requires = _names(data.get("required"))

    optional = data.get("optional")
    # legacy `optional` is already pairs; §5.2 `optional` is descriptors
    if optional and isinstance(optional[0], dict):
        optional = _names(optional)

    excludes = data.get("excludes")
    if excludes is None:
        excludes = _names(data.get("excluded"))

    at_least_one = data.get("at_least_one")
    if at_least_one is None:
        # §5.2 `one_of`: list of groups, each a list of descriptors.
        at_least_one = [_names(group) for group in data.get("one_of") or []]

    return Intent(name, requires, at_least_one, optional, excludes)


@lru_cache(maxsize=32)
def _static_locale_resources(skill_locale: str,
                             core_locale: Optional[str]) -> "LocaleResources":
    """A shared :class:`LocaleResources` for installed locale trees.

    Construction expands every resource file, and skill and core trees do not
    change while the process runs. A user-override tree is live, so a call
    with one does not come here.
    """
    from ovos_spec_tools.resources import LocaleResources

    return LocaleResources(skill_locale=skill_locale, core_locale=core_locale)


def voc_match(utterance: str, voc_name: str, lang: str,
              locale, *,
              exact: bool = False,
              strip_diacritics: bool = True,
              strip_punct: bool = True) -> bool:
    """True when a sample of ``<voc_name>.voc`` in ``lang`` matches ``utterance`` (OVOS-INTENT-2 §4.3, whole words).

    A sample ``yes`` matches ``"yes, please"`` and not ``"yesterday"``. A
    resource that does not exist for the language gives False.

    Args:
        locale: a :class:`~ovos_spec_tools.resources.LocaleResources`, a
            ``locale/`` directory, or a sequence of directories in the order
            user, skill, core. One directory is a skill tree: it is loaded
            once per process and shared between calls. To read a live tree,
            give it first in a sequence (the user slot) or pass a
            ``LocaleResources``.
        exact: require equality after normalization, not containment.
    """
    from ovos_spec_tools.resources import LocaleResources

    if isinstance(locale, LocaleResources):
        resources = locale
    elif isinstance(locale, (str, bytes)) or hasattr(locale, "__fspath__"):
        resources = _static_locale_resources(str(locale), None)
    else:  # a sequence of locale dirs, highest precedence first
        dirs = [str(p) for p in locale]
        if not dirs:
            return False
        if len(dirs) == 1:
            resources = _static_locale_resources(dirs[0], None)
        else:
            # A user-override tree is kept live, so it is never shared.
            resources = LocaleResources(
                user_locale=dirs[0],
                skill_locale=dirs[1],
                core_locale=dirs[2] if len(dirs) > 2 else None)
    return resources.voc_match(
        utterance, voc_name, lang, exact=exact,
        strip_diacritics=strip_diacritics, strip_punct=strip_punct)


def _validate_typed_slot_value(slot_type: str, value: Any) -> None:
    """Check ``value`` against the §5.6 normalized-value form for ``slot_type``."""
    if slot_type in ("number", "duration"):
        # Python's `json` parses `NaN` and `Infinity` to floats. JSON has no
        # such numbers.
        if isinstance(value, bool) or not isinstance(value, Real) or \
                not math.isfinite(value):
            raise MalformedTypedSlots(
                f"{slot_type!r} entry value {value!r} is not a JSON number "
                f"(OVOS-INTENT-1 §5.6)")
    elif slot_type == "date":
        if not isinstance(value, str) or not _RFC3339_RE.match(value):
            raise MalformedTypedSlots(
                f"'date' entry value {value!r} is not an RFC 3339 timestamp "
                f"(OVOS-INTENT-1 §5.6)")
    elif slot_type == "color":
        if not isinstance(value, dict) or set(value) != {"hex", "name"}:
            raise MalformedTypedSlots(
                f"'color' entry value {value!r} must be an object with "
                f"exactly the keys 'hex' and 'name' (OVOS-INTENT-1 §5.6)")
        if not isinstance(value["hex"], str) or not _HEX_COLOR_RE.match(value["hex"]):
            raise MalformedTypedSlots(
                f"'color' entry hex {value['hex']!r} is not a lowercase "
                f"'#rrggbb' string (OVOS-INTENT-1 §5.6)")
        if value["name"] is not None and not isinstance(value["name"], str):
            raise MalformedTypedSlots(
                f"'color' entry name {value['name']!r} must be a string or "
                f"null (OVOS-INTENT-1 §5.6)")
    elif slot_type == "language":
        if not isinstance(value, dict) or set(value) != {"code", "name"}:
            raise MalformedTypedSlots(
                f"'language' entry value {value!r} must be an object with "
                f"exactly the keys 'code' and 'name' (OVOS-INTENT-1 §5.6)")
        if not isinstance(value["code"], str) or \
                not _BCP47_RE.match(value["code"]):
            raise MalformedTypedSlots(
                f"'language' entry code {value['code']!r} must be a "
                f"well-formed BCP-47 tag in lowercase (OVOS-INTENT-1 §5.6)")
        if value["name"] is not None and not isinstance(value["name"], str):
            raise MalformedTypedSlots(
                f"'language' entry name {value['name']!r} must be a string "
                f"or null (OVOS-INTENT-1 §5.6)")
    elif slot_type == "location":
        if not isinstance(value, dict) or set(value) != {"name", "kind"}:
            raise MalformedTypedSlots(
                f"'location' entry value {value!r} must be an object with "
                f"exactly the keys 'name' and 'kind' (OVOS-INTENT-1 §5.6)")
        if not isinstance(value["name"], str) or not value["name"]:
            raise MalformedTypedSlots(
                f"'location' entry name {value['name']!r} must be a "
                f"non-empty string (OVOS-INTENT-1 §5.6)")
        if value["kind"] is not None and value["kind"] not in _LOCATION_KINDS:
            raise MalformedTypedSlots(
                f"'location' entry kind {value['kind']!r} must be one of "
                f"{_LOCATION_KINDS} or null (OVOS-INTENT-1 §5.6)")
    elif slot_type == "timezone":
        if not isinstance(value, dict) or set(value) != {"tz"}:
            raise MalformedTypedSlots(
                f"'timezone' entry value {value!r} must be an object with "
                f"exactly the key 'tz' (OVOS-INTENT-1 §5.6)")
        if not isinstance(value["tz"], str) or not _IANA_TZ_RE.match(value["tz"]):
            raise MalformedTypedSlots(
                f"'timezone' entry tz {value['tz']!r} does not have the shape "
                f"of an IANA zone name (OVOS-INTENT-1 §5.6). The zone table "
                f"itself is not consulted here")


def validate_typed_slots(typed_slots: Dict[str, List[Dict[str, Any]]]) -> None:
    """Raise MalformedTypedSlots for a ``data.typed_slots`` map that breaks OVOS-INTENT-1 §5.6.

    - Each key is a registered type (:data:`~ovos_spec_tools.expansion.REGISTERED_TYPES`).
    - The list of a type is not empty. A map with no types is valid.
    - Each entry has exactly ``span`` (``[start, end]`` integers with
      ``start <= end``), ``surface`` (a string) and ``value`` (the normalized
      form of its type).
    - Two ``timezone`` entries do not share both ``span`` and ``surface``.
    """
    for slot_type, entries in typed_slots.items():
        if slot_type not in REGISTERED_TYPES:
            raise MalformedTypedSlots(
                f"typed_slots key {slot_type!r} is not a registered type; "
                f"registered types are {REGISTERED_TYPES} (OVOS-INTENT-1 §5.6)")
        if not entries:
            raise MalformedTypedSlots(
                f"typed_slots key {slot_type!r} has an empty list — no empty "
                f"typed slots allowed, either extraction succeeds or no slot "
                f"(OVOS-INTENT-1 §5.6)")
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) != {"span", "surface", "value"}:
                raise MalformedTypedSlots(
                    f"{slot_type!r} entry {entry!r} must be an object with "
                    f"exactly the keys 'span', 'surface', 'value' "
                    f"(OVOS-INTENT-1 §5.6)")
            span = entry["span"]
            if (not isinstance(span, (list, tuple)) or len(span) != 2
                    or not all(isinstance(n, int) and not isinstance(n, bool)
                              for n in span)
                    or span[0] > span[1]):
                raise MalformedTypedSlots(
                    f"{slot_type!r} entry span {span!r} must be a "
                    f"[start, end] pair of integers with start <= end "
                    f"(OVOS-INTENT-1 §5.6)")
            if not isinstance(entry["surface"], str):
                raise MalformedTypedSlots(
                    f"{slot_type!r} entry surface {entry['surface']!r} must "
                    f"be a string (OVOS-INTENT-1 §5.6)")
            _validate_typed_slot_value(slot_type, entry["value"])
        if slot_type == "timezone":
            seen_surfaces = set()
            for entry in entries:
                occurrence = (tuple(entry["span"]), entry["surface"])
                if occurrence in seen_surfaces:
                    raise MalformedTypedSlots(
                        f"'timezone' has more than one entry for surface "
                        f"{entry['surface']!r} at span {entry['span']!r} — "
                        f"one surface gives one entry with one zone "
                        f"(OVOS-INTENT-1 §5.6)")
                seen_surfaces.add(occurrence)


def drop_unregistered_typed_slots(
        typed_slots: Dict[str, List[Dict[str, Any]]]
        ) -> Dict[str, List[Dict[str, Any]]]:
    """A new map with the registered types of ``typed_slots`` that have at least one entry (OVOS-INTENT-1 §5.6).

    The dropped keys are logged.
    """
    kept = {slot_type: entries for slot_type, entries in typed_slots.items()
            if slot_type in REGISTERED_TYPES and entries}
    dropped = [slot_type for slot_type in typed_slots if slot_type not in kept]
    if dropped:
        _log.warning("dropping typed_slots keys %s (unregistered or with no "
                     "entries; OVOS-INTENT-1 §5.6)", dropped)
    return kept
