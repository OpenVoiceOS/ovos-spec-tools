# Bus namespaces: the legacy ↔ `ovos.*` migration
<!-- agent-hint
covers: the spec topic names, the legacy topic map and the bridge between them
source: ovos_spec_tools/messages.py
generated: no
verify: python3 docs/check_page.py docs/bus-namespaces.md
see: linting.md
-->

OVOS bus topics span two namespaces: the Mycroft-era names
(`speak`, `recognizer_loop:utterance`, `mycroft.stop`, …)
and the `ovos.*` namespace the specifications define
(`ovos.utterance.speak`, `ovos.utterance.handle`,
`ovos.intent.handler.start`, …).

`ovos-spec-tools` owns the **vocabulary** of the mapping between them:

- `SpecMessage`: the enum of spec-defined `ovos.*` topics.
- `MIGRATION_MAP` + `NamespaceTranslator`: the rename map and the
  dual-emit/dedup bridge logic, both in `ovos_spec_tools/messages.py`.

> **The wire bridge is live.** `ovos-bus-client` runs `NamespaceTranslator`
> on the receive path so a deployment can cross from legacy to `ovos.*`
> topics without a flag day. Both directions — legacy → `ovos.*` and
> `ovos.*` → legacy — translate by default; the `emit_legacy` and
> `modernize` arguments of `NamespaceTranslator` (both `True` by default)
> turn each direction on or off. `NamespaceTranslator` and `MIGRATION_MAP`, defined here in
> `ovos_spec_tools/messages.py`, are the implementation `ovos-bus-client`
> imports and runs.
>
> Removal of this bridge is scheduled, not done. The kill-switch is
> tracked in the still-open
> [`ovos-bus-client` PR #272](https://github.com/OpenVoiceOS/ovos-bus-client/pull/272)
> and will land only once the fleet has upgraded — it has **not**
> happened yet.

Everything here references the spec that *owns* each topic, so a reader can
always answer "which document made this a topic?" See the
[spec traceability map](spec-traceability.md) for the full index.

## `SpecMessage`: the spec topic vocabulary

`SpecMessage` is a `str` enum (OVOS-MSG-1 §2.1 topics are strings, so a
member *is* a usable topic):

```python
from ovos_spec_tools import SpecMessage, Message

bus.on(SpecMessage.SPEAK, handler)                 # 'ovos.utterance.speak'
bus.emit(Message(SpecMessage.UTTERANCE, {...}))    # 'ovos.utterance.handle'
str(SpecMessage.STOP)            # 'ovos.stop'  (StrEnum-like)
```

Referencing `SpecMessage.SPEAK` instead of the bare string makes code
self-documenting: a `SpecMessage` member is *provably* spec-defined. A bare
string is visibly legacy or implementation-specific. The source and the
[spec traceability map](spec-traceability.md) cite the owning section of each
member. The tables below show the main groups.

| Group | Owning spec | Topics |
|---|---|---|
| Utterance lifecycle | OVOS-PIPELINE-1 §9 | `UTTERANCE` (§9.1), `SPEAK` (§9.6), `UTTERANCE_HANDLED` (§9.5), `UTTERANCE_CANCELLED` (OVOS-TRANSFORM-1 §8.2), `INTENT_MATCHED` (§9.2), `INTENT_UNMATCHED` (§9.3), `POLICY_DENIED` (§9.7) |
| Handler-lifecycle trio | OVOS-PIPELINE-1 §8 | `INTENT_HANDLER_START`, `INTENT_HANDLER_COMPLETE`, `INTENT_HANDLER_ERROR` |
| Registration / management | OVOS-INTENT-4 §§5-8 | `INTENT_REGISTER_KEYWORD` (§5), `INTENT_REGISTER_TEMPLATE` (§6), `ENTITY_REGISTER` (§7), `INTENT_DEREGISTER` (§8.2), `ENTITY_DEREGISTER` (§8.3), `SKILL_DEREGISTER` (§8.4), `INTENT_ENABLE`/`INTENT_DISABLE` (§8.5), `SKILL_LOADED` (§8.6) |

| Group | Owning spec | Topics |
|---|---|---|
| Introspection | OVOS-INTENT-4 §10 | `INTENT_LIST`, `INTENT_LIST_RESPONSE`, `INTENT_DESCRIBE`, `INTENT_DESCRIBE_RESPONSE`, `SKILLS_LIST`, `SKILLS_LIST_RESPONSE` |
| Stop cascade | OVOS-STOP-1 §4-§5 | `STOP_PING` (§4.2), `STOP_PONG` (§4.2), `STOP` (§5.3) |
| Listener lifecycle | OVOS-AUDIO-IN-1 §5-§6 | `STT_FAILED` (§5), `LISTENER_RECORD_STARTED` (§6.1), `LISTENER_RECORD_ENDED` (§6.2), `LISTENER_SLEEP` (§6.3), `LISTENER_WAKE` (§6.4), `LISTENER_AWOKEN` (§6.4), `LISTENER_WAKEWORD` (§6.5) |
| Mic / audio output | OVOS-AUDIO-1 §4.4, §5 | `MIC_LISTEN` (§4.4), `AUDIO_OUTPUT_STARTED` (§5.1), `AUDIO_OUTPUT_ENDED` (§5.2), `AUDIO_IS_SPEAKING` and `AUDIO_IS_SPEAKING_RESPONSE` (§5.3), `AUDIO_OUTPUT_VISEMES` (§5.4) |

| Group | Owning spec | Topics |
|---|---|---|
| Common query | OVOS-COMMON-QUERY-1 §6-§7 | `COMMON_QUERY_PING`, `COMMON_QUERY_PONG`, `COMMON_QUERY_REQUEST`, `COMMON_QUERY_RESPONSE` |
| Media player requests | OVOS-OCP-1 §4.2-§4.3 | `COMMON_PLAY_PLAY`, `COMMON_PLAY_SEARCH`, `COMMON_PLAY_SEARCH_START`, `COMMON_PLAY_SEARCH_END`, `COMMON_PLAY_ANNOUNCE`, and the controls such as `COMMON_PLAY_PAUSE`, `COMMON_PLAY_DUCK` and `COMMON_PLAY_SHUFFLE_SET` |
| Media player state | OVOS-OCP-1 §4.4 | `COMMON_PLAY_PLAYER_STATE`, `COMMON_PLAY_MEDIA_STATE`, `COMMON_PLAY_TRACK_STATE`, and the queries `COMMON_PLAY_STATUS` (answer: `COMMON_PLAY_STATUS_RESPONSE`), `COMMON_PLAY_COLLECTION` (answer: `COMMON_PLAY_COLLECTION_RESPONSE`), `COMMON_PLAY_DISAMBIGUATION`, `COMMON_PLAY_LIKES` |
| Agent tools | OVOS-TOOLS-1 §4-§5 | `PERSONA_TOOLS_DISCOVER`, `PERSONA_TOOLS_CALL`, `TOOLS_LIST`, `TOOLS_GET`, `TOOLS_INVOKE`, `TOOLS_RELOAD`, each with a `_RESPONSE` member |
| Plugin installation | OVOS-INSTALL-1 §2, §4 | `PIP_INSTALL`, `PIP_UNINSTALL`, each with a `_COMPLETE` and a `_FAILED` member |

The listener lifecycle signals live on the `ovos.listener.*` namespace
(OVOS-AUDIO-IN-1 §6). `STT_FAILED` reports a capture with no usable
transcription (§5). The mic re-open flag and audio-output session signals
belong to the audio-output service (OVOS-AUDIO-1 §4.4, §5).

## `MIGRATION_MAP`: the rename map

`MIGRATION_MAP` maps each **legacy** topic to the `SpecMessage` that
supersedes it. `SPEC_TO_LEGACY` is its reverse, and `migration_counterpart`
resolves either direction:

```python
from ovos_spec_tools import migration_counterpart

migration_counterpart("speak")                 # 'ovos.utterance.speak'
migration_counterpart("ovos.utterance.speak")  # 'speak'
migration_counterpart("some.app.topic")        # None  (does not migrate)
```

Each entry encodes one spec rename. A sample:

| Legacy topic | `SpecMessage` | Spec § |
|---|---|---|
| `recognizer_loop:utterance` | `UTTERANCE` | PIPELINE-1 §9.1 |
| `speak` | `SPEAK` | PIPELINE-1 §9.6 |
| `complete_intent_failure` | `INTENT_UNMATCHED` | PIPELINE-1 §9.3 |

| Legacy topic | `SpecMessage` | Spec § |
|---|---|---|
| `skill.stop.pong` | `STOP_PONG` | STOP-1 §4.2 |
| `mycroft.stop` | `STOP` | STOP-1 §5.3 |
| `detach_intent` | `INTENT_DEREGISTER` | INTENT-4 §8.2 |
| `mycroft.skill.enable_intent` | `INTENT_ENABLE` | INTENT-4 §8.5 |

### Two deliberate exclusions

The bridge mirrors the **payload verbatim** (see below), so only renames that
need no payload transformation can live in the map. Two spec renames are
intentionally *not* mapped:

1. **INTENT-4 §5-§7 registration.** The rename is not 1:1. Legacy Adapt emits
   *N* `register_vocab` messages plus one `register_intent` (the intent
   references its vocab by name). INTENT-4 §5.2 consolidates all of that into
   **one** `ovos.intent.register.keyword` Message with the vocab descriptors
   **inlined** (§5.1).

   A transparent bus bridge cannot synthesize that N→1 join. It would have to
   buffer and merge messages it has no schema for, so registration is
   adopted in the **producer** (`ovos_workshop/intents.py`) and
   **consumers** (the pipeline plugins), not bridged here.

2. **STOP-1 per-skill ping placeholders.** The legacy stoppability handshake
   used per-skill topics shaped `{skill_id}.stop.ping` / `{skill_id}.stop`
   (OVOS-MSG-1 §2.1.1 *runtime-assembled* topics). STOP-1 §4.2/§5.3 replace
   them with the single broadcast `ovos.stop.ping` / `ovos.stop`.

   A `{skill_id}.*` placeholder is not a static string, so it cannot be a
   dict key. That migration is handled by producers/consumers subscribing on
   both forms.

> A subtlety: some mapped entries are commented "payload restructured to
> `{skill_id, intent_name}`" (the handler trio, the INTENT-4 management
> topics). The bridge *itself* still transforms nothing.
>
> Once the **producer** adopts the modern payload shape, the mirror carries
> that already-modern payload on the legacy topic too. The restructure is
> producer-side adoption. The map owns only the topic rename. The two are
> composed, never conflated.

## The transparent bridge: `NamespaceTranslator`

`NamespaceTranslator` is the reference implementation of the **dual-emit
bus bridge**. `ovos-bus-client`'s `MessageBusClient` delegates to it on
the receive path today, so a shipped bus client runs this bridge by
default (see the note above). The class lives in
`ovos_spec_tools/messages.py`; `ovos-bus-client` imports it rather than
reimplementing the mapping, and the same class also serves tooling that
needs to reason about the legacy/spec topic pairing (linters, migration
scripts).

```python
from ovos_spec_tools import NamespaceTranslator
xlat = NamespaceTranslator(modernize=True, emit_legacy=True, window=1.0)
```

| Flag | Effect |
|---|---|
| `modernize` | emitting a **legacy** topic also emits its `ovos.*` counterpart, carries the migration forward |
| `emit_legacy` | emitting an `ovos.*` topic also emits the legacy counterpart, keeps un-migrated consumers working |
| `window` | the **mirror window** (seconds) for receive-side dedup (below) |

### Send side: `counterpart_topics`

When a producer emits one topic, the bus asks the translator which extra
topic to mirror onto, then re-emits the **same payload** there:

```python
xlat.counterpart_topics("speak")                 # ['ovos.utterance.speak']
xlat.counterpart_topics("ovos.utterance.speak")  # ['speak']
xlat.counterpart_topics("some.app.topic")        # []  (never mirrored)
```

At most one counterpart per topic. The flags gate each direction
independently (a `modernize`-only bus mirrors legacy→spec but not the
reverse).

### Receive side: `new_mirror_guard` and the mirror window

A handler subscribed to **both** namespaces would otherwise fire twice on a
dual-emit. `new_mirror_guard()` returns a stateful predicate
`is_mirror(message) -> bool`, **one per handler**, each with private
`seen` state, that the bus uses to run the handler exactly once:

```python
guard = xlat.new_mirror_guard()
guard(Message("speak", {"utterance": "hi"}))                 # False, first arrival, run it
guard(Message("ovos.utterance.speak", {"utterance": "hi"}))  # True, mirror, drop it
```

Mirror-window semantics, precisely:

- A Message is a **mirror** iff a recently-seen Message had the same
  payload+context fingerprint, a **different** `msg_type`, **and** that
  earlier type's `migration_counterpart` equals this one, i.e. the same
  event re-delivered on the counterpart topic. The payload fingerprint is
  order-independent (OVOS-MSG-1 §6: key order is not significant).
- Two genuine events on the **same** topic are never suppressed. Identical
  repeats on one topic are real repeats, not a mirror.

- Entries older than `window` are evicted before each check, so a
  counterpart that arrives *after* the window counts as a new event. The
  bridge only ever collapses a near-simultaneous dual-emit **pair**, never
  two deliberate emissions spaced apart.
- The guard is defensive: anything not Message-shaped (no `msg_type` /
  `data` / `context`, or an unfingerprintable payload) returns `False`.
  It never drops what it cannot prove is a mirror.

## Worked example: a skill says "hello" during the migration

A skill emits the modern spec topic only:

```python
bus.emit(Message(SpecMessage.SPEAK, {"utterance": "hello"}))   # 'ovos.utterance.speak'
```

On a bus configured `emit_legacy=True`:

1. **Send.** The bus emits `ovos.utterance.speak`, then calls
   `counterpart_topics("ovos.utterance.speak")` → `['speak']` and re-emits
   the **same** `{"utterance": "hello"}` payload on the legacy `speak`
   topic. Old TTS components still listening on `speak` receive it.

2. **Receive.** A modernized audio component subscribed to *both*
   `ovos.utterance.speak` and `speak` runs its `is_mirror` guard:
   - `ovos.utterance.speak` arrives first → `False` → handler runs once.
   - `speak` arrives within the window, same payload, counterpart topic →
     `True` → dropped.

The skill wrote one modern emission. Legacy and modern consumers both got
exactly one delivery. When the migration completes and `emit_legacy` is
turned off, the legacy mirror simply stops, with no skill code changes.

## Intent dispatch topics — the `.intent` suffix

A second, smaller migration rides the same `emit_legacy` convention. The
per-intent dispatch topic is `<skill_id>:<intent_name>` (OVOS-MSG-1 §2.1.1).
Old `ovos-workshop` releases built that topic from the padatious resource
**filename**, so a `food.order.intent` resource became the wire topic
`<skill_id>:food.order.intent` — the authoring extension leaked onto the bus.
Current workshop registers the canonical `<skill_id>:food.order`.

Containerized skills built against an old workshop still subscribe to the
suffixed topic over the real bus, so the two spellings must coexist for a
while. `intent_topics` holds that compat, and nothing else does.

```python
from ovos_spec_tools import (canonical_intent_topic, is_intent_topic,
                             legacy_intent_topic)

is_intent_topic("skill.foo:play")                    # True (":" rule)
canonical_intent_topic("skill.foo:play.intent")      # 'skill.foo:play'
legacy_intent_topic("skill.foo:play")                # 'skill.foo:play.intent'
```

Both functions are idempotent, and both leave non-intent topics alone. Only
the part after the **last** colon is touched, so a `skill_id` that itself ends
in `.intent` survives.

A bus bridges the gap with two stateless rules:

1. **Send.** For every canonical intent topic it emits, it also sends the
   `legacy_intent_topic` twin, marked in `context` as a twin. The canonical
   frame goes first.
2. **Receive.** For every suffixed intent topic it receives *without* that
   marker, it also dispatches the `canonical_intent_topic` form to local
   handlers.

The marker is the deduplication. A canonical frame and its marked twin fire
the canonical handlers exactly once, because rule 2 skips marked frames.
Suffixed traffic from a genuinely old emitter carries no marker, so rule 2
modernizes it. No registry of who listens to what is needed: a twin nobody
listens to costs a few ignored bytes.

Neither the suffixed topic nor the re-emit is normative. The suffix is
historical leakage; new producers and consumers use canonical topics only.

## What this is *not*

The bridge is a **topic rename**, not a payload translator and not a
correlation mechanism. It never invents fields, never joins messages (hence
exclusion 1), and never touches `context` routing or `session`, those follow
the OVOS-MSG-1 §5 derivation rules implemented by [`Message`](message.md).

## See also

- [Bus messages](message.md), the OVOS-MSG-1 envelope and the `forward` /
  `reply` / `response` derivations these topics ride on.
- [Keyword intents](intents.md) — `IntentBuilder` / `Intent`, the
  OVOS-INTENT-4 §5 registration payloads whose dispatch topics this page
  normalizes.
- [Spec traceability](spec-traceability.md), every public symbol mapped to
  its authoritative spec section.

---
[← Sessions and context](sessions-and-context.md) · [Home](index.md) · [Next →](intents.md)
