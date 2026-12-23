"""The ``ovos.*`` bus topics that the OVOS specifications define, and the bridge
between them and the legacy Mycroft topics.

:class:`SpecMessage` holds the static topics. :data:`MIGRATION_MAP` pairs each
legacy topic with its replacement. :class:`NamespaceTranslator` gives a bus the
counterpart topic, the payload in the shape of the recipient, and the guard
that drops the mirrored copy on receive. No specification requires the dual
emit: it is the policy of this migration tooling.

A topic that is assembled at runtime (OVOS-MSG-1 §2.1.1), such as
``<skill_id>:<intent_name>``, is not an enum member. A topic that only
OVOS-GUI-1 defines, such as ``ovos.notification.set``, is not a member while
that specification is work in progress. ``ovos.session.start``,
``ovos.session.update_default`` and ``ovos.context.set`` / ``.unset`` /
``.clear`` are not members either: no specification defines them (SESSION-2
§1, OVOS-CONTEXT-1 §7).
"""
import json as _json
import re as _re
import threading
import time
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Tuple
from ovos_spec_tools.intent_topics import intent_topic_counterpart


class SpecMessage(str, Enum):
    """The static ``ovos.*`` topics of the specifications.

    A member is a ``str``, so it is a topic: ``bus.on(SpecMessage.SPEAK, handler)``.
    """

    def __str__(self) -> str:
        # ``str()`` gives the topic, as a ``StrEnum`` member does.
        return self.value

    # --- OVOS-PIPELINE-1 §9 utterance-layer topics ---
    #: §9.1 — utterance-layer entry point; producer→orchestrator (also the
    #: AUDIO-IN-1 §5 emission target).
    UTTERANCE = "ovos.utterance.handle"
    #: §9.6 — natural-language output exit point; handler→output layer.
    SPEAK = "ovos.utterance.speak"
    #: §9.5 — universal end-marker, exactly one per entry Message.
    UTTERANCE_HANDLED = "ovos.utterance.handled"
    #: OVOS-TRANSFORM-1 §8.2 — terminal event, utterance cancelled by a
    #: transformer ("new; defined here"); MUST be followed by UTTERANCE_HANDLED.
    #: PIPELINE-1 §6.4 references it as a terminal outcome but does not own it.
    UTTERANCE_CANCELLED = "ovos.utterance.cancelled"
    #: §9.2 — match notification (NOT a dispatch), broadcast.
    INTENT_MATCHED = "ovos.intent.matched"
    #: §9.3 — emitted when pipeline iteration claimed no match, broadcast.
    INTENT_UNMATCHED = "ovos.intent.unmatched"
    # §8 handler-lifecycle trio — orchestrator-emitted around each dispatch,
    # each ``forward``-derived from the dispatch Message (§8, MSG-1 §5.1).
    INTENT_HANDLER_START = "ovos.intent.handler.start"      # §8.1 before invoke
    INTENT_HANDLER_COMPLETE = "ovos.intent.handler.complete"  # §8.1 normal return
    INTENT_HANDLER_ERROR = "ovos.intent.handler.error"       # §8.1 raised/timeout
    #: §9.7 — a policy field denied something; the denying component → broadcast.
    POLICY_DENIED = "ovos.policy.denied"

    # --- OVOS-INTENT-4 registration / management / introspection topics ---
    #: §5 — register a keyword intent (vocab descriptors inlined, §5.1/§5.2).
    INTENT_REGISTER_KEYWORD = "ovos.intent.register.keyword"
    #: §6 — register a template intent.
    INTENT_REGISTER_TEMPLATE = "ovos.intent.register.template"
    #: §8.2 — remove one intent (the (skill_id, intent_name[, lang]) triple).
    INTENT_DEREGISTER = "ovos.intent.deregister"
    #: §8.5 — re-arm a previously disabled intent.
    INTENT_ENABLE = "ovos.intent.enable"
    #: §8.5 — suppress an intent without removing its definition.
    INTENT_DISABLE = "ovos.intent.disable"
    #: §7 — register an ``.entity`` value-set hint.
    ENTITY_REGISTER = "ovos.entity.register"
    #: §8.3 — remove one entity.
    ENTITY_DEREGISTER = "ovos.entity.deregister"
    #: §8.4 — remove everything owned by a skill_id.
    SKILL_DEREGISTER = "ovos.skill.deregister"
    #: §8.6 — a skill can receive dispatches; carries its capabilities; skill → broadcast.
    SKILL_LOADED = "ovos.skill.loaded"
    #: §10.1 — query the orchestrator-owned manifest (observer→orchestrator).
    INTENT_LIST = "ovos.intent.list"
    #: §10.1 — the ``.response`` reply to ``ovos.intent.list`` (MSG-1 §5.3).
    INTENT_LIST_RESPONSE = "ovos.intent.list.response"
    #: §10.2 — query the full definition of one intent.
    INTENT_DESCRIBE = "ovos.intent.describe"
    #: §10.2 — the ``.response`` reply to ``ovos.intent.describe`` (MSG-1 §5.3).
    INTENT_DESCRIBE_RESPONSE = "ovos.intent.describe.response"
    #: §10.3 — query the loaded skills and their capabilities (observer→orchestrator).
    SKILLS_LIST = "ovos.skills.list"
    #: §10.3 — the ``.response`` reply to ``ovos.skills.list`` (MSG-1 §5.3).
    SKILLS_LIST_RESPONSE = "ovos.skills.list.response"

    # --- OVOS-STOP-1 stop cascade topics ---
    #: §4.2 — broadcast stoppability query. The per-skill ``<skill_id>.stop.ping``
    #: placeholder form is NOT static-mappable (see MIGRATION_MAP).
    STOP_PING = "ovos.stop.ping"
    #: §4.2 — shared stoppability reply topic; pong is ``reply``-derived (MSG-1 §5.2).
    STOP_PONG = "ovos.stop.pong"
    #: §5.3 — universal stop broadcast; ``ovos.stop.*`` namespace is reserved by STOP-1.
    STOP = "ovos.stop"

    # --- OVOS-AUDIO-1 audio-OUTPUT service bus surface (§7, mandated) ---
    # Defined by OVOS-AUDIO-1 (audio-out.md), NOT by AUDIO-IN-1.
    #: §3.4 — remote-client rendering mode; same TTS pipeline as ``SPEAK`` but
    #: emits ``ovos.audio.speech`` (b64) instead of enqueueing local playback.
    SPEAK_B64 = "ovos.utterance.speak.b64"
    #: §4.3 — synthesised audio (base64) emitted for a ``SPEAK_B64`` Message; a
    #: bridge relays it to the remote client; audio-output → broadcast.
    AUDIO_SPEECH = "ovos.audio.speech"
    #: §4.1 — queue a sound for sequential (FIFO) scheduled playback; any → audio.
    AUDIO_QUEUE = "ovos.audio.queue"
    #: §4.2 — fire-and-forget instant sound, played immediately over the queue;
    #: any → audio.
    AUDIO_PLAY_SOUND = "ovos.audio.play_sound"
    #: §6 — stop audio output: clear the scheduled queue and terminate playback;
    #: any → audio.
    AUDIO_STOP = "ovos.audio.stop"
    #: §5.3 — query whether the audio output service is currently speaking;
    #: any → audio.
    AUDIO_IS_SPEAKING = "ovos.audio.is_speaking"
    #: §5.3 — the ``.response`` reply ``{"speaking": bool}`` (MSG-1 §5.3).
    AUDIO_IS_SPEAKING_RESPONSE = "ovos.audio.is_speaking.response"
    #: §5.1 — playback session started (idle→active); audio-output → broadcast.
    AUDIO_OUTPUT_STARTED = "ovos.audio.output.started"
    #: §5.2 — playback session ended (queue empty, last item done); audio-output
    #: → broadcast.
    AUDIO_OUTPUT_ENDED = "ovos.audio.output.ended"
    #: §5.4 — mouth shapes of the spoken item that begins playback; audio-output
    #: → broadcast.
    AUDIO_OUTPUT_VISEMES = "ovos.audio.output.visemes"
    #: §4.4 — re-open the mic after a ``listen: true`` item; audio-output →
    #: broadcast.
    MIC_LISTEN = "ovos.mic.listen"

    # --- OVOS-AUDIO-IN-1 failure and listener lifecycle signals (§5/§6, mandated) ---
    #: §5 — a capture gave no usable transcription, so no ``UTTERANCE`` follows;
    #: audio-input → broadcast.
    STT_FAILED = "ovos.stt.failed"
    #: §6.1 — voice-command capture began; audio-input → broadcast.
    LISTENER_RECORD_STARTED = "ovos.listener.record.started"
    #: §6.2 — voice-command capture ended; audio-input → broadcast.
    LISTENER_RECORD_ENDED = "ovos.listener.record.ended"
    #: §6.3 — controller → audio-input: enter sleep mode and suspend capture.
    LISTENER_SLEEP = "ovos.listener.sleep"
    #: §6.4 — controller → audio-input: leave sleep mode and resume capture.
    LISTENER_WAKE = "ovos.listener.wake"
    #: §6.4 — left sleep mode (sleep→awake transition); audio-input → broadcast.
    LISTENER_AWOKEN = "ovos.listener.awoken"
    #: §6.5 — a wake word triggered capture; audio-input → broadcast.
    LISTENER_WAKEWORD = "ovos.listener.wakeword"

    # --- OVOS-SESSION-1/SESSION-2 session lifecycle topics ---
    # SESSION-2 §2.7 defines no topic that pushes a session to a participant.
    #: SESSION-1 §2.5 — consumer drops a Message due to malformed carrier
    #: (context.session is not a JSON object); data carries msg_type and reason.
    SESSION_REJECTED = "ovos.session.rejected"

    # --- OVOS-CONVERSE-1 §6.1 active-handler introspection ---
    # The §6.2 poll pair below is static dotted, non-dispatch (§6.2 table);
    # only the §6.3 ``<skill_id>:{converse,response}`` dispatches are
    # runtime-templated (MSG-1 §2.1.1) and so are NOT static enum members.
    #: §6.1 — observer→orchestrator: snapshot ``session.converse_handlers``.
    CONVERSE_ACTIVE_LIST = "ovos.converse.active.list"
    #: §6.1 — the ``.response`` reply carrying ``{converse_handlers}`` (MSG-1 §5.3).
    CONVERSE_ACTIVE_LIST_RESPONSE = "ovos.converse.active.list.response"
    #: §6.2 — converse plugin's broadcast poll for the round; candidacy is
    #: decided by ``session.converse_handlers`` membership, not by topic.
    CONVERSE_PING = "ovos.converse.ping"
    #: §6.2 — candidate's poll reply ``{skill_id, result, error_code?}``.
    CONVERSE_PONG = "ovos.converse.pong"

    # --- OVOS-PERSONA-1 §11 bus surface ---
    #: §8.5 — out-of-band query to the active persona; any → persona.
    PERSONA_QUERY = "ovos.persona.query"
    #: §8.5 — the query response; persona → any component.
    PERSONA_ANSWER = "ovos.persona.answer"
    #: §8.7 — enumerate supported persona identities; any → persona.
    PERSONA_LIST = "ovos.persona.list"
    #: §8.7 — the ``.response`` supported-identity listing (MSG-1 §5.3).
    PERSONA_LIST_RESPONSE = "ovos.persona.list.response"
    #: §9 — register a persona at runtime; any → persona.
    PERSONA_REGISTER = "ovos.persona.register"
    #: §9 — deregister a persona at runtime; any → persona.
    PERSONA_DEREGISTER = "ovos.persona.deregister"
    #: §11 — a persona became active for a session (best-effort); persona → broadcast.
    PERSONA_ACTIVATED = "ovos.persona.activated"
    #: §11 — a persona was dismissed from a session (best-effort); persona → broadcast.
    PERSONA_DISMISSED = "ovos.persona.dismissed"

    # --- OVOS-FALLBACK-1 §9 bus surface ---
    # The §9 poll pair below is static dotted, broadcast/shared-reply; only
    # the §7 ``<skill_id>:fallback`` dispatch is runtime-templated
    # (MSG-1 §2.1.1) and so is NOT a static enum member.
    #: §3.1 — a skill registers itself as a fallback handler; skill → broadcast.
    FALLBACK_REGISTER = "ovos.fallback.register"
    #: §3.2 — a skill removes itself from the fallback registry; skill → broadcast.
    FALLBACK_DEREGISTER = "ovos.fallback.deregister"
    #: §6.1/§9 — one willingness query per round; fallback → all fallback skills.
    FALLBACK_PING = "ovos.fallback.ping"
    #: §6.1/§9 — claim or explicit decline, via ``reply``; skill → fallback.
    FALLBACK_PONG = "ovos.fallback.pong"

    # --- OVOS-COMMON-QUERY-1 §13 bus surface ---
    # The §3/§10 ``<pipeline_id>:common_query`` dispatch is runtime-templated
    # (MSG-1 §2.1.1) and so is NOT a static enum member.
    #: §6.1 — the wants-to-answer poll broadcast; plugin → all skills.
    COMMON_QUERY_PING = "ovos.common_query.ping"
    #: §6.2 — a skill claims it can answer, ``reply``-derived (MSG-1 §5.2);
    #: skill → plugin.
    COMMON_QUERY_PONG = "ovos.common_query.pong"
    #: §7.1 — full-answer request to the skill in ``data.skill_id``; plugin →
    #: claiming skill.
    COMMON_QUERY_REQUEST = "ovos.common_query.request"
    #: §7.1 — full answer or decline, ``reply``-derived (MSG-1 §5.2); claiming
    #: skill → plugin.
    COMMON_QUERY_RESPONSE = "ovos.common_query.response"

    # --- OVOS-TRANSFORM-1 §6 introspection (broadcast query / scatter response) ---
    # Six concrete static query/response pairs (one per §3 transformer chain);
    # the spec enumerates them, it does NOT define a templated
    # ``ovos.transformer.<type>.list`` pattern.
    #: §6/§3.1 — list loaded audio transformers; any → broadcast.
    TRANSFORMER_AUDIO_LIST = "ovos.transformer.audio.list"
    #: §6/§3.1 — scatter ``.response`` of loaded audio transformers (MSG-1 §5.3).
    TRANSFORMER_AUDIO_LIST_RESPONSE = "ovos.transformer.audio.list.response"
    #: §6/§3.2 — list loaded utterance transformers; any → broadcast.
    TRANSFORMER_UTTERANCE_LIST = "ovos.transformer.utterance.list"
    #: §6/§3.2 — scatter ``.response`` of loaded utterance transformers.
    TRANSFORMER_UTTERANCE_LIST_RESPONSE = "ovos.transformer.utterance.list.response"
    #: §6/§3.3 — list loaded metadata transformers; any → broadcast.
    TRANSFORMER_METADATA_LIST = "ovos.transformer.metadata.list"
    #: §6/§3.3 — scatter ``.response`` of loaded metadata transformers.
    TRANSFORMER_METADATA_LIST_RESPONSE = "ovos.transformer.metadata.list.response"
    #: §6/§3.4 — list loaded intent transformers; any → broadcast.
    TRANSFORMER_INTENT_LIST = "ovos.transformer.intent.list"
    #: §6/§3.4 — scatter ``.response`` of loaded intent transformers.
    TRANSFORMER_INTENT_LIST_RESPONSE = "ovos.transformer.intent.list.response"
    #: §6/§3.5 — list loaded dialog transformers; any → broadcast.
    TRANSFORMER_DIALOG_LIST = "ovos.transformer.dialog.list"
    #: §6/§3.5 — scatter ``.response`` of loaded dialog transformers.
    TRANSFORMER_DIALOG_LIST_RESPONSE = "ovos.transformer.dialog.list.response"
    #: §6/§3.6 — list loaded TTS transformers; any → broadcast.
    TRANSFORMER_TTS_LIST = "ovos.transformer.tts.list"
    #: §6/§3.6 — scatter ``.response`` of loaded TTS transformers.
    TRANSFORMER_TTS_LIST_RESPONSE = "ovos.transformer.tts.list.response"

    # --- OVOS-OCP-1 §4 Virtual Media Player bus surface ---
    # The ``ovos.common_play.*`` prefix is reserved by OCP-1 §4.1. The §4.3.1
    # ``ovos.common_play.{skill_id}.{verb}`` delegation is runtime-templated
    # and so is NOT a static enum member. §4.4.2 names no answer topic for
    # ``…disambiguation`` and ``…likes``.
    #: §4.2 — begin playback of a resolved result / queue.
    COMMON_PLAY_PLAY = "ovos.common_play.play"
    #: §4.2 — acquire candidate media for a phrase (pipeline discovery step).
    COMMON_PLAY_SEARCH = "ovos.common_play.search"
    #: §4.2 — emitted before the search queries the providers.
    COMMON_PLAY_SEARCH_START = "ovos.common_play.search.start"
    #: §4.2 — emitted after the search results are aggregated.
    COMMON_PLAY_SEARCH_END = "ovos.common_play.search.end"
    #: §4.3 — now-playing → PAUSED.
    COMMON_PLAY_PAUSE = "ovos.common_play.pause"
    #: §4.3 — now-playing → PLAYING.
    COMMON_PLAY_RESUME = "ovos.common_play.resume"
    #: §4.3 — now-playing → STOPPED (an OVOS-STOP-1 subscriber, §7).
    COMMON_PLAY_STOP = "ovos.common_play.stop"
    #: §4.3 — advance the queue.
    COMMON_PLAY_NEXT = "ovos.common_play.next"
    #: §4.3 — retreat the queue.
    COMMON_PLAY_PREVIOUS = "ovos.common_play.previous"
    #: §4.3 — move the position within now-playing.
    COMMON_PLAY_SEEK = "ovos.common_play.seek"
    #: §4.3 — set, clear or flip the shuffle mode.
    COMMON_PLAY_SHUFFLE_SET = "ovos.common_play.shuffle.set"
    COMMON_PLAY_SHUFFLE_UNSET = "ovos.common_play.shuffle.unset"
    COMMON_PLAY_SHUFFLE_TOGGLE = "ovos.common_play.shuffle.toggle"
    #: §4.3 — set, clear or flip the loop mode; ``.set`` can carry ``mode``.
    COMMON_PLAY_REPEAT_SET = "ovos.common_play.repeat.set"
    COMMON_PLAY_REPEAT_UNSET = "ovos.common_play.repeat.unset"
    COMMON_PLAY_REPEAT_TOGGLE = "ovos.common_play.repeat.toggle"
    #: §4.3 — lower the output volume and stay in PLAYING.
    COMMON_PLAY_DUCK = "ovos.common_play.duck"
    #: §4.3 — restore the volume from before the duck.
    COMMON_PLAY_UNDUCK = "ovos.common_play.unduck"
    #: §4.3 — now-playing → PAUSED, remembered as a cork.
    COMMON_PLAY_CORK = "ovos.common_play.cork"
    #: §4.3 — resume only when a cork made the pause.
    COMMON_PLAY_UNCORK = "ovos.common_play.uncork"
    #: §4.3.1 — a skill that renders its own media joins the roster; skill → player.
    COMMON_PLAY_ANNOUNCE = "ovos.common_play.announce"
    #: §4.4 — announce the §3.1 player-state value; player → broadcast.
    COMMON_PLAY_PLAYER_STATE = "ovos.common_play.player.state"
    #: §4.4 — announce the §3.2 media-state value; player → broadcast.
    COMMON_PLAY_MEDIA_STATE = "ovos.common_play.media.state"
    #: §4.4 — announce now-playing track transitions; player → broadcast.
    COMMON_PLAY_TRACK_STATE = "ovos.common_play.track.state"
    #: §4.4.1 — query the player snapshot; any → player.
    COMMON_PLAY_STATUS = "ovos.common_play.status"
    #: §4.4.1 — the player snapshot; player → requester.
    COMMON_PLAY_STATUS_RESPONSE = "ovos.common_play.status.response"
    #: §4.4.2 — query the candidates that the queue was chosen from.
    COMMON_PLAY_DISAMBIGUATION = "ovos.common_play.disambiguation"
    #: §4.4.2 — add an entry to the "liked songs" collection.
    COMMON_PLAY_LIKE = "ovos.common_play.like"
    #: §4.4.2 — remove an entry from the "liked songs" collection.
    COMMON_PLAY_UNLIKE = "ovos.common_play.unlike"
    #: §4.4.2 — query the "liked songs" collection.
    COMMON_PLAY_LIKES = "ovos.common_play.likes"
    #: §4.4.3 — query a stored collection by name.
    COMMON_PLAY_COLLECTION = "ovos.common_play.collection"
    #: §4.4.3 — the entries of the named collection; player → requester.
    COMMON_PLAY_COLLECTION_RESPONSE = "ovos.common_play.collection.response"

    # --- SCHEDULER-1 §4 event-scheduling bus surface ---
    #: §4.1 — schedule a future/recurring event; client → scheduler.
    SCHEDULER_SCHEDULE = "ovos.scheduler.schedule"
    #: §4.1 — acknowledge/report a scheduled event; scheduler → client.
    SCHEDULER_SCHEDULE_RESPONSE = "ovos.scheduler.schedule.response"
    #: §4.1 — cancel a previously scheduled event; client → scheduler.
    SCHEDULER_CANCEL = "ovos.scheduler.cancel"
    #: §4.1 — acknowledge event cancellation; scheduler → client.
    SCHEDULER_CANCEL_RESPONSE = "ovos.scheduler.cancel.response"
    #: §4.1 — query a single scheduled event; client → scheduler.
    SCHEDULER_GET = "ovos.scheduler.get"
    #: §4.1 — return the queried scheduled event; scheduler → client.
    SCHEDULER_GET_RESPONSE = "ovos.scheduler.get.response"
    #: §4.1 — list all scheduled events; client → scheduler.
    SCHEDULER_LIST = "ovos.scheduler.list"
    #: §4.1 — return the scheduled-event list; scheduler → client.
    SCHEDULER_LIST_RESPONSE = "ovos.scheduler.list.response"
    #: §5.4 — signal the scheduler is initialized and ready; scheduler →
    #: broadcast.
    SCHEDULER_READY = "ovos.scheduler.ready"
    #: §4.3 — report a scheduled event that fired late/was missed; scheduler
    #: → broadcast.
    SCHEDULER_MISSED = "ovos.scheduler.missed"

    # --- OVOS-TOOLS-1 agent tools bus surface ---
    # §2: every answer is the ``response`` derivation of its request.
    #: §4.1 — ask each toolbox host for its tools; any → broadcast.
    PERSONA_TOOLS_DISCOVER = "ovos.persona.tools.discover"
    #: §4.1 — the tools of one toolbox, one answer per toolbox.
    PERSONA_TOOLS_DISCOVER_RESPONSE = "ovos.persona.tools.discover.response"
    #: §4.2 — call one tool of the toolbox in ``data.toolbox_id``.
    PERSONA_TOOLS_CALL = "ovos.persona.tools.call"
    #: §4.2 — ``result`` or ``error`` of the call.
    PERSONA_TOOLS_CALL_RESPONSE = "ovos.persona.tools.call.response"
    #: §5 — list the tools of every toolbox; any → tool service.
    TOOLS_LIST = "ovos.tools.list"
    TOOLS_LIST_RESPONSE = "ovos.tools.list.response"
    #: §5 — get one tool definition by name; any → tool service.
    TOOLS_GET = "ovos.tools.get"
    TOOLS_GET_RESPONSE = "ovos.tools.get.response"
    #: §5 — run one tool by name; any → tool service.
    TOOLS_INVOKE = "ovos.tools.invoke"
    TOOLS_INVOKE_RESPONSE = "ovos.tools.invoke.response"
    #: §5 — refresh every toolbox; any → tool service.
    TOOLS_RELOAD = "ovos.tools.reload"
    TOOLS_RELOAD_RESPONSE = "ovos.tools.reload.response"

    # --- OVOS-INSTALL-1 plugin installation bus surface ---
    #: §2.1 — install the named packages; client → installer.
    PIP_INSTALL = "ovos.pip.install"
    #: §4.1 — the installation succeeded, ``reply``-derived (MSG-1 §5.2).
    PIP_INSTALL_COMPLETE = "ovos.pip.install.complete"
    #: §4.1 — the installation failed; carries ``error`` (§4.2).
    PIP_INSTALL_FAILED = "ovos.pip.install.failed"
    #: §2.1 — uninstall the named packages; client → installer.
    PIP_UNINSTALL = "ovos.pip.uninstall"
    #: §4.1 — the removal succeeded, ``reply``-derived (MSG-1 §5.2).
    PIP_UNINSTALL_COMPLETE = "ovos.pip.uninstall.complete"
    #: §4.1 — the removal failed; carries ``error`` (§4.2).
    PIP_UNINSTALL_FAILED = "ovos.pip.uninstall.failed"


#: Legacy topic -> the :class:`SpecMessage` that replaces it. Most pairs carry
#: the same ``data``. The pairs in :data:`MIGRATION_PAYLOAD_TRANSFORMS` do not.
MIGRATION_MAP: Dict[str, SpecMessage] = {
    # --- PIPELINE-1 §9 utterance layer (payload-compatible 1:1 renames) ---
    "recognizer_loop:utterance": SpecMessage.UTTERANCE,        # PIPELINE-1 §9.1
    "speak": SpecMessage.SPEAK,                                # PIPELINE-1 §9.6
    # --- AUDIO-1 §5.1/§5.2/§4.4 audio-output signals (payload-compatible
    #     1:1 renames) ---
    "recognizer_loop:audio_output_start": SpecMessage.AUDIO_OUTPUT_STARTED,  # AUDIO-1 §5.1
    "recognizer_loop:audio_output_end": SpecMessage.AUDIO_OUTPUT_ENDED,      # AUDIO-1 §5.2
    "mycroft.mic.listen": SpecMessage.MIC_LISTEN,             # AUDIO-1 §4.4
    # --- AUDIO-1 §3.4/§4.1/§4.2/§5.3/§6 audio-output bus surface
    #     (payload-compatible 1:1 renames; legacy handler names verified against
    #     ovos-audio register_handlers) ---
    "speak:b64_audio": SpecMessage.SPEAK_B64,                 # AUDIO-1 §3.4 {utterance, listen}
    "speak:b64_audio.response": SpecMessage.AUDIO_SPEECH,     # AUDIO-1 §4.3 {audio, listen, ...}
    "mycroft.audio.queue": SpecMessage.AUDIO_QUEUE,           # AUDIO-1 §4.1 {uri}
    "mycroft.audio.play_sound": SpecMessage.AUDIO_PLAY_SOUND,  # AUDIO-1 §4.2 {uri}
    "mycroft.audio.speak.status": SpecMessage.AUDIO_IS_SPEAKING,  # AUDIO-1 §5.3 (query, empty)
    "mycroft.audio.speech.stop": SpecMessage.AUDIO_STOP,     # AUDIO-1 §6 (empty)
    # --- AUDIO-IN-1 §6 listener lifecycle (payload-compatible renames) ---
    "recognizer_loop:record_begin": SpecMessage.LISTENER_RECORD_STARTED,  # AUDIO-IN-1 §6.1
    "recognizer_loop:record_end": SpecMessage.LISTENER_RECORD_ENDED,      # AUDIO-IN-1 §6.2
    "recognizer_loop:sleep": SpecMessage.LISTENER_SLEEP,     # AUDIO-IN-1 §6.3
    "mycroft.awoken": SpecMessage.LISTENER_AWOKEN,           # AUDIO-IN-1 §6.4
    # The PIPELINE-1 §8 handler trio is not here. The orchestrator emits the
    # spec topics, and the skill framework keeps the legacy topics as a private
    # done signal (PIPELINE-1 §8 / §11).
    # --- STOP-1 (1:1 renames) ---
    "skill.stop.pong": SpecMessage.STOP_PONG,   # STOP-1 §4.2 stoppability reply
    "mycroft.stop": SpecMessage.STOP,           # STOP-1 §5.3 universal stop broadcast
    # --- FALLBACK-1 §3.1/§3.2/§6.1 (payload-compatible 1:1 renames) ---
    # Deployed FallbackSkills subscribe to the legacy ping only, so the poll
    # pair needs the mirror. The pong has the PIPELINE-1 §4.5 shape on both names.
    "ovos.skills.fallback.register": SpecMessage.FALLBACK_REGISTER,      # §3.1
    "ovos.skills.fallback.deregister": SpecMessage.FALLBACK_DEREGISTER,  # §3.2
    "ovos.skills.fallback.ping": SpecMessage.FALLBACK_PING,              # §6.1
    "ovos.skills.fallback.pong": SpecMessage.FALLBACK_PONG,              # §6.1
    # --- PIPELINE-1 §9.3 intent outcome (1:1 rename) ---
    "complete_intent_failure": SpecMessage.INTENT_UNMATCHED,
    # --- INTENT-4 §8 intent management ---
    # detach_intent / enable_intent / disable_intent change the payload shape:
    # see MIGRATION_PAYLOAD_TRANSFORMS.
    "detach_intent": SpecMessage.INTENT_DEREGISTER,            # §8.2 (shape-changing)
    "detach_skill": SpecMessage.SKILL_DEREGISTER,              # §8.4 (payload-compatible: {skill_id})
    "mycroft.skill.enable_intent": SpecMessage.INTENT_ENABLE,  # §8.5 (shape-changing)
    "mycroft.skill.disable_intent": SpecMessage.INTENT_DISABLE,  # §8.5 (shape-changing)
    # Not mappable:
    # - INTENT-4 §5–§7 registration. N legacy ``register_vocab`` messages and
    #   one ``register_intent`` become one ``register.keyword`` Message (§5.2).
    # - The STOP-1 per-skill ``{skill_id}.stop.ping`` / ``{skill_id}.stop``
    #   topics, which are assembled at runtime (OVOS-MSG-1 §2.1.1).
}

#: Spec topic (plain ``str``) -> the legacy topic it replaces.
SPEC_TO_LEGACY: Dict[str, str] = {v.value: k for k, v in MIGRATION_MAP.items()}


#: A payload transform returns a NEW dict in the other shape and never mutates
#: its input.
PayloadTransform = Callable[[Dict[str, Any]], Dict[str, Any]]

# detach_intent ↔ ovos.intent.deregister (INTENT-4 §8.2)
# Legacy: {"intent_name": "<skill_id>:<name>"}. Spec: {"skill_id", "intent_name", "lang"?}.
# The legacy payload has no ``lang``. The split is on the first ":" (MSG-1 §2.1.1).

def _detach_legacy_to_spec(data: Dict[str, Any]) -> Dict[str, Any]:
    munged = data.get("intent_name", "")
    if ":" in munged:
        skill_id, intent_name = munged.split(":", 1)
        return {"skill_id": skill_id, "intent_name": intent_name}
    return {"intent_name": munged} if munged else {}


def _detach_spec_to_legacy(data: Dict[str, Any]) -> Dict[str, Any]:
    skill_id = data.get("skill_id", "")
    intent_name = data.get("intent_name", "")
    if skill_id:
        return {"intent_name": f"{skill_id}:{intent_name}"}
    return {"intent_name": intent_name}


# mycroft.skill.{enable,disable}_intent ↔ ovos.intent.{enable,disable} (INTENT-4 §8.5)
# Legacy: {"intent_name": "<name>"}. Spec: {"skill_id", "intent_name", "lang"?}.
# The legacy payload has no ``skill_id`` and no ``lang``, so legacy->spec omits both.

def _toggle_legacy_to_spec(data: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if "intent_name" in data:
        out["intent_name"] = data["intent_name"]
    return out


def _toggle_spec_to_legacy(data: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if "intent_name" in data:
        out["intent_name"] = data["intent_name"]
    return out


#: Legacy topic -> ``(legacy_to_spec, spec_to_legacy)``, for the renames that
#: change the payload shape. Every other rename copies the payload.
MIGRATION_PAYLOAD_TRANSFORMS: Dict[str, Tuple[PayloadTransform, PayloadTransform]] = {
    "detach_intent": (_detach_legacy_to_spec, _detach_spec_to_legacy),
    "mycroft.skill.enable_intent": (_toggle_legacy_to_spec, _toggle_spec_to_legacy),
    "mycroft.skill.disable_intent": (_toggle_legacy_to_spec, _toggle_spec_to_legacy),
}


#: OVOS-STOP-1 §2: a targeted stop is the dispatch ``<skill_id>:stop``, and
#: ``stop`` is a reserved intent name (OVOS-INTENT-4 §5.3). It maps to the
#: legacy ``<skill_id>.stop``. The reverse form is ambiguous and is not mapped.
_STOP_DISPATCH_RE = _re.compile(r"(?P<skill_id>[^:]+):stop")


def _stop_dispatch_legacy(topic: str) -> Optional[str]:
    """Legacy ``<skill_id>.stop`` counterpart of a spec ``<skill_id>:stop``, else None."""
    m = _STOP_DISPATCH_RE.fullmatch(topic)
    return f"{m.group('skill_id')}.stop" if m else None


def migration_counterpart(topic: str) -> Optional[str]:
    """The topic of ``topic`` in the other namespace (a plain ``str``), or ``None``."""
    if topic in MIGRATION_MAP:
        return MIGRATION_MAP[topic].value
    legacy = SPEC_TO_LEGACY.get(topic)
    if legacy is not None:
        return legacy
    return _stop_dispatch_legacy(topic)


def mirror_counterpart(topic: str) -> Optional[str]:
    """The topic that a dual emit pairs with ``topic``, or ``None``.

    It is :func:`migration_counterpart`, else
    :func:`~ovos_spec_tools.intent_topics.intent_topic_counterpart`.
    """
    counterpart = migration_counterpart(topic)
    if counterpart is not None:
        return counterpart
    return intent_topic_counterpart(topic)


class NamespaceTranslator:
    """The legacy↔``ovos.*`` bridge that ``ovos-bus-client`` and ``ovos_utils.fakebus.FakeBus`` share.

    It does no I/O and reads no config. No specification requires the dual emit
    or the mirror window: OVOS-MSG-1 §5.4 keeps correlation out of the host.

    Args:
        modernize: a legacy topic is also emitted on its ``ovos.*`` topic.
        emit_legacy: an ``ovos.*`` topic is also emitted on its legacy topic.
        window: seconds in which the same payload and context on the
            counterpart topic is the mirror of a Message already seen.
    """

    def __init__(self, modernize: bool = True, emit_legacy: bool = True,
                 window: float = 1.0) -> None:
        self.modernize: bool = modernize
        self.emit_legacy: bool = emit_legacy
        self.window: float = window

    def counterpart_topics(self, msg_type: str) -> List[str]:
        """The counterpart topic to also emit ``msg_type`` on: a list of 0 or 1 topics."""
        if self.modernize and msg_type in MIGRATION_MAP:
            return [MIGRATION_MAP[msg_type].value]
        if self.emit_legacy and msg_type in SPEC_TO_LEGACY:
            return [SPEC_TO_LEGACY[msg_type]]
        if self.emit_legacy:
            legacy = _stop_dispatch_legacy(msg_type)
            if legacy is not None:
                return [legacy]
        return []

    def translate_payload(self, from_topic: str, to_topic: str,
                          data: Dict[str, Any]) -> Dict[str, Any]:
        """A new dict with ``data`` in the shape of ``to_topic``.

        ``from_topic`` gives the direction. A pair with no entry in
        :data:`MIGRATION_PAYLOAD_TRANSFORMS`, and a topic that does not
        migrate, give a shallow copy.
        """
        data = data or {}
        if from_topic in MIGRATION_MAP:
            legacy_topic, direction = from_topic, 0  # legacy -> spec
        elif from_topic in SPEC_TO_LEGACY:
            legacy_topic, direction = SPEC_TO_LEGACY[from_topic], 1  # spec -> legacy
        else:
            return dict(data)
        transform = MIGRATION_PAYLOAD_TRANSFORMS.get(legacy_topic)
        if transform is None:
            return dict(data)
        return transform[direction](data)

    def is_migrated(self, topic: str) -> bool:
        """True for a topic in the namespace bridge.

        That is either side of :data:`MIGRATION_MAP` or a ``<skill_id>:stop``
        dispatch. Intent-topic pairs are not included: see :meth:`has_mirror`.
        """
        return (topic in MIGRATION_MAP or topic in SPEC_TO_LEGACY
                or _stop_dispatch_legacy(topic) is not None)

    def has_mirror(self, topic: str) -> bool:
        """True when :func:`mirror_counterpart` finds a counterpart in either bridge."""
        return mirror_counterpart(topic) is not None

    def new_mirror_guard(self,
                         clock: Optional[Callable[[], float]] = None
                         ) -> Callable[[object], bool]:
        """A new ``is_mirror(message) -> bool`` with its own state, one per handler.

        A Message is a mirror when the guard saw the same ``data`` and
        ``context`` on the counterpart topic less than ``window`` seconds
        before. The same topic twice is never a mirror. A message that the
        guard cannot fingerprint is not a mirror.

        ``clock`` defaults to ``time.monotonic``, read on each call.
        """
        seen: Dict[str, Tuple[str, float]] = {}
        window = self.window
        lock = threading.Lock()

        def is_mirror(message: object) -> bool:
            try:
                mtype = message.msg_type  # type: ignore[attr-defined]
                # MSG-1 §6: key order is not significant. ``default=str``
                # accepts a carrier object such as a Session.
                fingerprint = _json.dumps([message.data, message.context],  # type: ignore[attr-defined]
                                          sort_keys=True, default=str)
            except Exception:
                return False
            now = (clock or time.monotonic)()
            with lock:
                for key in [k for k, (_, ts) in seen.items() if now - ts >= window]:
                    del seen[key]
                prev = seen.get(fingerprint)
                if prev is not None and prev[0] != mtype \
                        and mirror_counterpart(prev[0]) == mtype:
                    return True
                seen[fingerprint] = (mtype, now)
                return False

        return is_mirror
