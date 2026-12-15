"""The OVOS-SESSION-1 session carrier: the JSON object in ``Message.context.session``.

:class:`Session` holds every field that §3 registers and serializes them with
the §2.1 rule: a field is omitted, never ``null``. It has the handler-list
helpers of OVOS-PIPELINE-1 §7.1 and OVOS-CONVERSE-1 §2.1 / §2.2.
:class:`SessionManager` stores one session, the reserved ``"default"`` id
(OVOS-SESSION-2 §2.3 / §5). A named session is never stored (§2.2).

The module uses the standard library only. The caller supplies deployment
defaults such as the language and the converse-handler cap.

The carrier cannot clear a field. An omitted field, ``null``, an empty list
(§3.4) and an empty object all serialize as absence, and the default-session
store reads absence as "keep the stored value" (OVOS-SESSION-2 §5.1).
:meth:`Session.to_dict` also cannot emit the ``null`` entry that removes an
``intent_context`` key (OVOS-CONTEXT-1 §5.3). A component in another process
must compose that payload itself.
"""
from __future__ import annotations

import json
import logging
import sys
import time
from copy import deepcopy
from threading import RLock
from typing import Any, Dict, List, Optional, Union

from ovos_spec_tools.message import (
    DEFAULT_SESSION_ID,
    _check_nesting,
    _freeze,
    _loads_finite,
)

__all__ = [
    "Session",
    "carried_fields",
    "resolve_session_id",
    "merge_carrier",
    "SessionManager",
    "MalformedSession",
    "DEFAULT_SESSION_ID",
    "DEFAULT_CONVERSE_HANDLERS_CAP",
    "SESSION1_OWNED_FIELDS",
    "SESSION1_REGISTERED_FIELDS",
    "parse_session_payload",
]


_log = logging.getLogger(__name__)


#: OVOS-CONVERSE-1 §2.1 default cap of ``converse_handlers``. The cap is a
#: deployment value, not session state. A value ``<= 0`` means no cap.
DEFAULT_CONVERSE_HANDLERS_CAP = 64


#: The field names whose semantics OVOS-SESSION-1 itself owns
#: (§3.1 ``session_id`` + §3.2 language signals + §3.3 ``site_id`` +
#: §3.5 ``location``).
SESSION1_OWNED_FIELDS = frozenset({
    "session_id", "site_id", "lang",
    "secondary_langs", "output_lang",
    "stt_lang", "request_lang", "detected_lang",
    "location",
})


#: The six OVOS-TRANSFORM-1 §5 transformer-chain fields, each an ordered
#: array of plugin ids.
_TRANSFORMER_FIELDS = (
    "audio_transformers", "utterance_transformers",
    "metadata_transformers", "intent_transformers",
    "dialog_transformers", "tts_transformers",
)

#: The list-valued fields of other specs (OVOS-PIPELINE-1 §5,
#: OVOS-TRANSFORM-1 §5.2, OVOS-FALLBACK-1 §4). An empty array is equal to
#: omission (§3.4).
_LIST_OVERRIDE_FIELDS = (
    "pipeline",
    "blacklisted_skills", "blacklisted_intents", "blacklisted_pipelines",
    "blacklisted_audio_transformers", "blacklisted_utterance_transformers",
    "blacklisted_metadata_transformers", "blacklisted_intent_transformers",
    "blacklisted_dialog_transformers", "blacklisted_tts_transformers",
    "fallback_handlers",
) + _TRANSFORMER_FIELDS

#: The object-valued override field (OVOS-CONTEXT-1 §2 ``intent_context``).
_OBJECT_OVERRIDE_FIELDS = ("intent_context",)

#: The handler-list / response-mode fields whose recency / cap / prune
#: behaviour this module reproduces (OVOS-PIPELINE-1 §7.1,
#: OVOS-CONVERSE-1 §2.1 / §2.2).
_HANDLER_FIELDS = ("active_handlers", "converse_handlers", "response_mode")

#: String fields of other specs. OVOS-PERSONA-1 owns ``persona_id``.
_STRING_OVERRIDE_FIELDS = ("persona_id",)


#: Every field that OVOS-SESSION-1 §3 registers. Any other key is unknown:
#: :meth:`Session.from_dict` drops it (§2.4), and it still travels (§4) because
#: the OVOS-MSG-1 §5 derivations copy the raw ``context``.
SESSION1_REGISTERED_FIELDS = frozenset(SESSION1_OWNED_FIELDS).union(
    _LIST_OVERRIDE_FIELDS, _OBJECT_OVERRIDE_FIELDS, _HANDLER_FIELDS,
    _STRING_OVERRIDE_FIELDS)


class MalformedSession(ValueError):
    """A session that breaks OVOS-SESSION-1 §2 / §5, or a field value that the constructor refuses.

    :meth:`Session.from_dict` does not raise for a ``null`` or for one bad
    field. It logs and omits the field (§2).
    """


def _is_finite_number(value: Any) -> bool:
    """True for an ``int`` or ``float`` that a finite float can hold; a ``bool`` is not a number on the wire."""
    # a comparison, because math.isfinite raises on an int too large for a float
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and abs(value) <= sys.float_info.max)


def _wire_type(value: Any) -> str:
    """The JSON type name of ``value``, for the §2 warning that names the wire type received."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, (list, tuple)):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def _is_bcp47(value: Any) -> bool:
    """True for a non-empty string with no whitespace. Language tools own the full grammar."""
    return isinstance(value, str) and bool(value) and not any(
        c.isspace() for c in value)


def _sanitize_location(raw: Any) -> Optional[Dict[str, Any]]:
    """The well-formed ``lat`` / ``lon`` / ``tz`` keys of a §3.5 ``location``, or ``None`` when there is none.

    A malformed key is dropped (§2). Any other key is not kept (§2.4).
    """
    if not isinstance(raw, dict) or not raw:
        return None
    out: Dict[str, Any] = {}
    lat = raw.get("lat")
    if isinstance(lat, (int, float)) and not isinstance(lat, bool) and -90 <= lat <= 90:
        out["lat"] = float(lat)
    lon = raw.get("lon")
    if isinstance(lon, (int, float)) and not isinstance(lon, bool) and -180 <= lon <= 180:
        out["lon"] = float(lon)
    tz = raw.get("tz")
    if isinstance(tz, str) and tz:
        out["tz"] = tz
    return out or None


def parse_session_payload(
        payload: Union[str, bytes, bytearray, Dict[str, Any]]
) -> Dict[str, Any]:
    """The dict that a §5 carrier encodes.

    Text and bytes must be finite JSON: ``NaN``, ``Infinity``, ``-Infinity``,
    a number that overflows to infinity and bytes that are not UTF-8 are
    rejected. A payload whose containers nest more than 100 levels deep is
    rejected on every interpreter (the same limit as ``Message.deserialize``).
    A parsed dict is not checked for numbers.

    Raises MalformedSession for JSON that does not parse and for a root that
    is not an object.
    """
    textual = isinstance(payload, (str, bytes, bytearray))
    if textual:
        payload = _loads_finite(payload, MalformedSession,
                                "session payload", "§5")
    if not isinstance(payload, dict):
        raise MalformedSession(
            "session must be a JSON object (§2 / §5)")
    if not textual:
        _check_nesting(payload, MalformedSession, "session payload", "§5")
    return payload


def carried_fields(carrier: Dict[str, Any]) -> Dict[str, Any]:
    """The fields that a raw carrier carries, for the OVOS-SESSION-2 §5.1 merge.

    A §3 field is carried when it is present, not ``null`` (§2.1), valid for
    :class:`Session`, and not empty after normalization (§3.4). A key that §3
    does not register is carried verbatim (§2.4). ``intent_context`` keeps its
    ``null`` entries: they mean "remove this key" (OVOS-CONTEXT-1 §5.3).
    """
    out: Dict[str, Any] = {}
    for name, value in carrier.items():
        if value is None:
            _log.warning(
                "OVOS-SESSION-1 §2.1: explicit null on `%s` is malformed; "
                "treating as not carried", name)
            continue
        if name not in SESSION1_REGISTERED_FIELDS:
            out[name] = value
            continue
        if name == "session_id":
            # resolve_session_id logs the §2 warning for a wrong type.
            if isinstance(value, str) and value:
                out[name] = value
            continue
        if name == "intent_context":
            if isinstance(value, dict) and value:
                out[name] = value
            continue
        try:
            normalized = Session(**{name: value}).to_dict().get(name)
        except (ValueError, TypeError):
            _log.warning(
                "OVOS-SESSION-1 §2.1: malformed `%s` (got %s); treating as not "
                "carried", name, _wire_type(value))
            continue
        if normalized is not None:
            out[name] = normalized
    return out


def resolve_session_id(carrier: Dict[str, Any]) -> str:
    """The ``session_id`` of a raw carrier, or ``"default"`` (SESSION-1 §2 / §3.1 / §6).

    An absent, ``null``, empty or non-string value gives ``"default"``. A
    non-string value that is not ``null`` also logs a warning (§2).
    """
    session_id = carrier.get("session_id")
    if isinstance(session_id, str) and session_id:
        return session_id
    if session_id is not None and not isinstance(session_id, str):
        _log.warning(
            "OVOS-SESSION-1 §2: wrong type for `session_id` (got %s); "
            "falling back to %r", _wire_type(session_id),
            DEFAULT_SESSION_ID)
    return DEFAULT_SESSION_ID


def merge_carrier(stored: "Session", carrier: Dict[str, Any]) -> Dict[str, Any]:
    """The wire dict of ``stored`` with ``carrier`` merged in (OVOS-SESSION-2 §5.1).

    A carried field replaces the stored value, and an omitted field keeps it.
    ``intent_context`` merges entry by entry, and a ``null`` entry removes its
    key (OVOS-CONTEXT-1 §5.3). ``session_id`` stays the stored one. The stored
    side is read with ``serialize``, so the fields of a subclass also merge.
    """
    data = stored.serialize()
    merged = (json.loads(data) if isinstance(data, (str, bytes, bytearray))
              else dict(data))
    carried = carried_fields(carrier)

    entries = dict(merged.get("intent_context") or {})
    for key, entry in carried.pop("intent_context", {}).items():
        if entry is None:
            entries.pop(key, None)
        else:
            entries[key] = entry
    merged.update(carried)
    if entries:
        merged["intent_context"] = entries
    else:
        merged.pop("intent_context", None)

    # §3.2.2: ``secondary_langs`` must not contain ``lang``. A merge can pair
    # them, so drop the entry. ``lang`` is the primary signal.
    if merged.get("lang") and merged.get("secondary_langs"):
        merged["secondary_langs"] = [tag for tag in merged["secondary_langs"]
                                     if tag != merged["lang"]]
        if not merged["secondary_langs"]:
            merged.pop("secondary_langs")

    merged["session_id"] = stored.resolved_session_id()
    return merged


class Session:
    """The OVOS-SESSION-1 carrier.

    Every field is optional (§2). A field that is ``None`` or empty is absent
    from the serialized object, never ``null`` (§2.1, §3.4). An unknown field
    is not modelled (§2.4).

    Owners of the fields: ``session_id`` §3.1, the language tags §3.2,
    ``site_id`` §3.3, ``location`` §3.5; ``pipeline`` and the ``blacklisted_*``
    lists OVOS-PIPELINE-1 §5; the transformer chains and their denylists
    OVOS-TRANSFORM-1 §5 / §5.2; ``intent_context`` OVOS-CONTEXT-1 §2;
    ``fallback_handlers`` OVOS-FALLBACK-1 §4; ``active_handlers``
    OVOS-PIPELINE-1 §7.1; ``converse_handlers`` and ``response_mode``
    OVOS-CONVERSE-1 §2.1 / §2.2; ``persona_id`` OVOS-PERSONA-1.

    The constructor raises :class:`MalformedSession` for a value that its
    field does not accept. It drops a malformed ``location`` key (§3.5) and a
    malformed handler entry.
    """

    def __init__(self,
                 session_id: Optional[str] = None,
                 lang: Optional[str] = None,
                 secondary_langs: Optional[List[str]] = None,
                 output_lang: Optional[str] = None,
                 stt_lang: Optional[str] = None,
                 request_lang: Optional[str] = None,
                 detected_lang: Optional[str] = None,
                 site_id: Optional[str] = None,
                 location: Optional[Dict[str, Any]] = None,
                 pipeline: Optional[List[str]] = None,
                 intent_context: Optional[Dict[str, Any]] = None,
                 blacklisted_skills: Optional[List[str]] = None,
                 blacklisted_intents: Optional[List[str]] = None,
                 blacklisted_pipelines: Optional[List[str]] = None,
                 audio_transformers: Optional[List[str]] = None,
                 utterance_transformers: Optional[List[str]] = None,
                 metadata_transformers: Optional[List[str]] = None,
                 intent_transformers: Optional[List[str]] = None,
                 dialog_transformers: Optional[List[str]] = None,
                 tts_transformers: Optional[List[str]] = None,
                 blacklisted_audio_transformers: Optional[List[str]] = None,
                 blacklisted_utterance_transformers: Optional[List[str]] = None,
                 blacklisted_metadata_transformers: Optional[List[str]] = None,
                 blacklisted_intent_transformers: Optional[List[str]] = None,
                 blacklisted_dialog_transformers: Optional[List[str]] = None,
                 blacklisted_tts_transformers: Optional[List[str]] = None,
                 fallback_handlers: Optional[List[str]] = None,
                 active_handlers: Optional[List[Dict[str, Any]]] = None,
                 converse_handlers: Optional[List[Dict[str, Any]]] = None,
                 response_mode: Optional[Dict[str, Any]] = None,
                 persona_id: Optional[str] = None):
        if session_id is not None and (not isinstance(session_id, str)
                                       or not session_id):
            raise MalformedSession(
                "session_id must be a non-empty string when set (§6)")
        if site_id is not None and (not isinstance(site_id, str)
                                    or not site_id):
            raise MalformedSession(
                "site_id must be a non-empty string when set (§3.3)")
        if persona_id is not None and (not isinstance(persona_id, str)
                                       or not persona_id):
            raise MalformedSession(
                "persona_id must be a non-empty string when set "
                "(OVOS-PERSONA-1)")
        for name, value in (("lang", lang), ("output_lang", output_lang),
                            ("stt_lang", stt_lang),
                            ("request_lang", request_lang),
                            ("detected_lang", detected_lang)):
            if value is not None and not _is_bcp47(value):
                raise MalformedSession(
                    f"{name} must be a non-empty BCP-47 string (§3.2)")
        if secondary_langs is not None:
            if not isinstance(secondary_langs, list):
                raise MalformedSession(
                    "secondary_langs must be an array (§3.2.2)")
            seen = set()
            for tag in secondary_langs:
                if not _is_bcp47(tag):
                    raise MalformedSession(
                        "secondary_langs entries must be BCP-47 strings "
                        "(§3.2.2)")
                if tag in seen:
                    raise MalformedSession(
                        "secondary_langs MUST NOT contain duplicates "
                        "(§3.2.2)")
                seen.add(tag)
            if lang is not None and lang in seen:
                raise MalformedSession(
                    "secondary_langs MUST NOT contain `lang` (§3.2.2)")
        # --- §3.1 / §3.2 / §3.3 owned scalars and lists ---------------------
        self.session_id = session_id
        self.lang = lang
        self.secondary_langs = list(secondary_langs) if secondary_langs else None
        self.output_lang = output_lang
        self.stt_lang = stt_lang
        self.request_lang = request_lang
        self.detected_lang = detected_lang
        self.site_id = site_id
        self.location = _sanitize_location(location)

        # --- other-spec list/object override fields (carried opaquely) ------
        self.pipeline = self._as_str_list(pipeline)
        if intent_context is not None and not isinstance(intent_context, dict):
            raise MalformedSession(
                "intent_context must be an object (OVOS-CONTEXT-1 §2)")
        self.intent_context = dict(intent_context) if intent_context else None
        self.persona_id = persona_id
        self.blacklisted_skills = self._as_str_list(blacklisted_skills)
        self.blacklisted_intents = self._as_str_list(blacklisted_intents)
        self.blacklisted_pipelines = self._as_str_list(blacklisted_pipelines)
        self.audio_transformers = self._as_str_list(audio_transformers)
        self.utterance_transformers = self._as_str_list(utterance_transformers)
        self.metadata_transformers = self._as_str_list(metadata_transformers)
        self.intent_transformers = self._as_str_list(intent_transformers)
        self.dialog_transformers = self._as_str_list(dialog_transformers)
        self.tts_transformers = self._as_str_list(tts_transformers)
        self.blacklisted_audio_transformers = self._as_str_list(
            blacklisted_audio_transformers)
        self.blacklisted_utterance_transformers = self._as_str_list(
            blacklisted_utterance_transformers)
        self.blacklisted_metadata_transformers = self._as_str_list(
            blacklisted_metadata_transformers)
        self.blacklisted_intent_transformers = self._as_str_list(
            blacklisted_intent_transformers)
        self.blacklisted_dialog_transformers = self._as_str_list(
            blacklisted_dialog_transformers)
        self.blacklisted_tts_transformers = self._as_str_list(
            blacklisted_tts_transformers)
        self.fallback_handlers = self._as_str_list(fallback_handlers)

        # --- PIPELINE-1 §7.1 / CONVERSE-1 §2.1 / §2.2 handler state ---------
        # The CONVERSE-1 §2.1 cap is not applied on load: see add_converse_handler.
        self.active_handlers: List[Dict[str, Any]] = self._coerce_handlers(
            active_handlers)
        self.converse_handlers: List[Dict[str, Any]] = self._coerce_handlers(
            converse_handlers)
        self.response_mode: Optional[Dict[str, Any]] = self._coerce_response_mode(
            response_mode)

    # --- helpers ------------------------------------------------------------

    @staticmethod
    def _as_str_list(value: Optional[List[str]]) -> Optional[List[str]]:
        """A copy of a list of non-empty strings, or ``None`` when it is empty or unset (§3.4)."""
        if value is None or value == []:
            return None
        if not isinstance(value, list) or not all(
                isinstance(entry, str) and entry for entry in value):
            # §2.5: a wrong type has no reading. A string would iterate into
            # its characters.
            raise MalformedSession(
                "expected an array of non-empty string (§3)")
        return list(value)

    # --- §3.1 reserved-default resolution -----------------------------------

    @property
    def is_default(self) -> bool:
        """True for the reserved ``"default"`` identity (§3.1): no ``session_id``, or ``"default"``."""
        return self.session_id in (None, DEFAULT_SESSION_ID)

    def resolved_session_id(self) -> str:
        """The ``session_id`` to key state on: ``"default"`` when omitted (§3.1, §2.1)."""
        return self.session_id or DEFAULT_SESSION_ID

    # ------------------------------------------------------------------
    # OVOS-PIPELINE-1 §7.1 / OVOS-CONVERSE-1 §2.1 / §2.2 handler helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _coerce_handlers(
            handlers: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
        """Handlers as ``{skill_id, activated_at}`` dicts, head first, one per ``skill_id``.

        The legacy ``[skill_id, activated_at]`` pair is also accepted
        (PIPELINE-1 §7.1 / CONVERSE-1 §2.1).
        """
        if handlers and not isinstance(handlers, (list, tuple)):
            raise MalformedSession("expected an array of handler objects (§3)")
        out: List[Dict[str, Any]] = []
        seen = set()
        for entry in handlers or []:
            if isinstance(entry, dict):
                skill_id = entry.get("skill_id")
                activated_at = entry.get("activated_at", time.time())
            elif isinstance(entry, (list, tuple)) and entry:
                skill_id = entry[0]
                activated_at = entry[1] if len(entry) > 1 else time.time()
            else:
                continue
            if not skill_id:
                continue
            if not isinstance(skill_id, str):
                raise MalformedSession(
                    "handler skill_id must be a string (§2)")
            if not _is_finite_number(activated_at):
                raise MalformedSession(
                    "handler activated_at must be a finite number (CONVERSE-1 §2.1)")
            if skill_id in seen:
                continue
            seen.add(skill_id)
            out.append({"skill_id": skill_id, "activated_at": activated_at})
        return out

    @staticmethod
    def _coerce_response_mode(
            response_mode: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """``response_mode`` as ``{skill_id, expires_at}``, or ``None`` when no skill holds it (CONVERSE-1 §2.2)."""
        if not isinstance(response_mode, dict):
            return None
        skill_id = response_mode.get("skill_id")
        if skill_id is not None and not isinstance(skill_id, str):
            raise MalformedSession(
                "response_mode skill_id must be a string (CONVERSE-1 §2.2)")
        if not skill_id:
            return None
        expires_at = response_mode.get("expires_at", -1)
        if not _is_finite_number(expires_at):
            raise MalformedSession(
                "response_mode expires_at must be a finite number (CONVERSE-1 §2.2)")
        return {"skill_id": skill_id, "expires_at": expires_at}

    @staticmethod
    def _promote_handler(handlers: List[Dict[str, Any]], skill_id: str,
                         activated_at: Optional[float] = None
                         ) -> List[Dict[str, Any]]:
        """Move ``skill_id`` to the head of ``handlers``, in place (OVOS-PIPELINE-1 §7.1, OVOS-CONVERSE-1 §3.1)."""
        if activated_at is None:
            activated_at = time.time()
        handlers[:] = [h for h in handlers if h.get("skill_id") != skill_id]
        handlers.insert(0, {"skill_id": skill_id, "activated_at": activated_at})
        return handlers

    @property
    def active(self) -> bool:
        """True when ``active_handlers`` is not empty (OVOS-PIPELINE-1 §7.1)."""
        return len(self.active_handlers) > 0

    # active_handlers (OVOS-PIPELINE-1 §7.1)
    def add_active_handler(self, skill_id: str,
                           activated_at: Optional[float] = None):
        """Put ``skill_id`` at the head of ``active_handlers`` (OVOS-PIPELINE-1 §7.1)."""
        self._promote_handler(self.active_handlers, skill_id, activated_at)

    def remove_active_handler(self, skill_id: str):
        """Remove ``skill_id`` from ``active_handlers``."""
        self.active_handlers[:] = [h for h in self.active_handlers
                                   if h.get("skill_id") != skill_id]

    # converse_handlers (OVOS-CONVERSE-1 §2.1 / §3.1)
    def add_converse_handler(self, skill_id: str,
                             activated_at: Optional[float] = None,
                             cap: Optional[int] = DEFAULT_CONVERSE_HANDLERS_CAP):
        """Put ``skill_id`` at the head of ``converse_handlers``, then drop the tail past ``cap`` (OVOS-CONVERSE-1 §2.1 / §3.1).

        ``cap`` is a deployment value. ``None`` or ``<= 0`` means no cap.
        """
        handlers = self._promote_handler(self.converse_handlers, skill_id, activated_at)
        if cap and cap > 0 and len(handlers) > cap:
            holder = self.response_holder()
            # another thread can change the live list: evict on a copy
            kept = list(handlers)
            excess = len(kept) - cap
            # from the tail, and never the holder of the response window (§2.1)
            for i in range(len(kept) - 1, -1, -1):
                if not excess:
                    break
                if holder is None or kept[i].get("skill_id") != holder:
                    del kept[i]
                    excess -= 1
            handlers[:] = kept

    def remove_converse_handler(self, skill_id: str):
        """Remove ``skill_id`` from ``converse_handlers``."""
        self.converse_handlers[:] = [h for h in self.converse_handlers
                                     if h.get("skill_id") != skill_id]

    def prune_converse_handlers(self, ttl: float,
                                now: Optional[float] = None):
        """Drop the ``converse_handlers`` entries older than ``ttl`` seconds (OVOS-CONVERSE-1 §3.2).

        A ``ttl`` that is not positive does nothing.
        """
        if not ttl or ttl <= 0:
            return
        now = now if now is not None else time.time()
        holder = self.response_holder(now)
        self.converse_handlers[:] = [
            h for h in self.converse_handlers
            if now - h.get("activated_at", now) <= ttl
            or (holder is not None and h.get("skill_id") == holder)
        ]

    def response_holder(self, now: Optional[float] = None) -> Optional[str]:
        """The skill whose response window is open, or ``None`` (OVOS-CONVERSE-1 §2.2).

        The window is open only when ``response_mode["expires_at"]`` is a number later than ``now``.
        """
        mode = self.response_mode
        if not mode:
            return None
        expires_at = mode.get("expires_at")
        now = now if now is not None else time.time()
        # the value comes from the wire
        if isinstance(expires_at, (int, float)) and expires_at > now:
            return mode.get("skill_id")
        return None

    # response_mode (OVOS-CONVERSE-1 §2.2) — single-holder
    def set_response_mode(self, skill_id: str, expires_at: float):
        """Give the response window to ``skill_id`` (OVOS-CONVERSE-1 §2.2). It replaces any holder."""
        self.response_mode = {"skill_id": skill_id, "expires_at": expires_at}

    def clear_response_mode(self, skill_id: Optional[str] = None):
        """Clear the response window. With ``skill_id``, clear it only when that skill holds it."""
        if self.response_mode is None:
            return
        if skill_id is None or self.response_mode.get("skill_id") == skill_id:
            self.response_mode = None

    # --- §2 / §5 wire shape -------------------------------------------------

    def to_dict(self) -> Dict[str, Any]:
        """The session as a JSON-ready dict (§2, §5). A ``None`` or empty field is omitted (§2.1, §3.4)."""
        out: Dict[str, Any] = {}

        # §3.1 / §3.2 / §3.3 owned scalars
        if self.session_id is not None:
            out["session_id"] = self.session_id
        if self.lang is not None:
            out["lang"] = self.lang
        if self.secondary_langs:
            out["secondary_langs"] = list(self.secondary_langs)
        if self.output_lang is not None:
            out["output_lang"] = self.output_lang
        if self.stt_lang is not None:
            out["stt_lang"] = self.stt_lang
        if self.request_lang is not None:
            out["request_lang"] = self.request_lang
        if self.detected_lang is not None:
            out["detected_lang"] = self.detected_lang
        if self.site_id is not None:
            out["site_id"] = self.site_id
        if self.location:
            out["location"] = dict(self.location)

        # other-spec list/object override fields (omit-when-empty, §3.4)
        for name in _LIST_OVERRIDE_FIELDS:
            value = getattr(self, name)
            if value:
                out[name] = list(value)
        for name in _OBJECT_OVERRIDE_FIELDS:
            value = getattr(self, name)
            if value:
                out[name] = deepcopy(value)

        # OVOS-PERSONA-1 registered scalar(s) (omit-when-empty, §2.1)
        for name in _STRING_OVERRIDE_FIELDS:
            value = getattr(self, name)
            if value is not None:
                out[name] = value

        # PIPELINE-1 §7.1 / CONVERSE-1 §2.1 / §2.2 — omit-when-empty
        if self.active_handlers:
            out["active_handlers"] = deepcopy(self.active_handlers)
        if self.converse_handlers:
            out["converse_handlers"] = deepcopy(self.converse_handlers)
        if self.response_mode:
            out["response_mode"] = dict(self.response_mode)

        return out

    def serialize(self) -> str:
        """Emit a JSON string per §5 (no NaN, UTF-8, single object)."""
        return json.dumps(self.to_dict(), ensure_ascii=False,
                          allow_nan=False)

    # --- construction from the wire -----------------------------------------

    @classmethod
    def from_dict(cls, payload: Optional[Dict[str, Any]]) -> "Session":
        """Build a Session from a JSON-decoded dict (§2). ``None`` gives the empty session.

        An unknown field is dropped (§2.4). A ``null`` or malformed field is
        logged and omitted, and the other fields are kept (§2.1, §2.5). A
        combination that only the constructor refuses, such as ``lang`` in
        ``secondary_langs`` (§3.2.2), raises MalformedSession.

        No deployment default is filled: an omitted or dropped field stays ``None``.
        """
        if payload is None:
            return cls()
        if not isinstance(payload, dict):
            raise MalformedSession(
                "session must be a JSON object (§2 / §5)")

        kwargs: Dict[str, Any] = {}
        for key, value in payload.items():
            if key not in SESSION1_REGISTERED_FIELDS:
                continue
            if value is None:
                _log.warning(
                    "OVOS-SESSION-1 §2.1: explicit null on `%s` is "
                    "malformed; treating as omitted", key)
                continue
            kwargs[key] = value
        try:
            return cls(**kwargs)
        except MalformedSession:
            pass

        # §2.5: probe each field on its own so a malformed one is dropped
        # without rejecting fields that validate fine by themselves.
        valid: Dict[str, Any] = {}
        for key, value in kwargs.items():
            try:
                cls(**{key: value})
            except MalformedSession as exc:
                # §2 and not §2.5: §2.5 is the malformed carrier, which makes
                # a consumer drop the Message.
                _log.warning(
                    "OVOS-SESSION-1 §2: `%s` is malformed (%s; got %s); "
                    "treating as omitted", key, exc, _wire_type(value))
                continue
            valid[key] = value
        return cls(**valid)

    @classmethod
    def deserialize(cls,
                    payload: Union[str, bytes, bytearray,
                                   Dict[str, Any], None]) -> "Session":
        """Build a Session from JSON text, bytes, a parsed dict or ``None`` (§5, §2).

        Raises MalformedSession for JSON that does not parse and for a root
        that is not an object.
        """
        if payload is None:
            return cls()
        return cls.from_dict(parse_session_payload(payload))

    # --- §4 propagation -----------------------------------------------------

    def propagate(self) -> "Session":
        """A deep copy for a derived Message (§4). Unknown wire keys travel in the raw ``context``."""
        return type(self).deserialize(self.to_dict())

    @classmethod
    def materialize_default(cls) -> "Session":
        """The default session of §4.1: ``session_id`` is ``"default"`` and every other field is omitted."""
        return cls(session_id=DEFAULT_SESSION_ID)

    def update_from(self, other: "Session") -> "Session":
        """Replace the state of this session with the state of ``other``, in place.

        ``other`` is serialized and parsed with ``type(self).deserialize``, so
        the result shares no mutable object with ``other`` and a subclass
        rebuilds as itself. ``session_id`` does not change.
        """
        if other is self:
            return self
        rebuilt = type(self).deserialize(other.serialize())
        rebuilt.session_id = self.session_id
        self.__dict__ = rebuilt.__dict__
        return self

    # --- value semantics ----------------------------------------------------

    def __eq__(self, other: object) -> bool:
        return (isinstance(other, Session)
                and self.to_dict() == other.to_dict())

    def __hash__(self) -> int:
        # A snapshot: a Session is mutable, so do not mutate one that is a
        # dict key.
        return hash(_freeze(self.to_dict()))

    def __repr__(self) -> str:
        return f"Session({self.to_dict()!r})"


class SessionManager:
    """Orchestrator-side session state (OVOS-SESSION-2). No specification defines this class.

    Only the reserved ``"default"`` session is stored (§2.3 / §5). A named
    session is client-owned (§2.5): its state arrives whole on each Message
    and nothing is kept (§2.2). State enters with :meth:`fold_inbound`
    (arrival, §5.1) and :meth:`update` (derivation-chain writes, §2.6).
    :meth:`get` only reads. A downstream layer sets ``session_cls`` to its
    ``Session`` subclass.
    """

    #: Session class the registry builds; override downstream to a subclass.
    session_cls = Session
    #: id -> the one live Session object for that id.
    sessions: Dict[str, "Session"] = {}
    #: Mirror of ``sessions["default"]`` for readers of the pre-spec attribute.
    #: It is written and never read here. Removed in 2.0.0.
    default_session: Optional["Session"] = None
    #: Unknown top-level keys last carried onto the default session. The store
    #: carries them on the sessions it derives (§2.4, SESSION-2 §5.1).
    _extras: Dict[str, Any] = {}
    # Reentrant: ``update_from`` runs under the lock and can re-enter the
    # registry on the same thread, for example from a ``__del__`` that emits a
    # message.
    _lock = RLock()

    @classmethod
    def _wire_dict(cls, sess: "Session") -> Dict[str, Any]:
        """``sess`` as a wire dict, with the unknown keys it must carry (§2.4, SESSION-2 §5.1).

        A subclass may return a dict from ``serialize``. The default store
        adds ``_extras`` and a named session adds its ``_carrier_extras``.
        """
        data = sess.serialize()
        if isinstance(data, (str, bytes, bytearray)):
            data = json.loads(data)
        if sess is cls.sessions.get(DEFAULT_SESSION_ID):
            data = {**cls._extras, **data}
        elif getattr(sess, "_carrier_extras", None):
            data = {**sess._carrier_extras, **data}
        return data

    @classmethod
    def get_default_session(cls) -> "Session":
        """The session of the reserved default id, created on first use.

        ``sessions`` is the one source of truth, shared with subclasses.
        """
        sess = cls.sessions.get(DEFAULT_SESSION_ID)
        if sess is None:
            sess = cls.session_cls.deserialize({"session_id": DEFAULT_SESSION_ID})
            cls.sessions[DEFAULT_SESSION_ID] = sess
        cls.default_session = sess
        return sess

    @classmethod
    def fold_inbound(cls, message: "object") -> "Session":
        """Take an inbound Message into session state and return the session to run it on.

        The default session (no carrier, ``{}``, no id, or ``"default"``:
        SESSION-1 §3.1) merges the carrier into the store field by field and
        returns the live store object (OVOS-SESSION-2 §5.1). A named session
        is built from its carrier alone and nothing is kept (§2.2).
        """
        carrier = cls._carrier(message)
        if resolve_session_id(carrier) == DEFAULT_SESSION_ID:
            return cls._merge_into_default(carrier)
        return cls._session_from_carrier(carrier)

    @classmethod
    def _merge_into_default(cls, carrier: Dict[str, Any]) -> "Session":
        """Merge ``carrier`` into the default store (OVOS-SESSION-2 §5.1).

        The unknown top-level keys of the merge go to ``_extras``.
        """
        with cls._lock:
            stored = cls.get_default_session()
            merged = merge_carrier(stored, carrier)
            cls._extras.update(
                (key, value) for key, value in merged.items()
                if key not in SESSION1_REGISTERED_FIELDS)
            return stored.update_from(cls.session_cls.deserialize(merged))

    @classmethod
    def update(cls, sess: "Session") -> "Session":
        """Write a session from the derivation chain back into state (OVOS-SESSION-2 §2.6).

        The default store takes the whole state of ``sess`` and keeps its
        identity. A named session is returned as it is and nothing is kept (§2.2).
        """
        if not sess:
            raise ValueError("Expected Session and got None")
        if not sess.is_default:
            return sess
        with cls._lock:
            stored = cls.get_default_session()
            return stored if stored is sess else stored.update_from(sess)

    @classmethod
    def bind(cls, message: "object", session: "Session") -> "Session":
        """Bind ``session`` to ``message``: :meth:`get` and :meth:`stamp_derived` then use this object.

        Raises ValueError for a default session that is not the store, and
        for a session whose id is not the id in the carrier of ``message``.
        """
        if session.is_default and session is not cls.get_default_session():
            # get() returns the binding and stamp_derived() reads the store,
            # so the two must be the same object.
            raise ValueError(
                "bind() refuses a default-shaped Session that is not the "
                "registry's own default store, or stamp_derived would "
                "disagree with get() about the same Message; obtain it via "
                "SessionManager.get_default_session() and bind that object")
        carrier = cls._carrier(message)
        if carrier:
            carrier_id = resolve_session_id(carrier)
            session_id = session.resolved_session_id()
            if carrier_id != session_id:
                raise ValueError(
                    f"bind() session id {session_id!r} does not match "
                    f"the message's own carrier id {carrier_id!r}")
        message._bound_session = session
        return session

    @classmethod
    def bound(cls, message: "object") -> Optional["Session"]:
        """The session bound to ``message``, or ``None``. Unlike :meth:`get`, it binds nothing."""
        return getattr(message, "_bound_session", None)

    @classmethod
    def get(cls, message: Optional["object"] = None) -> "Session":
        """The session that ``message`` refers to. Nothing is written to the store.

        The default id, or no carrier, gives the store (§5). Another id gives
        a session built from the carrier (§2.2). The result is bound to the
        Message, so later calls and :meth:`stamp_derived` use the same object.
        """
        if message is None:
            return cls.get_default_session()
        carrier = cls._carrier(message)
        session_id = resolve_session_id(carrier)
        bound = cls.bound(message)
        if bound is not None and (
                not carrier or bound.resolved_session_id() == session_id):
            return bound
        sess = (cls.get_default_session() if session_id == DEFAULT_SESSION_ID
                else cls._session_from_carrier(carrier))
        message._bound_session = sess
        return sess

    @classmethod
    def _session_from_carrier(cls, carrier: Dict[str, Any]) -> "Session":
        """The session that a named carrier describes (OVOS-SESSION-2 §2.2).

        A malformed field is omitted (SESSION-1 §2.5). The ``null`` entries of
        ``intent_context`` are dropped. Unknown top-level keys go to
        ``_carrier_extras``, so that :meth:`_wire_dict` carries them (§2.4).
        """
        fields = carried_fields(carrier)
        entries = {key: entry
                   for key, entry in (fields.get("intent_context") or {}).items()
                   if entry is not None}
        if entries:
            fields["intent_context"] = entries
        else:
            fields.pop("intent_context", None)
        extras = {key: value for key, value in fields.items()
                 if key not in SESSION1_REGISTERED_FIELDS}
        sess = cls.session_cls.deserialize(fields)
        if extras:
            sess._carrier_extras = extras
        return sess

    @staticmethod
    def _carrier(message: "object") -> Dict[str, Any]:
        """The raw session carrier of a Message. An absent or ``null`` ``session`` gives ``{}`` (SESSION-1 §2.1).

        Raises MalformedSession for a carrier that is not an object (§2.5).
        """
        ctx = getattr(message, "context", None) or {}
        carrier = ctx.get("session")
        if carrier is None:
            return {}
        if not isinstance(carrier, dict):
            raise MalformedSession(
                "session must be a JSON object (§2.5)")
        return carrier

    @classmethod
    def stamp_derived(cls, message: "object", source: "object") -> "object":
        """Put the live session on a message derived from ``source``.

        A named session bound to ``source`` is used when the message has no
        session, or a session with the same id: the MSG-1 §5 copy is a
        snapshot and can be stale. In every other case
        :meth:`sync_message_session` decides.
        """
        bound = cls.bound(source)
        if bound is not None and not bound.is_default:
            snap = message.context.get("session")
            if snap is None or (isinstance(snap, dict)
                    and resolve_session_id(snap) == bound.resolved_session_id()):
                message.context["session"] = cls._wire_dict(bound)
                return message
        return cls.sync_message_session(message)

    @classmethod
    def sync_message_session(cls, message: "object") -> "object":
        """Put the default-session store on a message that has no session or names the default id (§4.3).

        A named carrier does not change (§2.2 / §2.5).
        """
        ctx = message.context
        snap = ctx.get("session")
        if snap is None or (isinstance(snap, dict)
                            and resolve_session_id(snap) == DEFAULT_SESSION_ID):
            ctx["session"] = cls._wire_dict(cls.get_default_session())
        return message

    @classmethod
    def reset_default_session(cls) -> "Session":
        """Replace the default session with a fresh empty one and return it."""
        with cls._lock:
            sess = cls.session_cls.deserialize({"session_id": DEFAULT_SESSION_ID})
            cls.sessions[DEFAULT_SESSION_ID] = sess
            cls.default_session = sess
            cls._extras.clear()
        return sess
