# Bus messages
<!-- agent-hint
covers: the OVOS-MSG-1 message envelope, its serialization and its forward, reply and response derivations
source: ovos_spec_tools/message.py, ovos_spec_tools/session.py
generated: no
verify: python3 docs/check_examples.py
see: sessions-and-context.md
-->

`Message` is the envelope that OVOS components exchange on the bus. This page describes its fields, its JSON form and the three ways to derive one message from another. [OVOS-MSG-1](https://github.com/OpenVoiceOS/architecture/blob/dev/msg-1.md) defines the shape.

## Fields

| Attribute | JSON key | Holds |
| :--- | :--- | :--- |
| `msg_type` | `type` | the topic, such as `ovos.utterance.speak` or `<skill_id>:<intent_name>` |
| `data` | `data` | the payload of the topic |
| `context` | `context` | routing keys, the session and other metadata |

```python
from ovos_spec_tools import Message

message = Message("speak", {"utterance": "hello"}, {"source": "skill.id"})
```

`data` and `context` are optional. The object keeps the dictionaries that you give, not copies.

The constructor raises `MalformedMessage` when `msg_type` is not a string, or when `data` or `context` is not a dictionary. It accepts an empty `msg_type`, so that `Message("").forward(topic)` works. `serialize` rejects the empty string.

Two messages are equal when their type, data and context are equal. A message has a hash. Do not change a message that is a key of a dictionary.

## Routing keys

- `context["source"]` names the producer.
- `context["destination"]` names one receiver. When it is absent or empty, the message is a broadcast. The specification has no list form. To reach some receivers, send one message to each. The library accepts a list, because some components send one.

The library does not interpret these values.

## The session

`context["session"]` carries the [session](sessions-and-context.md). A message with no session belongs to the session `"default"` (`DEFAULT_SESSION_ID`), which means the device itself.

Put a dictionary there, such as `session.to_dict()`. Do not put a `Session` object there: its `serialize` method returns a string.

## Derive a message

Each method returns a new message of the same class, with a deep copy of the context.

### forward(msg_type, data=None)

Sends the event on under a new topic. `source` and `destination` do not change.

```python
next_message = message.forward("ovos.utterance.handled")
next_message.context   # {'source': 'skill.id'}
```

### reply(msg_type, data=None, context=None)

Sends a message back to the producer. The library adds `context` to the copy, then swaps the routing keys:

```python
request = Message("ovos.ping", {}, {"source": "A", "destination": "B"})
request.reply("ovos.pong").context   # {'source': 'B', 'destination': 'A'}
```

When the destination is a list, its first entry becomes the new source. A request with no destination keeps its source and gets the same value as its destination.

### response(data=None, context=None)

This is a `reply` with `.response` after the topic:

```python
Message("ovos.intent.list").response({"intents": []}).msg_type
# 'ovos.intent.list.response'
```

The method logs a warning for a topic that ends in `.response` or holds `:`. The specification does not define a response for these topics. Use `reply` with a topic of your own.

### The live session

When the message has a session, or has a session object bound to it, the derived message gets the live state from [`SessionManager`](sessions-and-context.md#sessionmanager):

- For the default session, it gets the stored default session.
- For a named session that is bound to the source message, it gets a dictionary with the state of that session object.
- For a named session that is not bound, the copy does not change.

A `session` that you give in the `context` argument of `reply` or `response` stays as you gave it.

## JSON form

```python
wire = message.serialize()
assert Message.deserialize(wire) == message
```

`serialize` returns one JSON object as a string. It replaces each object that has a `serialize` method with the result of that method. It raises `MalformedMessage` for a topic that breaks the type syntax, and `ValueError` for a number that is not finite.

`message.as_dict` gives the same envelope as a dictionary.

`Message.deserialize(payload)` takes a string, bytes or a dictionary. It raises `MalformedMessage` for:

- text that is not valid JSON
- bytes that are not UTF-8
- `NaN`, `Infinity` or a number that is too large
- a frame whose objects and arrays nest more than 100 levels deep (RFC 8259 §9; the root object counts as level 1, and a frame at or under the limit works with every method of `Message`)
- a root that is not an object
- a missing `type`, or a `type` that breaks the syntax
- a `data` or `context` that is not an object. An absent or `null` value is accepted, and it becomes an empty dictionary.

It ignores unknown keys at the top level. It does not check the numbers of a dictionary that you give; it checks the same depth limit on it. `MalformedMessage` is a `ValueError` and also an `AssertionError`.

## Topic syntax

A topic is one or more parts of ASCII letters, digits, `_` and `-`, joined by one `.` or `:`. `is_valid_type` tests a value:

```python
from ovos_spec_tools import is_valid_type

is_valid_type("skill-id.author:IntentName")  # True
is_valid_type("a..b")                        # False
is_valid_type("a.b\n")                       # False
is_valid_type(None)                          # False
```

## Limits of the envelope

There is no message ID and no link from a reply to its request. To match them, compare the `.response` topic and the session ID.

The class has no transport, encryption, delivery guarantee or order guarantee. `ovos-bus-client` gives the websocket transport.

A subclass keeps its class through `deserialize`, `forward`, `reply` and `response`.

---
[← Language matching](language-matching.md) · [Home](index.md) · [Next →](sessions-and-context.md)
