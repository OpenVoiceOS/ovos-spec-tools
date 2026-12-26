# ovos-spec-tools documentation
<!-- agent-hint
covers: the reading order of the ovos-spec-tools docs and the scope of the package
source: docs/*.md, ovos_spec_tools/__init__.py
generated: no
verify: python3 docs/check_examples.py
see: getting-started.md
-->

`ovos-spec-tools` gives OVOS components one implementation of the primitives that the OVOS specifications describe. The [README](../README.md#install) gives the install command.

```mermaid
flowchart LR
    T[sentence template] -- expand --> S[samples]
    L[locale folder] -- LocaleResources --> I[intents, vocabularies, dialogs, prompts]
    I -- render --> R[spoken response or prompt]
    G[language tag] -- closest_lang --> B[best available language]
    M[Message] -- forward / reply / response --> W[JSON on the bus]
```

A renderer call with one phrase shows the shape of the library:

```python
from ovos_spec_tools import render

print(render(["It is {temperature} degrees."], slots={"temperature": 21}))
```

```text
It is 21 degrees.
```

## Pages

Read the pages in order. The templates page is the base for the pages about files and dialogs.

| Page | What you get there |
| :--- | :--- |
| [getting-started.md](getting-started.md) | A first use of each part of the library |
| [templates.md](templates.md) | Alternatives, optionals, slots, vocabulary references and malformed forms |
| [locale-resources.md](locale-resources.md) | The `locale/` folder, the file roles, and how to load them |
| [dialog.md](dialog.md) | How to choose and fill a spoken response, and how to render a prompt |
| [language-matching.md](language-matching.md) | Tag standardization, distance and the closest match |
| [message.md](message.md) | The message envelope and `forward`, `reply`, `response` |
| [sessions-and-context.md](sessions-and-context.md) | `Session`, `SessionManager` and the intent context helpers |
| [bus-namespaces.md](bus-namespaces.md) | `SpecMessage`, the legacy topic map and the bridge |
| [intents.md](intents.md) | Keyword intents, `voc_match` and typed slots |
| [linting.md](linting.md) | How to check a locale folder on the command line or in CI |
| [api-reference.md](api-reference.md) | Each public name and its signature |
| [spec-traceability.md](spec-traceability.md) | Each public name and the spec section that it implements |
| [migration.md](migration.md) | What to change when code moves from older OVOS helpers |

## Scope

The package expands templates, loads resources, renders text, matches languages, lints folders and gives the message and session formats.

The package does not recognize intents: an intent engine does that. It does not carry messages: `ovos-bus-client` is the websocket transport.
