"""OVOS-CONTEXT-1 intent-context gating & decay helpers.

Stateless functions over a flat ``session.intent_context`` map (OVOS-CONTEXT-1
§2). Shared by the orchestrator (ovos-core) and every pipeline matcher so
``requires_context`` / ``excludes_context`` gating (§6/§6.1), §7 context-supplied
slot fill, and §4 decay are evaluated identically everywhere.
"""
import time
from typing import Any, Dict, List, Optional, Set, Union

import logging

_log = logging.getLogger(__name__)

#: OVOS-CONTEXT-1 §2: the session field that holds the flat intent-context map.
INTENT_CONTEXT_FIELD = "intent_context"

#: OVOS-CONTEXT-1 §2 / OVOS-MSG-1 §2.1.1: a private key is ``<owner>:<key>``
#: with exactly one ``:``. A shared key has none.
SCOPE_SEPARATOR = ":"

#: OVOS-CONTEXT-1 §2: the recommended maximum number of live entries.
DEFAULT_MAX_ENTRIES = 1024


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float))


def is_live(entry: Dict[str, Any], now: Optional[float] = None) -> bool:
    """OVOS-CONTEXT-1 §2: True when ``turns_remaining`` is unset or above 0 and ``expires_at`` is unset or after ``now``.

    ``now`` defaults to ``time.time()``.
    """
    if not isinstance(entry, dict):
        return False
    now = time.time() if now is None else now

    turns = entry.get("turns_remaining")
    if turns is not None and not (_is_number(turns) and turns > 0):
        return False

    expires = entry.get("expires_at")
    if expires is not None and not (_is_number(expires) and expires > now):
        return False

    return True


def resolve_key(key: str, scope: str, owner_id: Optional[str]) -> Optional[str]:
    """OVOS-CONTEXT-1 §3.1: the stored key of a gating declaration.

    The ``"shared"`` scope gives the bare ``key``. Any other scope is private
    and gives ``<owner_id>:<key>``, or ``None`` when there is no ``owner_id``.
    """
    if scope == "shared":
        return key
    if not owner_id:
        return None
    return f"{owner_id}{SCOPE_SEPARATOR}{key}"


def normalize_declaration(entry: Union[str, Dict[str, Any]]) -> Optional[Dict[str, str]]:
    """OVOS-CONTEXT-1 §6: one ``requires_context`` / ``excludes_context`` entry as ``{key, scope}``, or ``None`` when malformed.

    A bare string, and an invalid scope, give the ``"private"`` scope.
    """
    if isinstance(entry, str):
        return {"key": entry, "scope": "private"}
    if isinstance(entry, dict) and entry.get("key"):
        scope = entry.get("scope", "private")
        if scope not in ("private", "shared"):
            _log.warning(f"invalid context scope '{scope}', defaulting to private")
            scope = "private"
        return {"key": entry["key"], "scope": scope}
    _log.warning(f"malformed context declaration: {entry!r}")
    return None


def gate_satisfied(intent_context: Dict[str, Any],
                   requires: Optional[List[Union[str, Dict]]],
                   excludes: Optional[List[Union[str, Dict]]],
                   owner_id: Optional[str],
                   now: Optional[float] = None) -> bool:
    """OVOS-CONTEXT-1 §6 / §6.1: True when each ``requires`` key resolves (§3.1) to a live entry and no ``excludes`` key does.

    ``owner_id`` is the ``skill_id`` / ``pipeline_id`` of the intent.
    ``intent_context`` is the map after the §4 prune.
    """
    intent_context = intent_context or {}
    now = time.time() if now is None else now

    for decl in (requires or []):
        norm = normalize_declaration(decl)
        if norm is None:
            return False  # malformed declaration can never be satisfied
        stored = resolve_key(norm["key"], norm["scope"], owner_id)
        entry = intent_context.get(stored) if stored else None
        if entry is None or not is_live(entry, now):
            return False

    for decl in (excludes or []):
        norm = normalize_declaration(decl)
        if norm is None:
            continue
        stored = resolve_key(norm["key"], norm["scope"], owner_id)
        entry = intent_context.get(stored) if stored else None
        if entry is not None and is_live(entry, now):
            return False

    return True


def context_supplied_slots(intent_context: Dict[str, Any],
                           requires: Optional[List[Union[str, Dict]]],
                           slot_names: List[str],
                           owner_id: Optional[str],
                           filled_slots: Optional[Dict[str, Any]] = None,
                           now: Optional[float] = None) -> Dict[str, Any]:
    """OVOS-CONTEXT-1 §7: the slots that context supplies, as ``{slot_name: value}``.

    A ``requires`` key that is also in ``slot_names`` gives the value of its
    live entry when that value is not null. A slot that ``filled_slots``
    already holds is skipped: the utterance wins.
    """
    intent_context = intent_context or {}
    filled_slots = filled_slots or {}
    slot_names = set(slot_names or [])
    now = time.time() if now is None else now
    supplied: Dict[str, Any] = {}

    for decl in (requires or []):
        norm = normalize_declaration(decl)
        if norm is None:
            continue
        key = norm["key"]
        if key not in slot_names:
            continue  # gated only, §7 does not apply
        if filled_slots.get(key) not in (None, ""):
            continue  # utterance-produced value wins
        stored = resolve_key(key, norm["scope"], owner_id)
        entry = intent_context.get(stored) if stored else None
        if entry is None or not is_live(entry, now):
            continue
        value = entry.get("value")
        if value is None:
            continue  # flag-context has no value to supply
        supplied[key] = value

    return supplied


def context_slot_candidates(intent_context: Dict[str, Any],
                            slot_names: List[str],
                            owner_id: Optional[str],
                            now: Optional[float] = None) -> Dict[str, Any]:
    """OVOS-CONTEXT-1 §7: the context values to offer a matcher before it matches, as ``{slot_name: value}``.

    Each name in ``slot_names`` with a live, non-null entry is a candidate,
    with or without ``requires_context``. The private ``<owner_id>:<name>``
    entry wins over the shared ``<name>`` entry.
    """
    intent_context = intent_context or {}
    now = time.time() if now is None else now
    out: Dict[str, Any] = {}
    for name in (slot_names or []):
        for scope in ("private", "shared"):
            stored = resolve_key(name, scope, owner_id)
            entry = intent_context.get(stored) if stored else None
            if entry is not None and is_live(entry, now):
                value = entry.get("value")
                if value is not None:
                    out[name] = value
                    break  # private takes precedence over shared
    return out


# ---------------------------------------------------------------------------
# §4 — decay lifecycle (stateless; operates on a passed-in intent_context map)
# ---------------------------------------------------------------------------

def prune(intent_context: Dict[str, Any],
          now: Optional[float] = None) -> Dict[str, Any]:
    """OVOS-CONTEXT-1 §4 (pre-match): remove each entry that is not live, in place, and return the map."""
    if not intent_context:
        return intent_context
    now = time.time() if now is None else now
    dead = [k for k, e in intent_context.items() if not is_live(e, now)]
    for k in dead:
        intent_context.pop(k, None)
    return intent_context


def decrement(intent_context: Dict[str, Any],
              only_keys: Optional[Set[str]] = None) -> Dict[str, Any]:
    """OVOS-CONTEXT-1 §4 (post-match): decrement ``turns_remaining`` on each entry that sets it, in place, and return the map.

    With ``only_keys``, only those keys are decremented. §4.1: a dispatch does
    not decrement an entry that was adopted during that dispatch, so the
    caller passes the keys that were present at the pre-match prune.
    """
    if not intent_context:
        return intent_context
    for key, entry in intent_context.items():
        if only_keys is not None and key not in only_keys:
            continue  # §4.1 — mid-dispatch sync entry, not decremented
        if not isinstance(entry, dict):
            continue
        turns = entry.get("turns_remaining")
        if _is_number(turns):
            entry["turns_remaining"] = turns - 1
    return intent_context


def enforce_cap(intent_context: Dict[str, Any],
                max_entries: int = DEFAULT_MAX_ENTRIES,
                now: Optional[float] = None) -> Dict[str, Any]:
    """OVOS-CONTEXT-1 §2: evict entries until at most ``max_entries`` remain, in place, and return the map.

    The entry closest to expiry goes first: the smallest ``turns_remaining``,
    then the earliest ``expires_at``. ``now`` is not used.
    """
    if not intent_context or len(intent_context) <= max_entries:
        return intent_context

    def _expiry_rank(item):
        _, entry = item
        turns = entry.get("turns_remaining") if isinstance(entry, dict) else None
        expires = entry.get("expires_at") if isinstance(entry, dict) else None
        # entries with neither sort last (least eligible for eviction)
        return (turns if turns is not None else float("inf"),
                expires if expires is not None else float("inf"))

    while len(intent_context) > max_entries:
        victim = min(intent_context.items(), key=_expiry_rank)[0]
        intent_context.pop(victim, None)
    return intent_context
