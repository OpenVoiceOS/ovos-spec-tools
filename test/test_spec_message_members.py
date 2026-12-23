"""Each static topic of a specification has a ``SpecMessage`` member with a fixed name."""
import pytest

from ovos_spec_tools import SpecMessage

#: Member name -> topic. The member name is public API.
MEMBERS = {
    # OVOS-INTENT-4
    "SKILL_LOADED": "ovos.skill.loaded",  # §8.6
    "SKILLS_LIST": "ovos.skills.list",  # §10.3
    "SKILLS_LIST_RESPONSE": "ovos.skills.list.response",  # §10.3
    # OVOS-PIPELINE-1
    "POLICY_DENIED": "ovos.policy.denied",  # §9.7
    # OVOS-AUDIO-1
    "AUDIO_IS_SPEAKING_RESPONSE": "ovos.audio.is_speaking.response",  # §5.3
    "AUDIO_OUTPUT_VISEMES": "ovos.audio.output.visemes",  # §5.4
    # OVOS-AUDIO-IN-1
    "LISTENER_WAKE": "ovos.listener.wake",  # §6.4
    "LISTENER_WAKEWORD": "ovos.listener.wakeword",  # §6.5
    "STT_FAILED": "ovos.stt.failed",  # §5
    # OVOS-COMMON-QUERY-1
    "COMMON_QUERY_REQUEST": "ovos.common_query.request",  # §7.1
    "COMMON_QUERY_RESPONSE": "ovos.common_query.response",  # §7.1
    # OVOS-OCP-1
    "COMMON_PLAY_SEARCH_START": "ovos.common_play.search.start",  # §4.2
    "COMMON_PLAY_SEARCH_END": "ovos.common_play.search.end",  # §4.2
    "COMMON_PLAY_SHUFFLE_SET": "ovos.common_play.shuffle.set",  # §4.3
    "COMMON_PLAY_SHUFFLE_UNSET": "ovos.common_play.shuffle.unset",  # §4.3
    "COMMON_PLAY_SHUFFLE_TOGGLE": "ovos.common_play.shuffle.toggle",  # §4.3
    "COMMON_PLAY_REPEAT_SET": "ovos.common_play.repeat.set",  # §4.3
    "COMMON_PLAY_REPEAT_UNSET": "ovos.common_play.repeat.unset",  # §4.3
    "COMMON_PLAY_REPEAT_TOGGLE": "ovos.common_play.repeat.toggle",  # §4.3
    "COMMON_PLAY_DUCK": "ovos.common_play.duck",  # §4.3
    "COMMON_PLAY_UNDUCK": "ovos.common_play.unduck",  # §4.3
    "COMMON_PLAY_CORK": "ovos.common_play.cork",  # §4.3
    "COMMON_PLAY_UNCORK": "ovos.common_play.uncork",  # §4.3
    "COMMON_PLAY_ANNOUNCE": "ovos.common_play.announce",  # §4.3.1
    "COMMON_PLAY_STATUS": "ovos.common_play.status",  # §4.4.1
    "COMMON_PLAY_STATUS_RESPONSE": "ovos.common_play.status.response",  # §4.4.1
    "COMMON_PLAY_DISAMBIGUATION": "ovos.common_play.disambiguation",  # §4.4.2
    "COMMON_PLAY_LIKE": "ovos.common_play.like",  # §4.4.2
    "COMMON_PLAY_UNLIKE": "ovos.common_play.unlike",  # §4.4.2
    "COMMON_PLAY_LIKES": "ovos.common_play.likes",  # §4.4.2
    "COMMON_PLAY_COLLECTION": "ovos.common_play.collection",  # §4.4.3
    "COMMON_PLAY_COLLECTION_RESPONSE": "ovos.common_play.collection.response",  # §4.4.3
    # OVOS-TOOLS-1
    "PERSONA_TOOLS_DISCOVER": "ovos.persona.tools.discover",  # §4.1
    "PERSONA_TOOLS_DISCOVER_RESPONSE": "ovos.persona.tools.discover.response",  # §4.1
    "PERSONA_TOOLS_CALL": "ovos.persona.tools.call",  # §4.2
    "PERSONA_TOOLS_CALL_RESPONSE": "ovos.persona.tools.call.response",  # §4.2
    "TOOLS_LIST": "ovos.tools.list",  # §5
    "TOOLS_LIST_RESPONSE": "ovos.tools.list.response",  # §5
    "TOOLS_GET": "ovos.tools.get",  # §5
    "TOOLS_GET_RESPONSE": "ovos.tools.get.response",  # §5
    "TOOLS_INVOKE": "ovos.tools.invoke",  # §5
    "TOOLS_INVOKE_RESPONSE": "ovos.tools.invoke.response",  # §5
    "TOOLS_RELOAD": "ovos.tools.reload",  # §5
    "TOOLS_RELOAD_RESPONSE": "ovos.tools.reload.response",  # §5
    # OVOS-INSTALL-1
    "PIP_INSTALL": "ovos.pip.install",  # §2.1
    "PIP_INSTALL_COMPLETE": "ovos.pip.install.complete",  # §4.1
    "PIP_INSTALL_FAILED": "ovos.pip.install.failed",  # §4.1
    "PIP_UNINSTALL": "ovos.pip.uninstall",  # §2.1
    "PIP_UNINSTALL_COMPLETE": "ovos.pip.uninstall.complete",  # §4.1
    "PIP_UNINSTALL_FAILED": "ovos.pip.uninstall.failed",  # §4.1
}


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="ovos-spec-tools#249")
@pytest.mark.parametrize("name, topic", MEMBERS.items())
def test_static_spec_topic_has_a_member(name, topic):
    assert {m.name: m.value for m in SpecMessage}.get(name) == topic
