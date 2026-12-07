"""The per-intent dispatch topic ``<skill_id>:<intent_name>`` and its legacy spelling.

OVOS-MSG-1 §2.1.1 assembles the topic and OVOS-PIPELINE-1 §4 dispatches on it.
Old ``ovos-workshop`` releases built it from the resource file name, so a skill
with ``food.order.intent`` listens on ``<skill_id>:food.order.intent``.
:func:`canonical_intent_topic` removes that suffix and
:func:`legacy_intent_topic` adds it. A bus bridges the two spellings with
them: it also emits the legacy form of each canonical topic, and it dispatches
the canonical form of each suffixed topic that it receives.

No specification defines the suffixed topic. New code uses canonical topics only.
"""
from __future__ import annotations

from typing import Optional

__all__ = [
    "INTENT_FILE_SUFFIX",
    "NON_SKILL_NAMESPACES",
    "RESERVED_INTENT_NAMES",
    "canonical_intent_topic",
    "intent_topic_counterpart",
    "is_intent_topic",
    "legacy_intent_topic",
]

#: The file extension that old workshop releases left on the intent name of a
#: dispatch topic.
INTENT_FILE_SUFFIX = ".intent"


#: Topic prefixes that are namespaces, not skill_ids, such as
#: ``recognizer_loop:utterance``, ``play:query.response`` and ``stop:global``.
#: A topic under one is never an intent dispatch. ``mycroft``, ``ovos`` and
#: ``gui`` have no known colon topic and are listed as a precaution.
NON_SKILL_NAMESPACES = frozenset({
    "recognizer_loop",
    "question",
    "padatious",
    "play",
    "speak",
    "mycroft",
    "ovos",
    "gui",
    "stop",
    "converse",
})

#: The intent names that OVOS-PIPELINE-1 §7.3 reserves: ``converse`` and
#: ``response`` (OVOS-CONVERSE-1 §§4–5), ``stop`` (OVOS-STOP-1 §4), ``fallback``
#: (OVOS-FALLBACK-1 §6.3) and ``common_query`` (OVOS-COMMON-QUERY-1 §3). No
#: skill registers an intent under one, so none has a legacy form.
RESERVED_INTENT_NAMES = frozenset({
    "converse",
    "response",
    "stop",
    "fallback",
    "common_query",
})


def is_intent_topic(msg_type: str) -> bool:
    """True for a per-intent dispatch topic ``<skill_id>:<intent_name>`` (OVOS-MSG-1 §2.1.1).

    A colon alone is not enough. Migrating topics, the
    :data:`NON_SKILL_NAMESPACES` and the :data:`RESERVED_INTENT_NAMES` are not
    intent dispatches.
    """
    if not msg_type or ":" not in msg_type:
        return False
    skill_id, _, intent_name = msg_type.rpartition(":")
    if not skill_id or not intent_name:
        return False
    # Imported lazily: ``messages`` imports this module for the mirror guard,
    # so a module-level import here would close the cycle.
    from ovos_spec_tools.messages import MIGRATION_MAP, SPEC_TO_LEGACY
    if msg_type in MIGRATION_MAP or msg_type in SPEC_TO_LEGACY:
        return False
    if skill_id.split(":", 1)[0] in NON_SKILL_NAMESPACES:
        return False
    if intent_name in RESERVED_INTENT_NAMES:
        return False
    # ``<skill_id>:stop.intent`` is not a dispatch either. The suffix is
    # stripped inline because ``canonical_intent_topic`` calls this function.
    if intent_name.endswith(INTENT_FILE_SUFFIX) \
            and intent_name[: -len(INTENT_FILE_SUFFIX)] in RESERVED_INTENT_NAMES:
        return False
    return True


def intent_topic_counterpart(msg_type: str) -> Optional[str]:
    """The other spelling of an intent dispatch topic, or ``None``.

    An intent name of exactly ``".intent"`` has no other spelling.
    """
    if not is_intent_topic(msg_type):
        return None
    skill_id, _, intent_name = msg_type.rpartition(":")
    if not intent_name.endswith(INTENT_FILE_SUFFIX):
        return f"{msg_type}{INTENT_FILE_SUFFIX}"
    stripped = intent_name[: -len(INTENT_FILE_SUFFIX)]
    return f"{skill_id}:{stripped}" if stripped else None


def canonical_intent_topic(msg_type: str) -> str:
    """``msg_type`` without the legacy ``.intent`` suffix on its intent name.

    A topic that is not an intent dispatch, and an intent name of exactly
    ``".intent"``, are returned unchanged.
    """
    if not is_intent_topic(msg_type):
        return msg_type
    skill_id, _, intent_name = msg_type.rpartition(":")
    if not intent_name.endswith(INTENT_FILE_SUFFIX):
        return msg_type
    stripped = intent_name[: -len(INTENT_FILE_SUFFIX)]
    if not stripped:
        return msg_type
    return f"{skill_id}:{stripped}"


def legacy_intent_topic(msg_type: str) -> str:
    """``msg_type`` with the legacy ``.intent`` suffix on its intent name.

    A topic that is not an intent dispatch, or that already has the suffix, is
    returned unchanged.
    """
    if not is_intent_topic(msg_type):
        return msg_type
    _, _, intent_name = msg_type.rpartition(":")
    if intent_name.endswith(INTENT_FILE_SUFFIX):
        return msg_type
    return f"{msg_type}{INTENT_FILE_SUFFIX}"
