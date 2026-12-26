# Locale resources
<!-- agent-hint
covers: the locale folder, its file roles, and how LocaleResources finds and loads the files
source: ovos_spec_tools/resources.py
generated: no
verify: python3 docs/check_examples.py
see: dialog.md
-->

A skill ships its text as plain files in a `locale/` folder. This page describes the folder of [OVOS-INTENT-2](https://github.com/OpenVoiceOS/architecture/blob/dev/intent-2.md) and the loader, `LocaleResources`.

## The folder layout

```
my-skill/
└── locale/
    ├── en-US/
    │   ├── play.intent
    │   ├── play.blacklist
    │   ├── play.required
    │   ├── confirm.dialog
    │   ├── media.entity
    │   └── yes.voc
    └── pt-PT/
        └── ...
```

- Each language has one directory, named with a BCP-47 tag such as `en-US`.
- A language directory can have subdirectories. The loader searches all of them.
- The base name and the extension together identify a resource. `play.intent` and `play.dialog` are two resources.
- Two files with the same name and extension in one language tree are an error.

## File roles

| Extension | Named slots | Content |
| :--- | :--- | :--- |
| `.intent` | yes | sentences that start one action of a skill |
| `.dialog` | yes | phrases that the assistant speaks |
| `.entity` | no | values for a slot |
| `.voc` | no | a named set of words or phrases |
| `.blacklist` | no | phrases that stop an intent |
| `.required` | no | keywords, one of which the utterance must hold |
| `.prompt` | yes | one whole text for a language model |

The first six roles hold one [template](templates.md) on each line. A line that starts with `#` and an empty line are ignored. The file is UTF-8, with or without a byte-order mark.

A `.prompt` file is different. The loader returns the whole text, `#` lines and empty lines included. Its slots are written `{{name}}` ([Dialog](dialog.md#render-a-prompt)).

## Required keywords and required slots

A `.blacklist` and a `.required` with the base name of an `.intent` both limit that intent. Both use the same test: a phrase *occurs* when its words are in the utterance as whole words, one directly after the other. `art` does not occur in `start`, and `turn light` does not occur in `turn the light`.

| File | The specification rejects the intent when |
| :--- | :--- |
| `play.blacklist` | one of its phrases occurs |
| `play.required` | none of its keywords occurs |

The library loads both files. An intent engine applies them. For a `.required` file, `required_keywords_reject` does the test:

```
# philosopher_dates.required
aristotle
aristoteles
(the stagirite|the philosopher of stagira)
```

```python
from ovos_spec_tools import LocaleResources, required_keywords_reject

res = LocaleResources("my-skill/locale")
keywords = res.load_required_keywords("philosopher_dates", "en-US")
required_keywords_reject("when was aristotle born", keywords)  # False
required_keywords_reject("when was einstein born", keywords)   # True
```

An empty keyword list never rejects. A missing file raises `FileNotFoundError`, and then the intent has no keyword rule.

Required *slots* need no file. The skill declares them with the intent handler. An intent with no declaration has no required slots. `derive_required_slots` gives the slots that are in every sample. A skill can declare such a slot as required and lose no template:

```python
from ovos_spec_tools import derive_required_slots

derive_required_slots(["play {query} [on {engine}]",
                       "i want to hear {query}"])   # frozenset({'query'})
```

## Load the files

```python
from ovos_spec_tools import LocaleResources

res = LocaleResources("my-skill/locale")
res.load_intent("play", "en-US")
res.load_intent("play", "pt-PT")     # the same object
```

You give the language on each call, so one object serves all the languages of a skill.

| Method | Returns |
| :--- | :--- |
| `load_intent(name, lang)` | the samples of all templates, with slots |
| `load_entity(name, lang)` | the expanded values |
| `load_vocabulary(name, lang)` | the expanded phrases |
| `load_blacklist(name, lang)` | the expanded phrases |
| `load_required_keywords(name, lang)` | the expanded keywords |
| `load_dialog(name, lang)` | the phrases as written, not expanded |
| `load_prompt(name, lang)` | the whole `.prompt` text |
| `vocabularies(lang)` | a dictionary of each `.voc` name to its lines |
| `entities(lang)` | a dictionary of each `.entity` name to its values |
| `vocabulary_keywords(lang)` | `(name, entity, aliases)` for each `.voc` line |
| `entity_keywords(lang)` | `(name, entity, aliases)` for each `.entity` line |
| `voc_list(name, lang)` | the phrases of a `.voc`, or `[]` |
| `voc_match(utterance, name, lang)` | `True` when a phrase of the `.voc` occurs |
| `remove_voc(utterance, name, lang)` | the utterance without the phrases of the `.voc` |
| `find(name, extension, lang)` | the path of the file, or `None` |

A `<name>` reference in an `.intent` reads the `.voc` files of the same language. You do not give the vocabularies.

## Errors

- A missing file raises `FileNotFoundError`.
- An empty file raises `MalformedResource`.
- Two files with one name and extension in one language tree raise `MalformedResource`.
- A slot in an `.entity`, `.voc`, `.blacklist` or `.required` file raises `MalformedResource`. In these files, a line that is only a slot, such as `{name}`, or that holds two adjacent slots, is a malformed template and raises `MalformedTemplate`.
- A malformed template raises `MalformedTemplate`. For a `.dialog`, the error comes when you render the phrase, because `load_dialog` does not expand it.
- A line with a `|` outside a group is skipped with a warning. When no line is left, the loader raises `MalformedResource`. A `<name>` reference is different. When the `.voc` that it reads holds such a line, the expansion of the template with the reference raises `MalformedTemplate`: at the load of an `.intent` or slot-free file, and at the render of a `.dialog`.

## Override order

Three folders can hold a resource. The first match wins, and it replaces the whole file of a lower level. `vocabulary_keywords` and `entity_keywords` are the exception: they give the lines of the files at all levels. The order is:

1. `user_locale`: the files of one user.
2. `skill_locale`: the files of the skill.
3. `core_locale`: the fallback files of the assistant.

```python
res = LocaleResources(
    skill_locale="my-skill/locale",
    core_locale="/opt/ovos/locale",
    user_locale="/home/me/.local/share/ovos/my-skill/locale",
)
```

The library has no default paths. The caller gives each folder.

## Cache and snapshot

The constructor reads the skill and core folders one time and keeps their content in memory. To see a change in these folders, make a new object. A file that the constructor cannot read does not stop the constructor. The error comes when you ask for that resource. An unreadable `.voc` also stops the load of each `.intent` and slot-free file of its language, because these files can refer to it. With no user folder, an `.intent` or slot-free file that raises `OSError` also stops the first load of its language.

The user folder is live. The loader reads it on each call.

With no user folder, the first load of a language expands all the `.intent` and slot-free files of that language and keeps the results. With a user folder, each call expands the files again.

The `langs` argument limits the folders that the constructor reads. `LocaleResources(folder, langs=["en"])` reads only the directories that `en` resolves to. A request that resolves outside this set raises `LookupError`. `find`, `load_dialog` and `load_prompt` still return a file from the user folder for any language.

## Language fallback

When there is no directory for a language, the loader uses the nearest one, when it is near enough:

```python
res.load_intent("play", "en-AU")   # reads en-US/ when there is no en-AU/
```

Two constructor arguments control this:

- `max_language_distance` (default 10) is the largest [distance](language-matching.md) that the loader accepts. With `0`, only a tag at distance 0 matches.
- `lang_resolver` is a function `(target, available, max_distance) -> str | None`. The default is `closest_lang`.

`find_lang_dir(base_path, lang)` applies the same rule to one folder of language directories. `iter_locale_dirs(root, native_langs=None)` yields `(lang, path)` for each directory in `<root>/locale/`.

## Match text without a loader

`voc_match`, `remove_voc` and the keyword methods use these functions. You can also call them yourself:

| Function | Does |
| :--- | :--- |
| `normalize_for_match(text)` | lowercase, no accents, no punctuation |
| `utterance_contains(utterance, samples)` | tests if a sample occurs as whole words |
| `strip_samples(utterance, samples)` | removes the samples, longest first, ignoring case |
| `split_unspaced(text)` | splits Chinese, Japanese, Thai, Lao, Khmer and Myanmar text into characters |
| `keyword_form(line)` | gives one line as `(entity, aliases)` |

`utterance_contains` and `voc_match` take `strip_diacritics` and `strip_punct`. Set `strip_diacritics=False` for a language where accents change the meaning, such as French `ou` and `où`. They take `exact=True` to match the whole utterance.

---
[← Sentence templates](templates.md) · [Home](index.md) · [Next →](dialog.md)
