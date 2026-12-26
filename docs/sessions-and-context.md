# Sessions and intent context
<!-- agent-hint
covers: the Session fields, the SessionManager store, and the OVOS-CONTEXT-1 helpers for intent context
source: ovos_spec_tools/session.py, ovos_spec_tools/context.py
generated: no
verify: python3 docs/check_examples.py
see: bus-namespaces.md
-->

A *session* holds the state of one conversation, and it travels in `context["session"]` of each message. This page describes the `Session` class, the store for the default session, and the helpers for the *intent context* of a session.

## Session

`Session` is the carrier of [OVOS-SESSION-1](https://github.com/OpenVoiceOS/architecture/blob/dev/session-1.md). Each field is optional.

```python
from ovos_spec_tools import Session

session = Session(session_id="kitchen", lang="pt-PT")
session.to_dict()   # {'session_id': 'kitchen', 'lang': 'pt-PT'}
```

A field that is `None` or empty is not in the dictionary. A field is never `null`.

| Fields | Spec | Hold |
| :--- | :--- | :--- |
| `session_id` | SESSION-1 | the conversation |
| `site_id` | BRIDGE-1 | the place |
| `lang`, `secondary_langs`, `output_lang` | SESSION-1 | the languages of the user |
| `stt_lang`, `request_lang`, `detected_lang` | SESSION-1 | the language signals of one utterance |
| `location` | SESSION-1 | `lat`, `lon` and `tz` |
| `pipeline`, `blacklisted_skills`, `blacklisted_intents`, `blacklisted_pipelines` | PIPELINE-1 | the matcher order and the blocked names |
| `audio_transformers`, `utterance_transformers`, `metadata_transformers` | TRANSFORM-1 | ordered plugin IDs |
| `intent_transformers`, `dialog_transformers`, `tts_transformers` | TRANSFORM-1 | ordered plugin IDs |
| `blacklisted_audio_transformers`, `blacklisted_utterance_transformers`, `blacklisted_metadata_transformers` | TRANSFORM-1 | blocked plugin IDs |
| `blacklisted_intent_transformers`, `blacklisted_dialog_transformers`, `blacklisted_tts_transformers` | TRANSFORM-1 | blocked plugin IDs |
| `intent_context` | CONTEXT-1 | the intent context |
| `fallback_handlers` | FALLBACK-1 | ordered fallback handlers |
| `active_handlers` | PIPELINE-1 | the skills that handled the conversation, newest first |
| `converse_handlers`, `response_mode` | CONVERSE-1 | the converse poll and the skill that waits for an answer |
| `persona_id` | PERSONA-1 | the active persona |

### Read a session from the wire

`Session.deserialize` takes JSON text, bytes, a dictionary or `None`. It raises `MalformedSession` for text that is not valid JSON and for a root that is not an object.

`Session.from_dict` takes a dictionary:

- It drops an unknown key.
- It logs a warning for a `null` value or a malformed field, omits that field, and keeps the others.
- It gives no warning when it omits a `location` or a `response_mode` that is not a dictionary, or a malformed key of `location`.
- It raises `MalformedSession` for a combination that the constructor refuses, such as `lang` inside `secondary_langs`.

The constructor raises `MalformedSession` for a value of the wrong type. `location` and `response_mode` are exceptions: the constructor drops a value that is not a dictionary. It also drops a malformed key of `location`. It drops a handler entry that has no `skill_id`. It raises for a `skill_id` that is not a string and for an `activated_at` that is not a finite number. An entry with no `activated_at` gets the current time.

### Handler lists

| Method | Does |
| :--- | :--- |
| `add_active_handler(skill_id)` | puts the skill first in `active_handlers` |
| `remove_active_handler(skill_id)` | removes it |
| `add_converse_handler(skill_id)` | puts the skill first in `converse_handlers`, with a limit of 64 |
| `remove_converse_handler(skill_id)` | removes it |
| `prune_converse_handlers(ttl)` | removes entries older than `ttl` seconds |
| `set_response_mode(skill_id, expires_at)` | gives the answer window to one skill |
| `clear_response_mode(skill_id=None)` | closes the window |
| `response_holder()` | the skill with an open window, or `None` |

The limit and the prune never remove the skill that holds an open answer window.

`Session` and `Message` have a hash. Two sessions with the same content are equal.

## SessionManager

`SessionManager` is the session store of an orchestrator. No specification defines this class. Import it from its module:

```python
from ovos_spec_tools.session import SessionManager
```

It stores only the session `"default"`. A named session belongs to its client. Its full state arrives on each message, and the manager keeps none of it. The unknown keys of an inbound session go back on the messages that the manager derives.

| Method | Does |
| :--- | :--- |
| `fold_inbound(message)` | takes an inbound message and returns the session to run it on |
| `get(message=None)` | returns the session of a message and binds it to the message |
| `bind(message, session)` | binds a session object to a message |
| `update(sess)` | writes changes of the default session to the store |
| `get_default_session()` | returns the stored default session |
| `reset_default_session()` | replaces it with an empty one |

`fold_inbound` merges an inbound default session into the store, field by field. A field that the message does not carry keeps its stored value. The message cannot clear a field. In `intent_context`, a `null` entry removes its key.

A subclass of `Session` can be the stored type: set `session_cls`.

## Intent context

The intent context is a dictionary of entries. Each entry can have a `value`, a `turns_remaining` count and an `expires_at` time. The [OVOS-CONTEXT-1](https://github.com/OpenVoiceOS/architecture/blob/dev/intent-context.md) helpers work on this dictionary:

```python
from ovos_spec_tools import decrement, prune, resolve_key

print(resolve_key("location", "private", "weather.skill"))
print(resolve_key("location", "shared", "weather.skill"))

ctx = {"location": {"value": "Lisbon", "turns_remaining": 1},
       "old": {"value": "x", "turns_remaining": 0}}
prune(ctx)
print(sorted(ctx))
decrement(ctx)
print(ctx["location"]["turns_remaining"])
```

```text
weather.skill:location
location
['location']
0
```

A private key is `<owner_id>:<key>`, and a shared key is `<key>`. A private key with no owner is `None`.

The steps of one match are:

1. Call `prune(intent_context)`. It removes each entry that has expired or has no turns left.
2. Offer values to the matcher with `context_slot_candidates`.
3. Test `requires_context` and `excludes_context` with `gate_satisfied`.
4. After the match round, call `decrement(intent_context, only_keys=...)` with the keys that were left after the prune. Do this also when no intent matched. An entry that was added during the dispatch then keeps its turns.

| Function | Does |
| :--- | :--- |
| `is_live(entry, now=None)` | tests one entry |
| `resolve_key(key, scope, owner_id)` | gives the stored key |
| `normalize_declaration(entry)` | gives one declaration as `{key, scope}` |
| `gate_satisfied(intent_context, requires, excludes, owner_id)` | tests the context gate of an intent |
| `context_slot_candidates(intent_context, slot_names, owner_id)` | gives live values for slot names |
| `context_supplied_slots(intent_context, requires, slot_names, owner_id)` | gives the slots that the context fills after a match |
| `prune(intent_context)` | removes dead entries |
| `decrement(intent_context, only_keys=None)` | lowers `turns_remaining` |
| `enforce_cap(intent_context, max_entries=1024)` | limits the number of entries, and removes the entry closest to its end first |

These functions change the dictionary in place where they remove or lower entries.

---
[← Bus messages](message.md) · [Home](index.md) · [Next →](bus-namespaces.md)
