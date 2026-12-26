# Sentence templates
<!-- agent-hint
covers: the sentence template grammar and how expand, iter_expand and inline_keywords read it
source: ovos_spec_tools/expansion.py
generated: no
verify: python3 docs/check_examples.py
see: locale-resources.md
-->

A *sentence template* is a short string that stands for a set of sentences. This page describes the grammar of [OVOS-INTENT-1](https://github.com/OpenVoiceOS/architecture/blob/dev/intent-1.md) and the functions that expand it.

`expand(template)` returns the *sample set*: the list of the distinct sentences that the template denotes, in the order in which `expand` makes them.

```python
from ovos_spec_tools import expand

expand("(turn|switch) [the] (light|fan)")
# ['turn the light', 'switch the light', 'turn light', 'switch light',
#  'turn the fan', 'switch the fan', 'turn fan', 'switch fan']
```

The specification defines which sentences are in the set, not their order.

## Literal words

Text that is not a token stays as it is:

```python
expand("turn on the lights")
# ['turn on the lights']
```

## Alternatives: `(a|b|c)`

A group holds branches, separated by `|`. Each sample takes one branch. A branch can be empty:

```python
expand("(turn on|switch on|enable) it")
# ['turn on it', 'switch on it', 'enable it']

expand("(please|) help me")
# ['please help me', 'help me']
```

A group with one branch, such as `(word)`, is not an error. The expander logs a warning and reads it as `word`.

## Optionals: `[x]`

`[x]` is the same as `(x|)`. Groups can nest:

```python
expand("turn on [the] lights")
# ['turn on the lights', 'turn on lights']

expand("turn on [(all|every) ]light[s]")
# ['turn on all lights', 'turn on lights', 'turn on every lights',
#  'turn on all light', 'turn on light', 'turn on every light']
```

## Named slots: `{name}`

A slot is a place for a value that changes, such as a song title. The expander does not change it:

```python
expand("(play|put on) {query}")
# ['play {query}', 'put on {query}']
```

A name starts with a lowercase letter and holds lowercase letters, digits and underscores. `{{name}}` is the same slot as `{name}`.

A slot can have a type prefix, as in `{number:level}`. The samples hold the slot without the prefix:

```python
expand("set the volume to {number:level}")
# ['set the volume to {level}']
```

The registered types are `number`, `duration`, `date`, `color`, `language`, `location` and `timezone`. The expander logs a warning for another type and reads the slot with no type. See [typed slots](intents.md#typed-slots) for the value of each type.

A skill can declare a slot as *required*. The intent then matches only when the slot has a value. `derive_required_slots` finds the slots that are in every sample ([Locale resources](locale-resources.md#required-keywords-and-required-slots)).

## Vocabulary references: `<name>`

`<name>` inserts a named set of phrases. Give the sets as a dictionary:

```python
expand("<greeting> [there]", {"greeting": ["hello", "hi", "hey"]})
# ['hello there', 'hi there', 'hey there', 'hello', 'hi', 'hey']
```

A vocabulary can refer to other vocabularies. It cannot hold a slot.

`inline_keywords(template, vocabularies)` replaces only the references and returns the template. Use it for an engine that expands templates itself:

```python
from ovos_spec_tools import inline_keywords

inline_keywords("<turn_on> [the] {name}", {"turn_on": ["turn on", "switch on"]})
# '(turn on|switch on) [the] {name}'
```

This function does not check the template, but a loop of references raises `MalformedTemplate`. A reference to an unknown vocabulary becomes plain text. With no vocabularies, the function returns the template unchanged. With `max_values`, a larger vocabulary raises `MalformedTemplate`.

## The expansion steps

1. Read `{{name}}` as `{name}` and remove type prefixes.
2. Check the brackets, the names and the position of each `|`.
3. Replace each `<name>` reference with the members of the vocabulary.
4. Read `[x]` as `(x|)`.
5. Combine the branches of all groups.
6. Join the words of each sample with single spaces.
7. Remove repeated samples.

## Plain sentences and repeated templates

A template with none of the characters `( ) [ ] { } < > |` is a plain sentence. `expand` does not parse it. It only normalizes the spaces and checks that the sample is not empty.

`expand` keeps the sample set of each template that it expands with no vocabularies. The key is the template and the direction. The next call returns a new list from this cache. `iter_expand` reads the cache, but it does not write to it.

- A template that uses `vocabularies` is expanded on each call.
- A template that raises or logs a warning is not kept.
- The cache holds at most 100,000 samples and 16,000,000 characters. When it is full, the template with the longest time since its last use goes out first.
- A template whose samples are more than a quarter of one of these limits is not kept.

## Input and output direction

Templates have a direction. An *input* template is one that an engine matches, such as an `.intent`, `.voc` or `.entity` line. An *output* template is one that the assistant speaks, which is a `.dialog` line. The default is `input`.

The text of an input template is normalized speech text: lowercase words with single spaces and no punctuation. The library does not normalize text. There is no escape character.

A `.dialog` line can have capital letters and punctuation. Two slots can also be next to each other, because the caller gives each value:

```python
expand("Wind is {speed} {unit}.", direction="output")
# ['Wind is {speed} {unit}.']
```

## Malformed templates

A malformed template raises `MalformedTemplate`, a `ValueError`:

```python
from ovos_spec_tools import MalformedTemplate

try:
    expand("turn (on|off the lights")
except MalformedTemplate as error:
    print(error)   # unbalanced metacharacters in template ...
```

| Form | Example | Rule |
| :--- | :--- | :--- |
| Unbalanced brackets | `(a\|b` | each bracket has a partner |
| Bad name | `{Name}` | names are lowercase |
| Empty group | `()` | a group holds text |
| Pipe outside a group | `a\|b` | write two lines, or `(a\|b)` |
| Empty sample | `[hello]` | each sample has a word |
| Repeated slot name | `{x} and {x}` | one slot name, one time in each sample |
| Unknown vocabulary | `<missing>` | the dictionary holds the name |
| Vocabulary loop | `<a>` refers to `<b>`, which refers to `<a>` | references end |
| Slot-only template (input only) | `{name}` | an input template has a literal word |
| Adjacent slots (input only) | `{a} {b}` | a word separates two slots |

The expander checks the adjacent-slot rule on each sample. Thus `{a} [x] {b}` is malformed, because one sample is `{a} {b}`.

## Take only some samples

A template with many groups makes many samples. `iter_expand` yields them one at a time, in the order of `expand`:

```python
from itertools import islice
from ovos_spec_tools import iter_expand

print(list(islice(iter_expand("(turn|switch) [the] (light|fan)"), 3)))
```

```text
['turn the light', 'switch the light', 'turn light']
```

---
[← Getting started](getting-started.md) · [Home](index.md) · [Next →](locale-resources.md)
