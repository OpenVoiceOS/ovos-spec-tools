# Getting started
<!-- agent-hint
covers: a first use of each part of ovos-spec-tools
source: pyproject.toml, ovos_spec_tools/__init__.py
generated: no
verify: python3 docs/check_examples.py
see: templates.md
-->

This page shows one short use of each part of the library. Each part has its own page with the details.

OVOS skills ship plain text files in a `locale/` folder: sentence templates, vocabularies and spoken phrases, one directory for each language. This library reads those formats as the OVOS specifications define them.

## Install

```bash
uv pip install --prerelease=allow ovos-spec-tools
```

PyPI holds only prerelease versions, and the flag tells `uv` to accept them. The one runtime dependency is `linguatag`. The `langcodes` extra installs nothing more: it exists so that a pin on `ovos-spec-tools[langcodes]` still resolves.

## Expand a template

A *template* describes many sentences at once. `expand` lists them:

```python
from ovos_spec_tools import expand

expand("(turn|switch) [the] light")
# ['turn the light', 'switch the light', 'turn light', 'switch light']
```

See [Sentence templates](templates.md).

## Load a locale folder

`LocaleResources` reads the files under `locale/<lang>/`. This example needs the files `play.intent` and `weather.dialog` in `my-skill/locale/en-US/`:

```python
from ovos_spec_tools import LocaleResources

res = LocaleResources("my-skill/locale")
res.load_intent("play", "en-US")     # the samples of play.intent
res.load_dialog("weather", "en-US")  # the phrases of weather.dialog
```

See [Locale resources](locale-resources.md).

## Render a spoken response

`render` picks one phrase and fills its slots:

```python
from ovos_spec_tools import render

render(["It is {temperature} degrees."], slots={"temperature": 21})
# 'It is 21 degrees.'
```

See [Dialog](dialog.md).

## Match a language tag

`closest_lang` finds the nearest available language:

```python
from ovos_spec_tools import closest_lang

closest_lang("en-AU", ["pt-BR", "en-US", "de-DE"])   # 'en-US'
```

See [Language matching](language-matching.md).

## Make a bus message

`Message` is the JSON envelope that OVOS components exchange:

```python
from ovos_spec_tools import Message

request = Message("ovos.intent.list", {}, {"source": "cli"})
answer = request.response({"intents": []})
answer.msg_type   # 'ovos.intent.list.response'
```

See [Bus messages](message.md).

## Lint a locale folder

```bash
ovos-spec-lint my-skill/locale
```

See [Linting](linting.md).

---
[Home](index.md) · [Next →](templates.md)
