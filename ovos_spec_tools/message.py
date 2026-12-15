"""The OVOS-MSG-1 bus ``Message`` envelope.

It holds the §2 JSON shape, the §5 derivations and the §6/§7 serialization
rules. Transport, routing policy and the inner shape of ``session``
(OVOS-SESSION-1) belong to other layers. It uses the standard library only.
"""
from __future__ import annotations

import json
import logging
import re
from copy import deepcopy
from math import isinf
from typing import Any, Dict, List, Optional, Union

_log = logging.getLogger(__name__)

__all__ = ["Message", "MalformedMessage", "DEFAULT_SESSION_ID", "is_valid_type"]

#: OVOS-MSG-1 §2.1 ``type`` syntax: non-empty segments of ASCII letters,
#: digits, ``_`` and ``-``, joined by single ``.`` or ``:``. Lowercase is only RECOMMENDED.
_TYPE_SYNTAX_RE = re.compile(r"[A-Za-z0-9_-]+(?:[.:][A-Za-z0-9_-]+)*")


def is_valid_type(msg_type: Any) -> bool:
    """True when ``msg_type`` is a string that matches the OVOS-MSG-1 §2.1 ``type`` syntax."""
    return isinstance(msg_type, str) and _TYPE_SYNTAX_RE.fullmatch(msg_type) is not None


#: OVOS-MSG-1 §3 routing key: one identifier, a list of them (``destination``
#: only), or ``None`` for a broadcast (§3.3).
RoutingValue = Union[str, List[str], None]


#: OVOS-MSG-1 §4.1: the ``session_id`` of a Message from the device itself,
#: and the implicit id when ``context`` holds no ``session`` (§4.3).
DEFAULT_SESSION_ID = "default"


def _stamp_live_session(message: "Message", source: "Message") -> "Message":
    """Replace the copied ``session`` of a derived message with the live one.

    The message stays as it is when it holds no session and ``source`` has no
    bound session, and when the registry does not know the session id.
    """
    try:
        if not message.context.get("session") and getattr(source, "_bound_session", None) is None:
            return message
        from ovos_spec_tools.session import SessionManager
        return SessionManager.stamp_derived(message, source)
    except Exception:  # never let session bookkeeping break message derivation
        return message


def _freeze(value: Any) -> Any:
    """Hashable form of ``value``; values that compare equal freeze equal.

    An unhashable value that is not a dict, list, tuple or set becomes its ``repr``.
    """
    if isinstance(value, dict):
        return frozenset((k, _freeze(v)) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(v) for v in value)
    if isinstance(value, (set, frozenset)):
        return frozenset(_freeze(v) for v in value)
    try:
        hash(value)
    except TypeError:
        return repr(value)
    return value


def _reject_constant(name: str) -> Any:
    raise ValueError(f"{name} is not a finite JSON number")


def _finite_float(text: str) -> float:
    value = float(text)
    if isinf(value):
        raise ValueError(f"{text} is not a finite JSON number")
    return value


_FINITE_DECODER = json.JSONDecoder(parse_constant=_reject_constant,
                                   parse_float=_finite_float)

#: RFC 8259 §9 depth limit: containers (objects and arrays) nest at most this
#: many levels deep. The root object counts as level 1. Real messages nest
#: fewer than 20 levels. The limit is the same on every Python interpreter,
#: and a frame at or under it works with every method of :class:`Message`.
_MAX_NESTING_DEPTH = 100


def _check_nesting(value: Any, error: type, what: str, section: str) -> None:
    """Raise ``error`` when ``value`` nests containers deeper than ``_MAX_NESTING_DEPTH``.

    The walk is iterative, so the check itself cannot raise ``RecursionError``.
    """
    limit = _MAX_NESTING_DEPTH
    stack = [(value, 1)]
    while stack:
        node, depth = stack.pop()
        if not isinstance(node, (dict, list, tuple)):
            continue
        if depth > limit:
            raise error(f"{what} is nested too deeply ({section})")
        children = node.values() if isinstance(node, dict) else node
        next_depth = depth + 1
        for child in children:
            if isinstance(child, (dict, list, tuple)):
                stack.append((child, next_depth))


def _loads_finite(payload: Union[str, bytes, bytearray], error: type,
                  what: str, section: str) -> Any:
    """``json.loads`` of UTF-8 text or bytes, raising ``error`` for anything that is not finite, valid JSON."""
    try:
        if isinstance(payload, (bytes, bytearray)):
            payload = payload.decode("utf-8")
        obj = _FINITE_DECODER.decode(payload)
    except ValueError as exc:
        raise error(f"{what} is not valid JSON ({section}): {exc}") from exc
    except RecursionError as exc:
        raise error(f"{what} is nested too deeply ({section})") from exc
    # A cheap upper bound: the number of container opens in the text bounds
    # the parsed depth. Only a frame that may exceed the limit gets the walk.
    if payload.count("[") + payload.count("{") > _MAX_NESTING_DEPTH:
        _check_nesting(obj, error, what, section)
    return obj


class MalformedMessage(ValueError, AssertionError):
    """A payload or a field that breaks an OVOS-MSG-1 §2 / §6 ``MUST``.

    It is also an ``AssertionError``, the type that ``ovos_bus_client.Message``
    raised for the same conditions.
    """


class Message:
    """OVOS-MSG-1 §2 envelope: ``msg_type`` (the wire ``type``), ``data`` and ``context``.

    ``data`` and ``context`` are stored by reference. The §5 derivations
    deep-copy the context.
    """

    def __init__(self, msg_type: str,
                 data: Optional[Dict[str, Any]] = None,
                 context: Optional[Dict[str, Any]] = None) -> None:
        """Raise MalformedMessage for a non-``str`` ``msg_type`` or a non-``dict`` ``data`` / ``context``.

        An empty ``msg_type`` is accepted, for ``Message("").forward(topic)``.
        :meth:`serialize` rejects it (§7).
        """
        if not isinstance(msg_type, str):
            raise MalformedMessage("msg_type must be a string (§2.1)")
        if data is not None and not isinstance(data, dict):
            raise MalformedMessage("data must be a dict (§2.2)")
        if context is not None and not isinstance(context, dict):
            raise MalformedMessage("context must be a dict (§2.3)")
        self.msg_type: str = msg_type
        self.data: Dict[str, Any] = data if data is not None else {}
        self.context: Dict[str, Any] = context if context is not None else {}

    def __eq__(self, other: object) -> bool:
        return (isinstance(other, Message)
                and other.msg_type == self.msg_type
                and other.data == self.data
                and other.context == self.context)

    def __hash__(self) -> int:
        # A snapshot: ``data`` and ``context`` are mutable, so do not mutate a
        # Message that is a dict key.
        return hash((self.msg_type,
                     _freeze(self.data),
                     _freeze(self.context)))

    def __repr__(self) -> str:
        return (f"{self.__class__.__name__}("
                f"msg_type={self.msg_type!r}, "
                f"data={self.data!r}, context={self.context!r})")

    # --- §6 serialization ---------------------------------------------------

    @property
    def as_dict(self) -> Dict[str, Any]:
        """The §2 envelope as a dict with the wire keys: ``json.loads(self.serialize())``."""
        return json.loads(self.serialize())

    @staticmethod
    def _to_jsonable(value: Any) -> Any:
        """Copy ``value`` with each object that has ``.serialize()`` replaced by its result."""
        # The plain JSON types have no ``serialize``: skip the attribute lookup.
        kind = type(value)
        if kind is str or kind is int or kind is float or kind is bool or value is None:
            return value
        ser = None if kind is dict or kind is list else getattr(value, "serialize", None)
        if callable(ser) and not isinstance(value, (dict, list, tuple)):
            try:
                value = ser()
            except Exception:
                pass
        if isinstance(value, dict):
            return {k: Message._to_jsonable(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [Message._to_jsonable(v) for v in value]
        return value

    def serialize(self) -> str:
        """The Message as one JSON object string (OVOS-MSG-1 §6).

        Raises:
            MalformedMessage: ``msg_type`` breaks the §2.1 syntax (§7
                producer rule), an empty ``type`` included.
            ValueError: ``data`` or ``context`` holds a non-finite number (§6).
        """
        if not is_valid_type(self.msg_type):
            raise MalformedMessage(
                f"'type' {self.msg_type!r} violates OVOS-MSG-1 §2.1 syntax: "
                "non-empty segments of ASCII letters, digits, '_' and '-', "
                "joined by single '.' or ':'")
        return json.dumps(
            {"type": self.msg_type,
             "data": self._to_jsonable(self.data),
             "context": self._to_jsonable(self.context)},
            ensure_ascii=False, allow_nan=False)

    @classmethod
    def deserialize(cls,
                    payload: Union[str, bytes, bytearray, Dict[str, Any]]
                    ) -> Message:
        """Build a ``cls`` from JSON text, UTF-8 bytes or a parsed dict (OVOS-MSG-1 §6).

        Text and bytes must be finite JSON: ``NaN``, ``Infinity``, ``-Infinity``,
        a number that overflows to infinity and bytes that are not UTF-8 are
        rejected. A parsed dict is not checked for numbers.

        A frame whose containers nest more than 100 levels deep is
        ``MalformedMessage`` on every Python interpreter (RFC 8259 §9). A
        frame at or under the limit works with every method of ``Message``.
        A parsed dict is checked for the same depth limit.

        Raises MalformedMessage for invalid JSON, a root that is not an object,
        a missing ``type``, a ``type`` that breaks the §2.1 syntax, or a ``data`` / ``context`` that is not an object
        (§7). An absent or null ``data`` / ``context`` is ``{}``. Unknown
        top-level keys are ignored (§2).
        """
        if isinstance(payload, (str, bytes, bytearray)):
            obj = _loads_finite(payload, MalformedMessage, "payload", "§6")
        else:
            obj = payload
        if not isinstance(obj, dict):
            raise MalformedMessage(
                "Message payload must be a JSON object (§2)")
        if not isinstance(payload, (str, bytes, bytearray)):
            _check_nesting(obj, MalformedMessage, "payload", "§6")
        if "type" not in obj:
            raise MalformedMessage("missing required key 'type' (§2)")
        if not is_valid_type(obj["type"]):
            raise MalformedMessage(
                f"'type' {obj['type']!r} violates OVOS-MSG-1 §2.1 syntax: "
                "non-empty segments of ASCII letters, digits, '_' and '-', "
                "joined by single '.' or ':'")
        for key in ("data", "context"):
            if key in obj and obj[key] is not None \
                    and not isinstance(obj[key], dict):
                raise MalformedMessage(
                    f"'{key}' must be a JSON object when present, got "
                    f"{type(obj[key]).__name__} (§2.{2 if key == 'data' else 3}/§7)")
        return cls(obj["type"],
                   obj["data"] if obj.get("data") is not None else {},
                   obj["context"] if obj.get("context") is not None else {})

    # --- §5 derivations -----------------------------------------------------

    def forward(self, msg_type: str,
                data: Optional[Dict[str, Any]] = None) -> Message:
        """OVOS-MSG-1 §5.1: a Message with ``msg_type``, ``data`` and a deep copy of this context.

        The routing keys and ``session`` do not change, so the original
        producer stays the ``source``.
        """
        derived = self.__class__(
            msg_type, data or {}, deepcopy(self.context))
        return _stamp_live_session(derived, self)

    def reply(self, msg_type: str,
              data: Optional[Dict[str, Any]] = None,
              context: Optional[Dict[str, Any]] = None) -> Message:
        """OVOS-MSG-1 §5.2: a Message addressed back to the producer of this one.

        ``context`` is overlaid on a deep copy of this context, then ``source``
        and ``destination`` swap. A list ``destination`` gives its first entry
        as the ``source``. A ``session`` in ``context`` is kept as given.
        """
        new_context = deepcopy(self.context)
        explicit_session = bool(context) and "session" in context
        if context:
            new_context.update(context)
        # §3.3: an empty identifier is absent. Drop it before the swap.
        for key in ("source", "destination"):
            value = new_context.get(key)
            if isinstance(value, list):
                value = [v for v in value if v not in ("", None)]
                if value:
                    new_context[key] = value
                else:
                    new_context.pop(key, None)
            elif value is None or value == "":
                new_context.pop(key, None)
        src = new_context.get("source")
        dst = new_context.get("destination")
        if dst is not None:
            # A list destination has no MSG-1 clause; deployed producers emit it.
            new_context["source"] = dst[0] if isinstance(dst, list) else dst
        if src is not None:
            new_context["destination"] = src
        derived = self.__class__(msg_type, data or {}, new_context)
        return derived if explicit_session else _stamp_live_session(derived, self)

    def response(self, data: Optional[Dict[str, Any]] = None,
                 context: Optional[Dict[str, Any]] = None) -> Message:
        """OVOS-MSG-1 §5.3: ``reply(self.msg_type + ".response", data, context)``.

        §5.3 does not define the shorthand for a topic that ends in
        ``.response`` or contains ``:``. This method logs a warning and
        derives the topic anyway.
        """
        if self.msg_type.endswith(".response"):
            _log.warning(
                "%r already ends in '.response' — the '.response' shorthand "
                "is undefined here (OVOS-MSG-1 §5.3); name the answering "
                "topic explicitly and use reply() instead", self.msg_type)
        elif ":" in self.msg_type:
            _log.warning(
                "%r is a dispatch topic (contains ':') — it has no "
                "'.response' counterpart (OVOS-MSG-1 §5.3); name the "
                "answering topic explicitly and use reply() instead",
                self.msg_type)
        return self.reply(self.msg_type + ".response", data, context)
