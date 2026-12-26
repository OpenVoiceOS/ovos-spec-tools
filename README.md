# ovos-spec-tools
<!-- agent-hint
covers: what ovos-spec-tools is, how to install it, and where each topic is documented
source: pyproject.toml, ovos_spec_tools/__init__.py, ovos_spec_tools/lint.py
generated: no
verify: python3 docs/check_examples.py
see: docs/index.md
-->

`ovos-spec-tools` is the reference implementation of the [OVOS specifications](https://github.com/OpenVoiceOS/architecture). It is a Python library with one command, `ovos-spec-lint`.

The library does these tasks:

- It expands sentence templates.
- It loads `locale/` folders and renders dialogs and prompts.
- It matches language tags.
- It gives the bus message envelope, the session carrier and the intent context helpers.
- It defines keyword intents and the `ovos.*` topic names.

## Install

```bash
uv pip install --prerelease=allow ovos-spec-tools
```

PyPI holds only prerelease versions of this package and of its dependency `linguatag`. The `--prerelease=allow` flag tells `uv` to accept them.

## Quickstart

```python
from ovos_spec_tools import Message, closest_lang, expand

print(sorted(expand("(turn|switch) [the] (light|fan)")))
print(closest_lang("en-AU", ["pt-BR", "en-US"]))

request = Message("ovos.intent.list", {}, {"source": "cli", "destination": "core"})
reply = request.response({"intents": []})
print(reply.msg_type)
print(reply.context)
```

```text
['switch fan', 'switch light', 'switch the fan', 'switch the light', 'turn fan', 'turn light', 'turn the fan', 'turn the light']
en-US
ovos.intent.list.response
{'source': 'core', 'destination': 'cli'}
```

To check the files of a `locale/` folder:

```bash
ovos-spec-lint my-skill/locale
```

The command exits with 1 when it finds an error. Add `--strict` to fail on warnings too.

## Documentation

All pages are in reading order in [docs/index.md](docs/index.md). Example scripts are in [examples/](examples).

| Page | What you get there |
| :--- | :--- |
| [Getting started](docs/getting-started.md) | A first use of each part of the library |
| [Sentence templates](docs/templates.md) | The template grammar and `expand` |
| [Locale resources](docs/locale-resources.md) | The `locale/` folder and `LocaleResources` |
| [Language matching](docs/language-matching.md) | How language tags are compared |
| [Linting](docs/linting.md) | What `ovos-spec-lint` checks |
| [API reference](docs/api-reference.md) | Each public name and its signature |
| [OVOS technical manual](https://openvoiceos.github.io/beta-technical-manual/spec-tools-lib/) | How this library fits in the OVOS stack |

## Credits

Developed by [TigreGótico](https://tigregotico.pt) for [OpenVoiceOS](https://openvoiceos.org). Funded through the [NGI0 Commons Fund](https://nlnet.nl/commonsfund), a fund of [NLnet](https://nlnet.nl) with financial support from the European Commission's [Next Generation Internet](https://ngi.eu) programme, under grant agreement No [101135429](https://cordis.europa.eu/project/id/101135429).

[![NGI0 Commons Fund](./ngi.png)](https://nlnet.nl/project/OpenVoiceOS)

## License

Apache 2.0. See [LICENSE.md](LICENSE.md).
