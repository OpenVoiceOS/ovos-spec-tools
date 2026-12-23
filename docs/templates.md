# 2. Sentence templates
<!-- agent-hint
covers: the sentence template grammar and how expand and iter_expand read it
source: ovos_spec_tools/expansion.py
generated: no
verify: python3 docs/check_page.py docs/templates.md
see: locale-resources.md
-->

> **Spec coverage.** This chapter is the reference for **OVOS-INTENT-1: the
> Sentence Template Grammar** (`expansion.py`). `expand()` is the *Expander*
> conformance role of OVOS-INTENT-1 §7: it implements the token set of §3, the
> enumeration algorithm of §4.1, and the malformed-form rejection of §3.6.

A **sentence template** is a compact string that stands for a set of
sentences. It is the grammar of OVOS-INTENT-1, and it is the foundation of this
package: resource files are lists of templates, and the dialog renderer
renders them.

`expand()` is the whole interface:

```python
from ovos_spec_tools import expand, MalformedTemplate
```

`expand(template)` returns the **sample set**, the finite list of sentences
the template denotes.

## The four tokens

A template is literal words interspersed with four kinds of token.

### Literal words

Anything that is not a token is literal text, matched verbatim:

```python
expand("turn on the lights")
# ['turn on the lights']
```

### Alternatives: `(a|b|c)`

Parentheses hold branches separated by `|`; each combination takes one branch:

```python
expand("(turn on|switch on|enable) it")
# ['turn on it', 'switch on it', 'enable it']
```

A branch may be empty: `(please|)` means "please, or nothing":

```python
expand("(please|) help me")
# ['please help me', 'help me']
```

### Optionals: `[x]`

`[x]` is exactly `(x|)`: the segment is included or omitted:

```python
expand("turn on [the] lights")
# ['turn on the lights', 'turn on lights']
```

Groups nest freely:

```python
expand("turn on [(all|every) ]light[s]")
# ['turn on all lights', 'turn on lights', 'turn on every lights',
#  'turn on all light', 'turn on light', 'turn on every light']
```

### Named slots: `{name}`

A `{name}` slot is a placeholder for a value that varies, such as a song
title or a city. It is **opaque**: expansion carries it through untouched and never
enumerates it.

```python
expand("(play|put on) {query}")
# ['play {query}', 'put on {query}']
```

Who fills a slot, and when, depends on the file role: an intent engine fills it
from speech; a skill fills a dialog slot before the phrase is spoken. Expansion
itself never does.

A slot that occurs in every sample of an intent is a **required** slot
(OVOS-INTENT-3 §5.3). In `play {query} [on {engine}]`, `{query}` is required
and `{engine}` is optional, because the sample `play {query}` does not have
it. `derive_required_slots` computes this set
([chapter 3](locale-resources.md)).

### Vocabulary references: `<name>`

`<name>` (OVOS-INTENT-1 §3.7) pulls in a named **vocabulary**, a reusable set
of phrasings, and expands it in place. Pass the vocabularies as a dict:

```python
expand("<greeting> [there]", {"greeting": ["hello", "hi", "hey"]})
# ['hello there', 'hi there', 'hey there', 'hello', 'hi', 'hey']
```

This is how you avoid repeating the same `(hello|hi|hey)` group across many
templates: define it once as a vocabulary, reference it as `<greeting>`. A
vocabulary may itself contain `<name>` references; they resolve recursively
(§4.1 step 1). A reference must resolve to a **slot-free** set, a vocabulary
may not introduce a `{slot}`, and a single-member vocabulary substitutes its
bare member rather than a one-branch group.

## How expansion works: the §4.1 algorithm

`expand()` follows OVOS-INTENT-1 §4.1 exactly, in order:

1. **Resolve `<name>` references** to alternative groups (recursively).
2. **Rewrite `[x]` as `(x|)`**: an optional is sugar for an empty branch.
3. **Cartesian product** of the innermost `(...)` groups, repeated until no
   parenthesis remains.
4. **Normalize whitespace**: collapse runs of spaces, strip the ends (this is
   what removes the double space an empty branch leaves behind).
5. **De-duplicate**, preserving first-seen order.

Worked through on `(turn|switch) [the] (light|fan)`: three 2-branch groups
once `[the]` becomes `(the|)`, so `2×2×2 = 8` combinations collapse (after
whitespace normalization) to the 8-sentence sample set of §4.2:

```python
expand("(turn|switch) [the] (light|fan)")
# ['turn the light', 'switch the light', 'turn light', 'switch light',
#  'turn the fan', 'switch the fan', 'turn fan', 'switch fan']
```

The **sample set is a set**: §4 defines its membership, not an ordering. So
the eight sentences are exactly those of §4.2, the sequence above is just the
order `expand()` happens to emit them in. Throughout, `{name}` slots are
**opaque**: carried through and never enumerated (§4.1 final note).

## Plain sentences and repeated templates

A template with none of the grammar characters `( ) [ ] { } < > |` is a plain
sentence. Its sample set is the sentence itself with its whitespace
normalized, so `expand()` returns it without parsing it. The §3.6 sample
checks still apply: a blank line raises `MalformedTemplate`. Most lines an
intent engine receives are plain: they are samples a skill already expanded.

One process often expands the same line several times: a skill checks its
templates while it loads, and the intent engines in the same process expand
them again when they receive them. `expand()` keeps the sample set of each
template that has no `vocabularies` argument, keyed by the template and the
direction, and returns a new list from it on the next call. `iter_expand()`
reads a kept sample set too, but keeps none itself.

- A template expanded with `vocabularies` is expanded every time, because a
  vocabulary can change between calls.
- A malformed template is not kept. It raises `MalformedTemplate` on every
  call.
- A template whose expansion logs a §3.6 warning is not kept, so that every
  call logs the warning.
- The cache holds at most 100,000 samples and at most 16,000,000 characters
  (each template and each sample), oldest template first out. It does not keep
  a template whose samples are more than a quarter of the sample bound, or
  whose characters are more than a quarter of the character bound.

## The input model

The grammar is built for **voice**. Templates and the utterances matched
against them are assumed already *ASR-normalized*: lowercase, alphanumeric
words, single spaces, no punctuation. This package **expands; it does not
normalize**. Normalization happens upstream.

One consequence: the metacharacters `( ) [ ] { } < > |` never occur as literal
spoken text, so there is no escaping mechanism and none is needed.

(`.dialog` phrases are the exception: they are spoken *output*, so they may
carry mixed case and punctuation. See [Dialog](dialog.md).)

## Malformed templates

A template that cannot mean anything sensible raises `MalformedTemplate`:

```python
try:
    expand("turn (on|off the lights")
except MalformedTemplate as error:
    print(error)   # unbalanced metacharacters ...
```

The malformed forms (OVOS-INTENT-1 §3.6):

| Form | Example | Why |
|------|---------|-----|
| Unbalanced metacharacters | `(a|b` | a bracket is never closed |
| Single-branch group | `(word)`, `()` | a group must offer a *choice* |
| Empty sample | `[hello]`, `(|)` | a sample with no words trains nothing |
| Slot-only template (input direction only) | `{name}` | a template needs anchoring literal text |
| Adjacent slots (input direction only) | `{a} {b}` | no word between two slots to delimit them |
| Repeated slot name (input direction only) | `{x} and {x}`, `{x} and {date:x}` | a slot name is defined once per sample |
| Undefined vocabulary | `<missing>` | no such vocabulary was supplied |
| Cyclic vocabulary | `<a>`→`<b>`→`<a>` | resolution would not terminate |

Two are checked against the **expanded samples**, not the raw template:
`{a} [x] {b}` is malformed because the empty-`x` branch yields the adjacent
pair `{a} {b}`; and a template is malformed if *any* branch combination
produces an empty sentence.

Three forms hold in the **input direction** only (§2): adjacent slots, the
slot-only template and the repeated slot name. The adjacent-slot rule
exists so a matcher can tell where one slot's value ends and the next begins.
A `.dialog` is output-direction: the caller gives one value per slot name and
the renderer puts each value in place of its name, so nothing recovers a value
from the rendered text (§5.1, §6). Two touching slots are therefore well formed
in a `.dialog`, and `{speed} {speed_unit}` is a correct spoken line. Pass the
direction to `expand` to read a template that way:

```python
expand("Wind is {speed} {speed_unit}.", direction="output")
```

A `.dialog` phrase that is a single slot, such as `{day}`, is well formed for
the same reason: the caller supplies the whole line.

A repeated slot name is malformed in an `.intent`, because the engine returns
one value per slot name and a second occurrence leaves open which span of the
utterance that value is. The comparison is on the name, so `{x} and {date:x}`
repeats a name. In a `.dialog` the caller gives one value per name, and the
renderer puts it in place of every occurrence. This line is well formed, and
both occurrences read the same number:

```
You may roll at most {number} dice. {number} is the limit.
```

A repeated name adds nothing to the declared slot set. The slot-name rule of
§3.4 holds in both directions.
`ovos-spec-lint` selects the direction from the file role, and the dialog
renderer always reads a phrase in the output direction. Adjacent slots,
slot-only templates and repeated slot names are input-direction only; every
other malformed form above
holds in both directions.

## Templates as training data

Expansion produces the *shape of the training data* a template contributes,
nothing more. A capable intent engine **generalizes beyond** the sample set: it
recognizes phrasings that were never enumerated. So keep templates focused and
readable. You are not obliged to spell out every wording. Matching and
generalization are the engine's job and are out of scope here.

## Take only some samples

A template with many groups expands to many samples. `iter_expand` yields them one at a time, in the order of `expand`, so you pay only for the samples that you take:

```python
from itertools import islice
from ovos_spec_tools import iter_expand

print(list(islice(iter_expand("(turn|switch) [the] (light|fan)"), 3)))
```

```text
['turn the light', 'switch the light', 'turn light']
```

## Next

[Locale resources](locale-resources.md), where templates live on disk, and
how to load them.

---
[← Getting started](getting-started.md) · [Home](index.md) · [Next →](locale-resources.md)
