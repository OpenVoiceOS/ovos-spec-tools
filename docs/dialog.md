# Dialog and prompts
<!-- agent-hint
covers: how render and DialogRenderer choose and fill a dialog, and how render_prompt fills a prompt
source: ovos_spec_tools/dialog.py, ovos_spec_tools/prompt.py
generated: no
verify: python3 docs/check_examples.py
see: language-matching.md
-->

A `.dialog` file holds the phrases that an assistant speaks for one response. A `.prompt` file holds a prompt for a language model. This page shows how to turn each file into text.

To *render* a dialog, the library picks one phrase, picks one variant of its `(a|b)` and `[x]` groups, and fills its slots.

```
# weather.dialog
It is {temperature} degrees.
Right now it's {temperature} degrees out.
(Currently|At the moment) {temperature} degrees.
```

All the phrases of one `.dialog` must declare the same set of slots. A different set raises `MalformedTemplate`. `verify_slot_consistency(phrases)` does this check alone.

## Render a list of phrases

```python
from ovos_spec_tools import render

render(["It is {temperature} degrees."], slots={"temperature": 21})
# 'It is 21 degrees.'
```

`render` takes these arguments:

- `slots`: a value for each slot, as a dictionary. Each value becomes text.
- `vocabularies`: the sets for `<name>` references.
- `rng`: an object with a `choice` method. Give a seeded `random.Random` for the same output each time.

The library expands the phrase before it fills the slots. A value such as `"(a|b)"` stays as it is.

A slot with no value raises `UnfilledSlot`. An empty list of phrases raises `ValueError`.

## Render a named dialog

`DialogRenderer` reads one `.dialog` from a [`LocaleResources`](locale-resources.md). You give the language on each call, so one renderer serves all languages:

```python
from ovos_spec_tools import DialogRenderer, LocaleResources

res = LocaleResources("my-skill/locale")
renderer = DialogRenderer(res, "weather")
renderer.render("en-US", {"temperature": 21})
renderer.render("pt-PT", {"temperature": 22})
```

The renderer does not pick the phrase that it picked last time for the same language, when the dialog has more than one phrase.

It takes a slot value from the first source that has it:

1. The `slots` of this `render` call.
2. The default `slots` of the constructor.
3. A random value from the `.entity` file with the name of the slot.

With no value, it raises `UnfilledSlot`. A missing `.dialog` file raises `FileNotFoundError`.

```python
renderer = DialogRenderer(res, "greeting", slots={"assistant": "OVOS"})
renderer.render("en-US")
```

## Render a prompt

A `.prompt` is not a template. The whole file is one prompt, and only `{{name}}` is a slot:

```python
from ovos_spec_tools import render_prompt

render_prompt('You are {{role}}. Reply as {"answer": "..."}.', {"role": "brief"})
# 'You are brief. Reply as {"answer": "..."}.'
```

The library replaces `{{name}}` only when both conditions are true:

- the caller gives a value for `name`
- the token is not inside a fenced code block

A line that starts with three backticks, after spaces or tabs, opens or closes a fence. A fence that does not close runs to the end of the text.

All other text stays unchanged:

- A `{{name}}` with no value stays in the text. A prompt slot is optional.
- A single `{name}`, JSON braces and HTML comments are plain text.

`PromptRenderer` reads a `.prompt` from a `LocaleResources`, with a language on each call and default values:

```python
from ovos_spec_tools import PromptRenderer

renderer = PromptRenderer(res, "system", slots={"assistant": "OVOS"})
renderer.render("en-US", {"query": "what time is it"})
```

A missing file raises `FileNotFoundError`. An empty file raises `MalformedResource`.

---
[← Locale resources](locale-resources.md) · [Home](index.md) · [Next →](language-matching.md)
