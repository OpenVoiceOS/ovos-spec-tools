# AGENTS.md

`ovos-spec-tools` is the reference implementation of the OVOS specifications in `OpenVoiceOS/architecture`. It is a library with one command, `ovos-spec-lint`. `docs/spec-traceability.md` maps each public name to its spec section.

## Map

| Path | Holds |
| :--- | :--- |
| `ovos_spec_tools/expansion.py` | `expand`, `iter_expand`, `inline_keywords`: OVOS-INTENT-1 templates |
| `ovos_spec_tools/resources.py` | `LocaleResources` and match helpers: OVOS-INTENT-2 locale folders |
| `ovos_spec_tools/dialog.py`, `prompt.py` | Dialog and prompt rendering |
| `ovos_spec_tools/language.py` | A re-export of linguatag |
| `ovos_spec_tools/message.py`, `messages.py` | The message envelope, `SpecMessage`, the legacy topic map |
| `ovos_spec_tools/session.py`, `context.py` | `Session`, `SessionManager`, intent context |
| `ovos_spec_tools/intent.py`, `intent_topics.py` | Keyword intents, typed slots, intent topics |
| `ovos_spec_tools/lint.py` | The `ovos-spec-lint` command |
| `test/` | The tests |
| `docs/` | The documentation. Start at `docs/index.md`. |
| `examples/` | Example scripts and locale folders |

## Setup, test, lint

```bash
uv venv
uv pip install --python .venv/bin/python --prerelease=allow -e ".[test]"
.venv/bin/pytest test
uvx ruff check .
python3 docs/check_examples.py
```

- CI runs `test` with the `test` extra (`.github/workflows/build-tests.yml`).
- `.github/workflows/lint.yml` runs ruff on pull requests.
- `docs/check_examples.py` compares the tables, the stated defaults and the code names of the docs with the source. No workflow runs it. Run it after a change to a public name, a signature, a default, a topic or a session field, and after a docs edit.

## Rules that a test enforces

- `SpecMessage` holds exactly the topics of `SPEC_STATIC_TOPICS` in `test/test_messages.py`. A new topic goes in both.
- `SpecMessage` has no topic with `<` or `:`, and no topic that no specification defines.
- `MIGRATION_PAYLOAD_TRANSFORMS` holds only the three shape-changing pairs.

## Rules

- Open pull requests against `dev`, as drafts until CI passes. Never push to `dev` or `master`.
- Use conventional commits. Use `feat:` only for a change that a user or a consumer can see.
- Do not edit `ovos_spec_tools/version.py`. The release workflow sets the version.
- Put an AI disclosure at the top of each PR and issue that an agent writes. Name the exact model and say that no human reviewed the text.
- Use `uv`, not `pip`. Use floor pins with prereleases (`>=X.Y.Za1`). Use no lockfile and no git URL dependency. All metadata is in `pyproject.toml`.
- The one runtime dependency is `linguatag`. Do not add another one without the maintainer's approval.
- `ovos-core`, `ovos-workshop`, `ovos-bus-client` and `ovos-utils` import this package. Before you change a public name, search their clones with `git grep` on `origin/dev`, and fix them first.
- A regression test fails on the code before the fix and passes after it.
- A change in behaviour updates the page in `docs/` that describes it.
