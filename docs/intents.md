# Keyword intents and typed slots
<!-- agent-hint
covers: how to build a keyword intent with IntentBuilder, how to test an utterance with voc_match, and the typed slot values
source: ovos_spec_tools/intent.py, ovos_spec_tools/lint.py
generated: no
verify: python3 docs/check_examples.py
see: linting.md
-->

A *keyword intent* lists the vocabularies that an utterance must hold, can hold or must not hold. This page shows how to describe one with no intent engine installed.

## Example

```python
from ovos_spec_tools import IntentBuilder

intent = IntentBuilder("WeatherIntent").require("weather").optionally("location").build()
print(intent.to_keyword_payload("weather.skill"))
```

```text
{'skill_id': 'weather.skill', 'intent_name': 'WeatherIntent', 'required': [{'name': 'weather'}], 'optional': [{'name': 'location'}], 'one_of': [], 'excluded': []}
```

## Steps

1. Make an `IntentBuilder` with the intent name.
2. Add the vocabularies with `require`, `optionally`, `one_of` and `exclude`. Each call of `one_of` adds one group.
3. Call `build`. It returns an `Intent`.
4. Call `to_keyword_payload(skill_id, lang, samples)` to get the registration payload of [OVOS-INTENT-4](https://github.com/OpenVoiceOS/architecture/blob/dev/intent-4.md). `samples` maps a vocabulary name to its phrases.

A keyword intent is malformed when it has no `require` and no `one_of` entry, or when one vocabulary has two roles. `build` and `to_keyword_payload` log a warning and continue. `Intent.validate` raises `MalformedIntent`.

`open_intent_envelope(message)` reads an `Intent` from a registration message. It accepts the keys of the specification and the keys of the legacy format. From a vocabulary of the specification format, it keeps the name and drops the samples.

`IntentBuilder` has the same method names as the `IntentBuilder` of `ovos-workshop`. The classes do not match utterances.

## Match a vocabulary file

`voc_match` tests if a phrase of one `.voc` file occurs in an utterance:

```python
from ovos_spec_tools import voc_match

voc_match("yes, please", "yes", "en-US", "my-skill/locale")
```

This example needs the file `my-skill/locale/en-US/yes.voc`. A phrase must occur as whole words: the phrase `yes` matches "yes, please" and not "yesterday". A missing file gives `False`.

The `locale` argument is one of these:

- a `locale/` directory. The library reads it one time and keeps the 32 directories that were used last.
- a list of directories in the order user, skill, core. With more than one, the library reads all of them on each call. A list with one directory is the same as that directory.
- a `LocaleResources`.

Pass `exact=True` to match the whole utterance.

For an engine that cannot read `.voc` files, [`inline_keywords`](templates.md#vocabulary-references-name) writes each `<name>` reference as a group.

## Typed slots

A template can give a slot a type, as in `{number:level}` ([Sentence templates](templates.md#named-slots-name)). `declared_slot_types` reads the types:

```python
from ovos_spec_tools import declared_slot_types

declared_slot_types(["set the volume to {number:level}"])   # {'level': 'number'}
```

`validate_slot_types` checks a map of slot names to types against the templates.

A `typed_slots` map carries the values that an engine extracted. Each key is a type, and each value is a list of entries with `span`, `surface` and `value`. `span` is a `[start, end]` pair of integers. `surface` is the text.

| Type | `value` |
| :--- | :--- |
| `number` | a finite number |
| `duration` | a finite number |
| `date` | an RFC 3339 timestamp string |
| `color` | `{"hex": "#rrggbb", "name": ...}` |
| `language` | `{"code": ..., "name": ...}`, with a lowercase BCP-47 code |
| `location` | `{"name": ..., "kind": ...}`, where `kind` is `city`, `country`, `region` or `null` |
| `timezone` | `{"tz": "Area/City"}` |

`validate_typed_slots` raises `MalformedTypedSlots` for a map that breaks these rules. `drop_unregistered_typed_slots` returns a copy with no unknown types and no empty lists.

---
[← Bus topics and the legacy bridge](bus-namespaces.md) · [Home](index.md) · [Next →](linting.md)
