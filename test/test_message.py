"""Conformance tests for the OVOS-MSG-1 :class:`Message` envelope.

Each test class targets one numbered section of the spec
(``architecture/message-object.md``). Test names are the ``MUST`` /
``SHOULD`` rule they pin so failures point at the spec sentence.
"""
import json
import logging

import pytest

from ovos_spec_tools import (
    DEFAULT_SESSION_ID,
    MIGRATION_MAP,
    MalformedMessage,
    Message,
    SpecMessage,
)
import ovos_spec_tools.message as message_module
from ovos_spec_tools import is_valid_type
from ovos_spec_tools.message import _TYPE_SYNTAX_RE
from ovos_spec_tools.session import MalformedSession, parse_session_payload


# --- §2 envelope ------------------------------------------------------------

class TestEnvelope:
    def test_constructs_with_only_msg_type(self):
        """§2: ``data`` and ``context`` MAY be empty."""
        m = Message("ovos.test")
        assert m.msg_type == "ovos.test"
        assert m.data == {}
        assert m.context == {}

    def test_constructs_with_data_and_context(self):
        m = Message("ovos.test", {"a": 1}, {"source": "x"})
        assert m.data == {"a": 1}
        assert m.context == {"source": "x"}

    def test_accepts_empty_msg_type_at_construction(self):
        """§2.1 (non-empty ``type``) gates the **wire** form, not
        intermediate objects. The ``Message("").forward(real_type)``
        pattern is widely used to build a routing scaffold before the
        real topic is known."""
        m = Message("")
        assert m.msg_type == ""

    def test_rejects_non_string_msg_type(self):
        with pytest.raises(MalformedMessage):
            Message(123)  # type: ignore[arg-type]

    def test_rejects_non_dict_data(self):
        """§2.2: ``data`` is a JSON object."""
        with pytest.raises(MalformedMessage):
            Message("ovos.test", "not a dict")  # type: ignore[arg-type]

    def test_rejects_non_dict_context(self):
        """§2.3: ``context`` is a JSON object."""
        with pytest.raises(MalformedMessage):
            Message("ovos.test", {}, "not a dict")  # type: ignore[arg-type]


# --- §6 serialization + deserialization round-trip --------------------------

class TestSerialization:
    def test_round_trip_preserves_envelope(self):
        original = Message(
            "ovos.test", {"x": 1, "y": ["a", "b"]},
            {"source": "skill", "session": {"session_id": "s1"}})
        round_tripped = Message.deserialize(original.serialize())
        assert round_tripped == original

    def test_serialize_emits_a_single_json_object(self):
        m = Message("ovos.test")
        parsed = json.loads(m.serialize())
        assert isinstance(parsed, dict)
        assert set(parsed.keys()) == {"type", "data", "context"}

    def test_deserialize_ignores_unknown_top_level_keys(self):
        """§2: a consumer that receives a Message carrying top-level keys
        it does not know 'MUST NOT reject the Message on that ground
        alone, and MUST ignore those keys.'"""
        payload = json.dumps({
            "type": "ovos.test", "data": {}, "context": {},
            "extra": "field"})
        m = Message.deserialize(payload)
        assert m.msg_type == "ovos.test"
        assert not hasattr(m, "extra")

    def test_deserialize_rejects_missing_type(self):
        with pytest.raises(MalformedMessage):
            Message.deserialize(json.dumps({"data": {}, "context": {}}))

    def test_deserialize_rejects_unparsable_payload(self):
        with pytest.raises(MalformedMessage):
            Message.deserialize("not json {")

    def test_deserialize_rejects_non_object_root(self):
        """§2: 'A Message is a JSON object'."""
        with pytest.raises(MalformedMessage):
            Message.deserialize(json.dumps(["not", "an", "object"]))

    def test_deserialize_accepts_already_parsed_dict(self):
        m = Message.deserialize({"type": "ovos.test", "data": {}, "context": {}})
        assert m == Message("ovos.test")

    def test_deserialize_accepts_bytes(self):
        m = Message.deserialize(b'{"type": "ovos.test", "data": {}, "context": {}}')
        assert m.msg_type == "ovos.test"

    def test_serialize_forbids_nan_and_infinity(self):
        """§6: 'Numbers MUST be finite. NaN, +Infinity, -Infinity are
        forbidden.'"""
        m = Message("ovos.test", {"x": float("nan")})
        with pytest.raises(ValueError):
            m.serialize()

    def test_serialize_calls_dot_serialize_on_nested_objects(self):
        """Carrier objects (Session, nested Messages, …) exposing a
        ``.serialize()`` method are converted before JSON encoding so
        callers don't have to pre-dictify their context."""

        class _Carrier:
            def __init__(self, sid):
                self.sid = sid

            def serialize(self):
                return {"session_id": self.sid, "lang": "en-US"}

        m = Message("ovos.test", {}, {"session": _Carrier("s-42")})
        parsed = json.loads(m.serialize())
        assert parsed["context"]["session"] == {
            "session_id": "s-42", "lang": "en-US"}

    def test_serialize_walks_nested_lists_and_dicts(self):
        class _C:
            def serialize(self):
                return "C-payload"
        m = Message("ovos.test", {"items": [_C(), {"k": _C()}]})
        parsed = json.loads(m.serialize())
        assert parsed["data"]["items"] == ["C-payload", {"k": "C-payload"}]

    def test_serialize_data_can_be_empty(self):
        """§2.2: ``data`` MAY be empty (`{}`)."""
        parsed = json.loads(Message("ovos.test").serialize())
        assert parsed["data"] == {}
        assert parsed["context"] == {}

    def test_serialize_rejects_empty_type(self):
        """§2.1/§7 producer MUST: ``serialize`` is the conformance gate and
        MUST refuse to emit an empty ``type``."""
        with pytest.raises(MalformedMessage):
            Message("").serialize()

    def test_serialize_after_forward_from_empty_scaffold_ok(self):
        """The construct-then-forward scaffold becomes serializable once it
        has a real topic."""
        m = Message("").forward("ovos.real", {"k": "v"})
        parsed = json.loads(m.serialize())
        assert parsed["type"] == "ovos.real"

    def test_serialize_accepts_valid_type_syntax(self):
        """§2.1: ASCII letters, digits, ``.`` ``:`` ``_`` ``-`` are all valid
        topic characters; a dot/colon-segmented topic serializes unchanged."""
        m = Message("assistant.intent.register.keyword")
        assert json.loads(m.serialize())["type"] == \
            "assistant.intent.register.keyword"
        # the full permitted charset, including the colon separator and a digit
        assert json.loads(Message("Foo_bar-1:Baz").serialize())["type"] == \
            "Foo_bar-1:Baz"

    def test_serialize_rejects_type_with_whitespace(self):
        """§2.1 producer MUST: a topic carries no whitespace, so an embedded
        space MUST be rejected at the wire gate rather than emitted."""
        with pytest.raises(MalformedMessage):
            Message("a b").serialize()

    def test_serialize_rejects_type_with_illegal_char(self):
        """§2.1: characters outside [A-Za-z0-9.:_-] (here a slash) are not
        permitted in a topic."""
        with pytest.raises(MalformedMessage):
            Message("ovos/test").serialize()

    def test_deserialize_rejects_wrong_type_data(self):
        """§2.2/§6: a present-but-non-object ``data`` MUST be rejected, not
        silently coerced to ``{}``."""
        for bad in ([], 0, False, "x"):
            with pytest.raises(MalformedMessage):
                Message.deserialize({"type": "ovos.test", "data": bad})

    def test_deserialize_rejects_wrong_type_context(self):
        """§2.3/§6: a present-but-non-object ``context`` MUST be rejected."""
        for bad in ([], 0, False, "x"):
            with pytest.raises(MalformedMessage):
                Message.deserialize({"type": "ovos.test", "context": bad})

    def test_deserialize_absent_or_null_data_defaults_to_empty(self):
        """§2.2/§2.3: an absent (or explicit null) ``data``/``context`` is
        equivalent to ``{}`` — that is still allowed."""
        m = Message.deserialize({"type": "ovos.test"})
        assert m.data == {} and m.context == {}
        m2 = Message.deserialize({"type": "ovos.test", "data": None,
                                  "context": None})
        assert m2.data == {} and m2.context == {}

    def test_deserialize_preserves_empty_dict_data(self):
        m = Message.deserialize({"type": "ovos.test", "data": {}})
        assert m.data == {}


# --- §5.1 forward -----------------------------------------------------------

class TestForward:
    def test_preserves_context_unchanged(self):
        """§5.1: ``context = C`` (preserved unchanged, including
        ``source``, ``destination``, and ``session``)."""
        m = Message("ovos.a", {}, {"source": "x", "destination": "y",
                                    "session": {"session_id": "s1"}})
        f = m.forward("ovos.b", {"k": "v"})
        assert f.msg_type == "ovos.b"
        assert f.data == {"k": "v"}
        assert f.context == {"source": "x", "destination": "y",
                             "session": {"session_id": "s1"}}

    def test_forwarder_does_not_become_new_source(self):
        """§5.1: 'The forwarder does not become the new source — the
        original producer remains named.'"""
        m = Message("ovos.a", {}, {"source": "original-producer"})
        assert m.forward("ovos.b").context["source"] == "original-producer"

    def test_forward_context_is_deep_copied(self):
        """Mutating the source context after forward MUST NOT affect
        the forwarded Message. Uses a named id the registry never folded, so
        the session is carried verbatim (a session without a session_id would
        normalize to the default per §4.3)."""
        m = Message("ovos.a", {}, {"source": "x",
                                   "session": {"session_id": "relay-deepcopy",
                                               "lang": "en-US"}})
        f = m.forward("ovos.b")
        m.context["session"]["lang"] = "MUTATED"
        assert f.context["session"]["lang"] == "en-US"

    def test_forward_omits_data_defaults_to_empty(self):
        m = Message("ovos.a", {"k": "v"})
        assert m.forward("ovos.b").data == {}


# --- §5.2 reply -------------------------------------------------------------

class TestReply:
    def test_swaps_source_and_destination(self):
        """§5.2: routing keys reversed."""
        m = Message("ovos.req", {}, {"source": "A", "destination": "B"})
        r = m.reply("ovos.ack")
        assert r.context["source"] == "B"
        assert r.context["destination"] == "A"

    def test_preserves_session_unchanged(self):
        """§5.2 (3): 'All other ``context`` keys, including ``session``,
        are preserved unchanged.'"""
        sess = {"session_id": "s1", "lang": "en-US"}
        m = Message("ovos.req", {}, {"source": "A", "destination": "B",
                                      "session": sess})
        r = m.reply("ovos.ack")
        assert r.context["session"] == sess

    def test_destination_array_picks_one_for_source(self):
        """§5.2 (2): array form — implementation chooses; consumers
        MUST NOT rely on a particular member being chosen."""
        m = Message("ovos.req", {}, {"source": "A",
                                     "destination": ["B", "C"]})
        r = m.reply("ovos.ack")
        # the exact choice is implementation-defined; ours is index 0
        assert r.context["source"] in ("B", "C")
        assert r.context["destination"] == "A"

    def test_provided_context_keys_are_swapped_too(self):
        """``context`` overlays land before the §5.2 swap (matches the
        historical ``ovos_bus_client.Message.reply`` behaviour); routing
        keys passed in get swapped along with everything else."""
        m = Message("ovos.req", {}, {"source": "A", "destination": "B"})
        r = m.reply("ovos.ack",
                    context={"source": "C", "destination": "D"})
        # overlay sets src=C, dst=D — then the swap flips them
        assert r.context["source"] == "D"
        assert r.context["destination"] == "C"

    def test_reply_does_not_mint_empty_string_destination(self):
        """§3.3: 'A producer MUST NOT emit an empty string as
        destination; no identifier is ever the empty string ... The
        same holds for source.' A ``reply`` MUST NOT mint an
        empty-string ``source`` as the new ``destination``."""
        m = Message("ovos.req", {}, {"source": "", "destination": None})
        r = m.reply("ovos.ack")
        assert r.context.get("destination") != ""
        assert "destination" not in r.context

    def test_reply_does_not_mint_empty_string_source(self):
        m = Message("ovos.req", {}, {"destination": ""})
        r = m.reply("ovos.ack")
        assert r.context.get("source") != ""
        assert "source" not in r.context

    def test_reply_strips_empty_members_from_list_source(self):
        """§3.3: no identifier is ever the empty string; a producer MUST NOT
        emit one. The array-of-strings form is a list of identifiers, so a
        ``""`` member is dropped the same as a scalar ``""`` would be."""
        m = Message("q.ask", {}, {"source": "A",
                                   "destination": ["", "B"]})
        r = m.reply("q.ans")
        assert r.context.get("source") == "B"
        assert r.context.get("source") != ""

    def test_reply_strips_none_members_from_list_source(self):
        """A ``None`` member of the array-of-strings form is an identifier
        under §3.3 too, so it is dropped the same as a scalar ``None``
        would be, and never picked as the new ``source``."""
        m = Message("q.ask", {}, {"source": "A",
                                   "destination": [None, "B"]})
        r = m.reply("q.ans")
        assert r.context.get("source") == "B"
        assert r.context.get("source") is not None

    _ABSENT = object()

    @pytest.mark.parametrize("source", ["A", "", _ABSENT])
    @pytest.mark.parametrize("destination", ["B", "", _ABSENT])
    def test_reply_empty_routing_key_equals_absent_key(self, source,
                                                       destination):
        """§3.3: a consumer that receives an empty-string ``source`` or
        ``destination`` "MUST treat the field as absent". So ``reply``
        on a context with "" MUST route as ``reply`` on the same context
        with that key removed (§5.2 step 3), and MUST NOT emit "".

        The array-of-strings form is deliberately out of scope here — it
        has no MSG-1 clause at all (T-2238), so this test only pins the
        conformant string/empty/absent cases, not the array picking that
        ``test_destination_array_picks_one_for_source`` covers."""
        def build(drop_empty):
            ctx = {}
            for key, value in (("source", source),
                               ("destination", destination)):
                if value is self._ABSENT:
                    continue
                if drop_empty and value == "":
                    continue
                ctx[key] = value
            return Message("ovos.req", {}, ctx).reply("ovos.ack").context

        def routing(ctx):
            return {k: ctx[k] for k in ("source", "destination") if k in ctx}

        got = routing(build(drop_empty=False))
        assert got == routing(build(drop_empty=True))
        # §5.2 steps 1-3 on the context with "" treated as absent,
        # computed here rather than read back from reply()
        src = None if source in ("", self._ABSENT) else source
        dst = None if destination in ("", self._ABSENT) else destination
        expected = {}
        if src is not None:
            expected["source"] = src
        if dst is not None:
            expected["destination"] = dst
            expected["source"] = dst
        if src is not None:
            expected["destination"] = src
        assert got == expected
        for value in got.values():
            members = value if isinstance(value, list) else [value]
            assert "" not in members

    def test_provided_non_routing_context_keys_pass_through(self):
        """Keys that are not ``source`` / ``destination`` overlay
        without being swapped — handy for custom session shapes or
        tracing identifiers."""
        m = Message("ovos.req", {}, {"source": "A", "destination": "B"})
        r = m.reply("ovos.ack", context={"trace_id": "abc"})
        assert r.context["trace_id"] == "abc"
        assert r.context["source"] == "B"
        assert r.context["destination"] == "A"


# --- §5.3 response ----------------------------------------------------------

class TestResponse:
    def test_topic_is_source_plus_dot_response(self):
        """§5.3: 'A ``response`` is a ``reply`` whose topic is the source
        topic suffixed with ``.response``.'"""
        m = Message("ovos.intent.list", {}, {"source": "A", "destination": "B"})
        r = m.response({"intents": []})
        assert r.msg_type == "ovos.intent.list.response"

    def test_response_swaps_routing_like_reply(self):
        m = Message("ovos.intent.list", {}, {"source": "A", "destination": "B"})
        r = m.response()
        assert r.context["source"] == "B"
        assert r.context["destination"] == "A"

    def test_response_to_suffixed_topic_warns_and_derives(self, caplog):
        """§5.3: 'T MUST NOT already end in .response' — the shorthand is
        undefined, so the method warns and still derives the legacy topic."""
        m = Message("ovos.test.response", {},
                    {"source": "A", "destination": "B"})
        with caplog.at_level(logging.WARNING, logger="ovos_spec_tools.message"):
            r = m.response()
        assert r.msg_type == "ovos.test.response.response"
        assert r.context["source"] == "B"
        assert r.context["destination"] == "A"
        assert len(caplog.records) == 1
        text = caplog.records[0].getMessage()
        assert "ovos.test.response" in text and "§5.3" in text
        assert "reply()" in text

    def test_response_to_dispatch_topic_warns_and_derives(self, caplog):
        """§5.3: 'T ... MUST NOT contain a `:`. A dispatch topic (§2.1.1)
        has no `.response` counterpart.'"""
        m = Message("question:query", {},
                    {"source": "A", "destination": "B"})
        with caplog.at_level(logging.WARNING, logger="ovos_spec_tools.message"):
            r = m.response({"answer": "x"})
        assert r.msg_type == "question:query.response"
        assert r.data == {"answer": "x"}
        assert r.context["source"] == "B"
        assert r.context["destination"] == "A"
        assert len(caplog.records) == 1
        text = caplog.records[0].getMessage()
        assert "question:query" in text and "§5.3" in text
        assert "reply()" in text

    def test_response_to_plain_dotted_topic_does_not_warn(self, caplog):
        m = Message("ovos.intent.list")
        with caplog.at_level(logging.WARNING, logger="ovos_spec_tools.message"):
            r = m.response()
        assert r.msg_type == "ovos.intent.list.response"
        assert caplog.records == []


# --- §4 session carrier -----------------------------------------------------

class TestSessionCarrier:
    def test_default_session_id_constant_matches_spec(self):
        """§4.1: 'The value "default" is reserved...'"""
        assert DEFAULT_SESSION_ID == "default"

    def test_absent_session_is_well_formed(self):
        """§4.3 / §7: 'a Message without [session] is well-formed'."""
        m = Message("ovos.test")
        assert "session" not in m.context

    def test_context_session_is_opaque_dict(self):
        """§4: 'session is mostly opaque under this specification.' The
        envelope does not parse it — any dict shape conforms."""
        m = Message("ovos.test", {},
                    {"session": {"weird": "shape", "session_id": "s1"}})
        round_tripped = Message.deserialize(m.serialize())
        assert round_tripped.context["session"]["weird"] == "shape"


# --- §3 routing key opacity -------------------------------------------------

class TestRoutingOpacity:
    def test_source_and_destination_can_be_arbitrary_strings(self):
        """§3.4: 'source and destination are opaque strings.'"""
        m = Message("ovos.test", {},
                    {"source": "anything-goes-here",
                     "destination": ["a@b", "c#d"]})
        assert Message.deserialize(m.serialize()) == m


# --- subclass-friendliness --------------------------------------------------

class TestSubclassDerivations:
    """Derivations and ``deserialize`` must return instances of the
    runtime class so ``ovos-bus-client``'s subclass propagates naturally
    through forward / reply / response chains."""

    class _BusClientMessage(Message):
        pass

    def test_forward_returns_subclass(self):
        m = self._BusClientMessage("ovos.a")
        assert isinstance(m.forward("ovos.b"), self._BusClientMessage)

    def test_reply_returns_subclass(self):
        m = self._BusClientMessage("ovos.a", {}, {"source": "x", "destination": "y"})
        assert isinstance(m.reply("ovos.b"), self._BusClientMessage)

    def test_response_returns_subclass(self):
        m = self._BusClientMessage("ovos.a", {}, {"source": "x", "destination": "y"})
        assert isinstance(m.response(), self._BusClientMessage)

    def test_deserialize_returns_subclass(self):
        payload = '{"type": "ovos.a", "data": {}, "context": {}}'
        assert isinstance(
            self._BusClientMessage.deserialize(payload),
            self._BusClientMessage)


def test_malformed_message_is_catchable_as_assertion_error():
    """Legacy ``ovos_bus_client.Message`` raised ``AssertionError`` from
    bare ``assert`` constructor checks; downstream code that catches
    that type must keep working through the migration."""
    with pytest.raises(AssertionError):
        Message("ok", data="not a dict")


# --- as_dict ----------------------------------------------------------------

def test_as_dict_returns_envelope_as_dict():
    m = Message("ovos.test", {"a": 1}, {"source": "skill"})
    d = m.as_dict
    assert isinstance(d, dict)
    assert d == {"type": "ovos.test", "data": {"a": 1},
                 "context": {"source": "skill"}}


def test_as_dict_walks_carrier_serialize_protocol():
    """``as_dict`` round-trips through ``serialize`` so nested objects
    with a ``.serialize()`` method are converted, same as on the wire."""

    class _Carrier:
        def serialize(self):
            return {"session_id": "s-7"}

    m = Message("ovos.test", {}, {"session": _Carrier()})
    assert m.as_dict["context"]["session"] == {"session_id": "s-7"}


# --- hashability (library-usefulness; not a spec rule) ----------------------

class TestHashable:
    def test_equal_messages_hash_equal(self):
        a = Message("ovos.test", {"x": 1}, {"source": "skills"})
        b = Message("ovos.test", {"x": 1}, {"source": "skills"})
        assert a == b
        assert hash(a) == hash(b)

    def test_usable_as_dict_key_and_set_member(self):
        a = Message("ovos.test", {"x": 1})
        b = Message("ovos.test", {"x": 1})
        c = Message("ovos.other", {"x": 1})
        d = {a: "value"}
        assert d[b] == "value"          # equal key hits the same bucket
        assert len({a, b, c}) == 2      # a and b collapse, c distinct

    def test_usable_in_lru_cache(self):
        import functools

        calls = []

        @functools.lru_cache(maxsize=None)
        def handler(msg):
            calls.append(msg.msg_type)
            return msg.msg_type.upper()

        m1 = Message("ovos.test", {"x": 1}, {"source": "a"})
        m2 = Message("ovos.test", {"x": 1}, {"source": "a"})  # equal to m1
        assert handler(m1) == "OVOS.TEST"
        assert handler(m2) == "OVOS.TEST"
        assert calls == ["ovos.test"]   # cached: only one underlying call

    def test_nested_dict_and_list_data_hashes(self):
        m = Message("ovos.test",
                    {"items": [1, 2, {"k": "v"}], "meta": {"a": [3, 4]}},
                    {"session": {"session_id": "s", "langs": ["en", "pt"]}})
        # must not raise, and must be stable across repeated calls
        assert hash(m) == hash(m)

    def test_int_and_float_data_hash_equal(self):
        # value-equality invariant: {"x": 1} == {"x": 1.0} so they MUST
        # hash equal (a json.dumps digest would break this).
        a = Message("ovos.test", {"x": 1})
        b = Message("ovos.test", {"x": 1.0})
        assert a == b
        assert hash(a) == hash(b)

    def test_mutation_then_rehash_changes_hash(self):
        # documented behavior: the hash is a point-in-time snapshot of the
        # mutable payload; mutating data after hashing changes the hash.
        m = Message("ovos.test", {"x": 1})
        h1 = hash(m)
        m.data["x"] = 2
        assert hash(m) != h1


# --- §2.1 type syntax on the wire --------------------------------------------

BAD_TYPES = ["", "a b", "a\tb", "a/b", "é.b", "a..b", "a.", ".a", "a::b",
             "a.:b", "a:.b", ":a", "a:"]
GOOD_TYPES = ["a", "a.b", "skill-id.author:IntentName", "recognizer_loop:utterance",
              "speak:b64_audio.response", "ovos.utterance.handle", "A_b-1.c"]


class TestTypeSyntax:
    @pytest.mark.parametrize("t", BAD_TYPES)
    def test_serialize_rejects(self, t):
        with pytest.raises(MalformedMessage, match="§2.1"):
            Message(t).serialize()

    @pytest.mark.parametrize("t", BAD_TYPES)
    def test_deserialize_rejects_json(self, t):
        with pytest.raises(MalformedMessage, match="§2.1"):
            Message.deserialize(json.dumps({"type": t}))

    @pytest.mark.parametrize("t", BAD_TYPES)
    def test_deserialize_rejects_dict(self, t):
        with pytest.raises(MalformedMessage, match="§2.1"):
            Message.deserialize({"type": t})

    @pytest.mark.parametrize("t", [5, None, [], {}])
    def test_deserialize_rejects_non_string(self, t):
        with pytest.raises(MalformedMessage, match="§2.1"):
            Message.deserialize({"type": t})
        with pytest.raises(MalformedMessage, match="§2.1"):
            Message.deserialize(json.dumps({"type": t}))

    def test_deserialize_missing_type_keeps_its_error(self):
        with pytest.raises(MalformedMessage, match="missing required key"):
            Message.deserialize({"data": {}})

    @pytest.mark.parametrize("t", GOOD_TYPES)
    def test_round_trip(self, t):
        assert Message.deserialize(Message(t).serialize()).msg_type == t
        assert Message.deserialize({"type": t}).msg_type == t

    def test_every_registered_topic_matches(self):
        topics = list(MIGRATION_MAP) + [v.value for v in MIGRATION_MAP.values()] \
            + [m.value for m in SpecMessage]
        assert len(topics) > 100
        bad = [t for t in topics if not _TYPE_SYNTAX_RE.fullmatch(t)]
        assert bad == [], f"{len(bad)} of {len(topics)} topics break §2.1"

    def test_constructor_and_derivations_accept_placeholder(self):
        assert Message("").msg_type == ""
        assert Message("").forward("a.b").serialize() == \
            json.dumps({"type": "a.b", "data": {}, "context": {}})


class TestIsValidType:
    VALID = ["a", "a.b", "skill-id.author:IntentName", "recognizer_loop:utterance",
             "ovos.utterance.handle", "A_b-1.c:d"]
    INVALID = ["", "a..b", "a.", ".a", "a::b", "a.:b", ":a", "a b", "a/b",
               "é.b", "a\n", "a.b\n", None, 5, b"a.b", ["a"]]

    @pytest.mark.parametrize("t", VALID)
    def test_valid(self, t):
        assert is_valid_type(t) is True

    @pytest.mark.parametrize("t", INVALID)
    def test_invalid(self, t):
        assert is_valid_type(t) is False

    @pytest.mark.parametrize("t", [t for t in VALID + INVALID if isinstance(t, str)])
    def test_agrees_with_serialize_and_deserialize(self, t):
        def raises(fn):
            try:
                fn()
            except MalformedMessage:
                return True
            return False
        assert is_valid_type(t) is (not raises(Message(t).serialize))
        assert is_valid_type(t) is (not raises(
            lambda: Message.deserialize(json.dumps({"type": t}))))

    def test_error_messages_unchanged(self):
        expected = ("'type' 'a..b' violates OVOS-MSG-1 §2.1 syntax: "
                    "non-empty segments of ASCII letters, digits, '_' and '-', "
                    "joined by single '.' or ':'")
        with pytest.raises(MalformedMessage) as ser:
            Message("a..b").serialize()
        with pytest.raises(MalformedMessage) as des:
            Message.deserialize({"type": "a..b"})
        assert str(ser.value) == expected
        assert str(des.value) == expected

    @pytest.mark.parametrize("value", [None, 5, ["a"]])
    def test_serialize_refuses_a_type_that_is_not_a_string(self, value):
        message = Message("a.b")
        message.msg_type = value
        with pytest.raises(MalformedMessage):
            message.serialize()

    def test_every_registered_topic_is_valid(self):
        topics = list(MIGRATION_MAP) + [v.value for v in MIGRATION_MAP.values()] \
            + [m.value for m in SpecMessage]
        assert len(topics) > 100
        assert [t for t in topics if not is_valid_type(t)] == []


# --- §6 finite, UTF-8, parsable payloads ------------------------------------

_NON_FINITE_FRAMES = [
    '{"type":"a.b","data":{"x":%s}}',
    '{"type":"a.b","context":{"x":%s}}',
    '{"type":"a.b","data":{"x":[1,{"y":%s}]}}',
]
_NON_FINITE = ["NaN", "Infinity", "-Infinity", "1e999", "-1e999"]


class TestUnparsablePayload:
    @pytest.mark.parametrize("constant", _NON_FINITE)
    @pytest.mark.parametrize("frame", _NON_FINITE_FRAMES)
    def test_non_finite_number_is_malformed(self, frame, constant):
        text = frame % constant
        with pytest.raises(MalformedMessage):
            Message.deserialize(text)
        with pytest.raises(MalformedMessage):
            Message.deserialize(text.encode())

    def test_string_value_and_key_named_like_a_constant_round_trip(self):
        wire = '{"type":"a.b","data":{"Infinity":"NaN"}}'
        for payload in (wire, wire.encode()):
            m = Message.deserialize(payload)
            assert m.data == {"Infinity": "NaN"}
            assert Message.deserialize(m.serialize()).data == {"Infinity": "NaN"}

    @pytest.mark.parametrize("text, value", [
        ("1e308", 1e308), ("-1e308", -1e308),
        ("12345678901234567890", 12345678901234567890), ("1.5", 1.5)])
    def test_large_finite_number_is_kept(self, text, value):
        m = Message.deserialize('{"type":"a.b","data":{"x":%s}}' % text)
        assert m.data["x"] == value
        assert type(m.data["x"]) is type(value)

    def test_bytes_that_are_not_utf8_are_malformed(self):
        with pytest.raises(MalformedMessage):
            Message.deserialize(b"\xff\xfe")

    def test_utf8_bytes_are_decoded(self):
        wire = '{"type":"a.b","data":{"x":"é"}}'.encode("utf-8")
        assert Message.deserialize(wire).data == {"x": "é"}
        assert Message.deserialize(bytearray(wire)).data == {"x": "é"}

    @pytest.mark.parametrize("open_, close", [("[", "]"), ('{"a":', "}")])
    def test_deep_nesting_never_raises_recursion_error(self, open_, close):
        """The depth that the parser refuses differs between interpreters."""
        n = 100000
        deep = '{"type":"a.b","data":{"x":%s1%s}}' % (open_ * n, close * n)
        for payload in (deep, deep.encode()):
            try:
                assert Message.deserialize(payload).msg_type == "a.b"
            except MalformedMessage as exc:
                assert "nested too deeply (§6)" in str(exc)
        assert Message.deserialize('{"type":"a.b"}').msg_type == "a.b"

    def test_parser_recursion_error_is_malformed(self, monkeypatch):
        class _Refuses:
            @staticmethod
            def decode(text):
                raise RecursionError("maximum recursion depth exceeded")
        monkeypatch.setattr(message_module, "_FINITE_DECODER", _Refuses)
        with pytest.raises(MalformedMessage, match="nested too deeply"):
            Message.deserialize('{"type":"a.b"}')
        with pytest.raises(MalformedSession, match="nested too deeply"):
            parse_session_payload('{"session_id":"s"}')


class TestNestingDepthLimit:
    """OVOS-MSG-1 §6: one container-depth limit on every interpreter (RFC 8259 §9)."""

    @staticmethod
    def _frame(n):
        # root object (depth 1) + data object (depth 2) + n lists
        inner = "[" * n + "1" + "]" * n
        return '{"type":"a.b","data":{"x":' + inner + '},"context":{}}'

    def test_frame_over_limit_is_malformed(self):
        """A frame deeper than the limit is MalformedMessage, not a late RecursionError."""
        wire = self._frame(900)
        for payload in (wire, wire.encode()):
            with pytest.raises(MalformedMessage, match=r"nested too deeply \(§6\)"):
                Message.deserialize(payload)

    def test_frame_one_over_limit_is_malformed(self):
        limit = message_module._MAX_NESTING_DEPTH
        wire = self._frame(limit - 1)  # depth limit + 1
        with pytest.raises(MalformedMessage, match="nested too deeply"):
            Message.deserialize(wire)

    def test_frame_at_limit_works_with_every_method(self):
        limit = message_module._MAX_NESTING_DEPTH
        wire = self._frame(limit - 2)  # depth = limit
        for payload in (wire, wire.encode()):
            m = Message.deserialize(payload)
            assert m.msg_type == "a.b"
            assert m.serialize().startswith('{"type": "a.b"')
            assert m.as_dict["type"] == "a.b"
            hash(m)
            repr(m)
            m.forward("a.c").serialize()
            m.reply("a.c").serialize()

    def test_deep_parsed_dict_is_malformed(self):
        limit = message_module._MAX_NESTING_DEPTH
        deep = 1
        for _ in range(limit):
            deep = [deep]
        with pytest.raises(MalformedMessage, match="nested too deeply"):
            Message.deserialize({"type": "a.b", "data": {"x": deep}})

    def test_brackets_inside_strings_do_not_count_toward_depth(self):
        wire = '{"type":"a.b","data":{"x":"' + "[" * 1000 + '"}}'
        assert Message.deserialize(wire).data["x"] == "[" * 1000


class TestWhitespaceAndBom:
    def test_surrounding_whitespace_is_accepted(self):
        assert Message.deserialize(' \n{"type":"a.b"}\t\n ').msg_type == "a.b"

    @pytest.mark.parametrize("payload", [
        '{"type":"a.b"} x', "", "   ", "﻿" + '{"type":"a.b"}',
        b'\xef\xbb\xbf{"type":"a.b"}'])
    def test_trailing_text_empty_and_bom_are_malformed(self, payload):
        with pytest.raises(MalformedMessage):
            Message.deserialize(payload)
