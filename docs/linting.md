# Linting
<!-- agent-hint
covers: how to check a locale folder with ovos-spec-lint and lint_locale
source: ovos_spec_tools/lint.py, pyproject.toml
generated: no
verify: python3 docs/check_examples.py
see: api-reference.md
-->

`ovos-spec-lint` checks the templates and the file names of a locale folder against [OVOS-INTENT-1](https://github.com/OpenVoiceOS/architecture/blob/dev/intent-1.md) and [OVOS-INTENT-2](https://github.com/OpenVoiceOS/architecture/blob/dev/intent-2.md). It reports all problems in one run.

## Run the command

```bash
ovos-spec-lint path/to/locale
```

The path is a `locale/` directory, or one language directory. A directory whose name looks like a language tag (two or three letters, with optional parts after `-`) is read as one language.

| Option | Effect |
| :--- | :--- |
| `--strict` | warnings also make the exit code 1 |
| `--spec-version {0,1,2,3,4}` | the target version, default 4 |

Each finding is one line, `path: severity: message`. A pipe outside a group, and a sample with no required keyword, show `path:line`. Other findings about one template show the template at the end, as `[in: ...]`. The last line counts the findings. For a folder with an `old.rx` file and an empty `empty.voc` file in `en-US/`, the output is:

```
locale/en-US/old.rx: warning: .rx is a legacy file type, not an OVOS-INTENT-2 resource role (OVOS-INTENT-2 §1)
locale/en-US/empty.voc: error: empty file — every resource file must contribute at least one template (OVOS-INTENT-2 §5)

1 error(s), 1 warning(s)
```

The exit code is 1 when there is an error, and 0 in the other cases.

## Errors

- A malformed template. See the list in [Sentence templates](templates.md#malformed-templates).
- A `|` outside every group, with its line number.
- A slot in an `.entity`, `.voc`, `.blacklist` or `.required` file.
- A `.dialog` whose phrases declare different slot sets. An `.intent` can declare different slot sets.
- An empty file, or a `.prompt` with only spaces.
- A file that is not UTF-8.
- A base name with other characters than lowercase letters, digits and `_`.
- An `.entity` base name that starts with a digit.
- Two files with the same extension and base name in one language tree.
- A path that is not a directory.

A group with one branch, such as `(word)`, is not a finding. The expander logs a warning.

## Warnings

- A resource file outside a language directory.
- A `locale/` directory with no language directory.
- A language directory whose name is not a language tag.
- A language directory with no resource files.
- A file name that is not lowercase.
- A legacy file type: `.rx`, `.value`, `.list`, `.word`, `.template` or `.qml`.
- A `.blacklist` with no `.intent`, `.entity`, `.voc` or slot of the same name.
- A `.required` with no `.intent` of the same name.
- A sample with no slot and no keyword of the paired `.required`. The intent can never match it.
- A role that is newer than the target version.

A `.prompt` is not a template. The linter checks only its name and that it holds text.

## Target a version

A device can run an older runtime. `--spec-version` reports features that are newer than the target:

| Version | Adds |
| :--- | :--- |
| 0 | the legacy behaviour |
| 1 | the `.blacklist` role |
| 2 | `<name>` vocabulary references |
| 3 | the `.prompt` role |
| 4 | the `.required` role (default) |

A newer role is a warning. A `<name>` reference with a version below 2 is an error.

## Use it in code

```python
from ovos_spec_tools import lint_locale

findings = lint_locale("my-skill/locale")
for finding in findings:
    print(finding.severity, finding.path, finding.line, finding.message)

errors = [f for f in findings if f.severity == "error"]
```

`lint_locale(path, spec_version=4)` returns a list of `Finding` objects. `line` is a number only for a pipe outside a group and for a sample with no required keyword. For each other finding it is `None`.

`validate_required_slots` and `lint_required_slots` check a `required_slots` list against the templates: a slot that no template declares is an error. `validate_slot_types` and `lint_slot_types` do the same for `slot_types`. The command does not run these checks, because a locale folder holds no such lists.

## Use it in CI

```yaml
- run: pip install uv
- run: uvx --prerelease=allow --from ovos-spec-tools ovos-spec-lint locale
```

---
[← Keyword intents and typed slots](intents.md) · [Home](index.md) · [Next →](api-reference.md)
