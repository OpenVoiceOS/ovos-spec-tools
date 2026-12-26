# Bus topics and the legacy bridge
<!-- agent-hint
covers: the SpecMessage topics, the legacy topic map, the bridge between them and the intent dispatch topics
source: ovos_spec_tools/messages.py, ovos_spec_tools/intent_topics.py
generated: no
verify: python3 docs/check_examples.py
see: intents.md
-->

OVOS bus topics have two sets of names: the legacy names, such as `speak`, and the `ovos.*` names of the specifications, such as `ovos.utterance.speak`. This page describes the names that the library holds and how a bus can serve both sets.

## SpecMessage

`SpecMessage` is a string enum of static `ovos.*` topics. A member is its topic:

```python
from ovos_spec_tools import SpecMessage

str(SpecMessage.STOP)              # 'ovos.stop'
SpecMessage.SPEAK == "ovos.utterance.speak"   # True
```

| Spec | Members |
| :--- | :--- |
| PIPELINE-1, TRANSFORM-1 | `UTTERANCE`, `SPEAK`, `UTTERANCE_HANDLED`, `UTTERANCE_CANCELLED`, `INTENT_MATCHED`, `INTENT_UNMATCHED`, `INTENT_HANDLER_START`, `INTENT_HANDLER_COMPLETE`, `INTENT_HANDLER_ERROR` |
| INTENT-4 | `INTENT_REGISTER_KEYWORD`, `INTENT_REGISTER_TEMPLATE`, `INTENT_DEREGISTER`, `INTENT_ENABLE`, `INTENT_DISABLE`, `ENTITY_REGISTER`, `ENTITY_DEREGISTER`, `SKILL_DEREGISTER`, `INTENT_LIST`, `INTENT_LIST_RESPONSE`, `INTENT_DESCRIBE`, `INTENT_DESCRIBE_RESPONSE` |
| STOP-1 | `STOP_PING`, `STOP_PONG`, `STOP` |
| AUDIO-1 | `SPEAK_B64`, `AUDIO_SPEECH`, `AUDIO_QUEUE`, `AUDIO_PLAY_SOUND`, `AUDIO_STOP`, `AUDIO_IS_SPEAKING`, `AUDIO_OUTPUT_STARTED`, `AUDIO_OUTPUT_ENDED`, `MIC_LISTEN` |
| AUDIO-IN-1 | `LISTENER_RECORD_STARTED`, `LISTENER_RECORD_ENDED`, `LISTENER_SLEEP`, `LISTENER_AWOKEN` |
| SESSION-1 | `SESSION_REJECTED` |
| CONVERSE-1 | `CONVERSE_ACTIVE_LIST`, `CONVERSE_ACTIVE_LIST_RESPONSE`, `CONVERSE_PING`, `CONVERSE_PONG` |
| PERSONA-1 | `PERSONA_QUERY`, `PERSONA_ANSWER`, `PERSONA_LIST`, `PERSONA_LIST_RESPONSE`, `PERSONA_REGISTER`, `PERSONA_DEREGISTER`, `PERSONA_ACTIVATED`, `PERSONA_DISMISSED` |
| FALLBACK-1 | `FALLBACK_REGISTER`, `FALLBACK_DEREGISTER`, `FALLBACK_PING`, `FALLBACK_PONG` |
| COMMON-QUERY-1 | `COMMON_QUERY_PING`, `COMMON_QUERY_PONG` |
| TRANSFORM-1 | `TRANSFORMER_AUDIO_LIST`, `TRANSFORMER_AUDIO_LIST_RESPONSE`, `TRANSFORMER_UTTERANCE_LIST`, `TRANSFORMER_UTTERANCE_LIST_RESPONSE`, `TRANSFORMER_METADATA_LIST`, `TRANSFORMER_METADATA_LIST_RESPONSE`, `TRANSFORMER_INTENT_LIST`, `TRANSFORMER_INTENT_LIST_RESPONSE`, `TRANSFORMER_DIALOG_LIST`, `TRANSFORMER_DIALOG_LIST_RESPONSE`, `TRANSFORMER_TTS_LIST`, `TRANSFORMER_TTS_LIST_RESPONSE` |
| OCP-1 | `COMMON_PLAY_PLAY`, `COMMON_PLAY_SEARCH`, `COMMON_PLAY_PAUSE`, `COMMON_PLAY_RESUME`, `COMMON_PLAY_STOP`, `COMMON_PLAY_NEXT`, `COMMON_PLAY_PREVIOUS`, `COMMON_PLAY_SEEK`, `COMMON_PLAY_PLAYER_STATE`, `COMMON_PLAY_MEDIA_STATE`, `COMMON_PLAY_TRACK_STATE` |
| SCHEDULER-1 | `SCHEDULER_SCHEDULE`, `SCHEDULER_SCHEDULE_RESPONSE`, `SCHEDULER_CANCEL`, `SCHEDULER_CANCEL_RESPONSE`, `SCHEDULER_GET`, `SCHEDULER_GET_RESPONSE`, `SCHEDULER_LIST`, `SCHEDULER_LIST_RESPONSE`, `SCHEDULER_READY`, `SCHEDULER_MISSED` |

Some static topics of the specifications have no member ([issue #249](https://github.com/OpenVoiceOS/ovos-spec-tools/issues/249)). Topics that hold a skill ID, such as `<skill_id>:<intent_name>`, are not members. Topics that no specification defines, such as `ovos.context.set`, are not members.

## The legacy map

`MIGRATION_MAP` maps each legacy topic to the `SpecMessage` that replaces it. `SPEC_TO_LEGACY` is the reverse map.

| Legacy topic | `SpecMessage` | Payload |
| :--- | :--- | :--- |
| `recognizer_loop:utterance` | `UTTERANCE` | copied |
| `speak` | `SPEAK` | copied |
| `recognizer_loop:audio_output_start` | `AUDIO_OUTPUT_STARTED` | copied |
| `recognizer_loop:audio_output_end` | `AUDIO_OUTPUT_ENDED` | copied |
| `mycroft.mic.listen` | `MIC_LISTEN` | copied |
| `speak:b64_audio` | `SPEAK_B64` | copied |
| `speak:b64_audio.response` | `AUDIO_SPEECH` | copied |
| `mycroft.audio.queue` | `AUDIO_QUEUE` | copied |
| `mycroft.audio.play_sound` | `AUDIO_PLAY_SOUND` | copied |
| `mycroft.audio.speak.status` | `AUDIO_IS_SPEAKING` | copied |
| `mycroft.audio.speech.stop` | `AUDIO_STOP` | copied |
| `recognizer_loop:record_begin` | `LISTENER_RECORD_STARTED` | copied |
| `recognizer_loop:record_end` | `LISTENER_RECORD_ENDED` | copied |
| `recognizer_loop:sleep` | `LISTENER_SLEEP` | copied |
| `mycroft.awoken` | `LISTENER_AWOKEN` | copied |
| `skill.stop.pong` | `STOP_PONG` | copied |
| `mycroft.stop` | `STOP` | copied |
| `ovos.skills.fallback.register` | `FALLBACK_REGISTER` | copied |
| `ovos.skills.fallback.deregister` | `FALLBACK_DEREGISTER` | copied |
| `ovos.skills.fallback.ping` | `FALLBACK_PING` | copied |
| `ovos.skills.fallback.pong` | `FALLBACK_PONG` | copied |
| `complete_intent_failure` | `INTENT_UNMATCHED` | copied |
| `detach_intent` | `INTENT_DEREGISTER` | reshaped |
| `detach_skill` | `SKILL_DEREGISTER` | copied |
| `mycroft.skill.enable_intent` | `INTENT_ENABLE` | reshaped |
| `mycroft.skill.disable_intent` | `INTENT_DISABLE` | reshaped |

`MIGRATION_PAYLOAD_TRANSFORMS` holds the functions for the reshaped pairs:

- `detach_intent` sends `{"intent_name": "<skill_id>:<name>"}`. `ovos.intent.deregister` sends `{"skill_id": ..., "intent_name": ...}`.
- The enable and disable pairs keep only `intent_name`. The legacy payload has no `skill_id` and no `lang`.

The map does not hold these topics:

- The registration messages. Several legacy messages become one `ovos.intent.register.keyword` message, so a topic rename cannot do it.
- The handler topics `ovos.intent.handler.start`, `.complete` and `.error`. The orchestrator sends them. The skill framework keeps its own legacy signal.

A targeted stop, `<skill_id>:stop`, also has a legacy twin: `<skill_id>.stop`. The library maps only this direction.

`migration_counterpart` gives the other name of a topic:

```python
from ovos_spec_tools import migration_counterpart

migration_counterpart("speak")                 # 'ovos.utterance.speak'
migration_counterpart("ovos.utterance.speak")  # 'speak'
migration_counterpart("some.app.topic")        # None
```

`mirror_counterpart` does the same, and then also looks at [intent topics](#intent-dispatch-topics).

## The bridge: NamespaceTranslator

`NamespaceTranslator` holds the rules of a bus that serves both sets of names. It does no network work. `ovos-bus-client` and the `FakeBus` of `ovos-utils` use it. No specification requires this behaviour.

```python
from ovos_spec_tools import NamespaceTranslator

translator = NamespaceTranslator(modernize=True, emit_legacy=True, window=1.0)
translator.counterpart_topics("speak")                 # ['ovos.utterance.speak']
translator.counterpart_topics("ovos.utterance.speak")  # ['speak']
translator.counterpart_topics("some.app.topic")        # []
translator.translate_payload("ovos.intent.deregister", "detach_intent",
                             {"skill_id": "my.skill", "intent_name": "hello"})
# {'intent_name': 'my.skill:hello'}
```

| Argument | Default | Effect |
| :--- | :--- | :--- |
| `modernize` | `True` | a legacy topic also goes out on its `ovos.*` name |
| `emit_legacy` | `True` | an `ovos.*` topic also goes out on its legacy name |
| `window` | `1.0` | seconds in which a second copy counts as the mirror |

`is_migrated(topic)` tests if a topic is part of the map or is a targeted stop, `<skill_id>:stop`. `has_mirror(topic)` also counts intent topics.

### The mirror guard

A handler that listens on both names would run two times. `new_mirror_guard()` returns a function `is_mirror(message)`. Make one function for each handler.

```python
from ovos_spec_tools import Message

guard = translator.new_mirror_guard()
guard(Message("speak", {"utterance": "hi"}))                 # False
guard(Message("ovos.utterance.speak", {"utterance": "hi"}))  # True
```

A message is a mirror when all of these are true:

- It has the same `data` and `context` as a message that the guard saw less than `window` seconds before.
- That message had the counterpart topic, not the same topic.

A repeat of one topic is not a mirror. The guard compares the payloads as they are. Thus it does not find the mirror when the bridge changes the payload. The handler then runs two times for a `detach_intent`, `ovos.intent.deregister`, `ovos.intent.enable` or `ovos.intent.disable` message ([issue #248](https://github.com/OpenVoiceOS/ovos-spec-tools/issues/248)).

## Intent dispatch topics

The topic that starts an intent handler is `<skill_id>:<intent_name>`. Some skills listen on a form with the `.intent` suffix of the resource file, such as `my.skill:food.order.intent`. Use the form without the suffix when you write a skill.

```python
from ovos_spec_tools import canonical_intent_topic, is_intent_topic, legacy_intent_topic

is_intent_topic("skill.foo:play")                 # True
is_intent_topic("recognizer_loop:utterance")      # False
canonical_intent_topic("skill.foo:play.intent")   # 'skill.foo:play'
legacy_intent_topic("skill.foo:play")             # 'skill.foo:play.intent'
```

`is_intent_topic` needs a `:` with text on both sides. It returns `False` for a topic of the legacy map, and for these names:

| Set | Names |
| :--- | :--- |
| `NON_SKILL_NAMESPACES` (first part) | `converse`, `gui`, `mycroft`, `ovos`, `padatious`, `play`, `question`, `recognizer_loop`, `speak`, `stop` |
| `RESERVED_INTENT_NAMES` (last part) | `common_query`, `converse`, `fallback`, `response`, `stop` |

The other two functions change only the part after the last `:`, and they leave other topics as they are. `intent_topic_counterpart(topic)` gives the other spelling, or `None`. `INTENT_FILE_SUFFIX` is `".intent"`.

`ovos-bus-client` uses these functions to serve both spellings. When it receives a suffixed topic, it also runs the handlers of the canonical topic.

---
[← Sessions and intent context](sessions-and-context.md) · [Home](index.md) · [Next →](intents.md)
