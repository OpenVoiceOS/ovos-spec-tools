# 6. Linting
<!-- agent-hint
covers: how to check a locale folder with ovos-spec-lint
source: ovos_spec_tools/lint.py
generated: no
verify: python3 docs/check_page.py docs/linting.md
see: api-reference.md
-->

> **Spec coverage.** This chapter is the reference for the locale linter
> (`lint.py`). Every finding enforces a specific clause: template syntax from
> **OVOS-INTENT-1 §3.6**, naming/layout/empty-file/uniqueness from
> **OVOS-INTENT-2 §2/§4.3/§5**, slot-set consistency from **OVOS-INTENT-1 §5.5**
> (restated for `.intent` by **OVOS-INTENT-2 §4.1** / **OVOS-INTENT-3 §5.1**,
> and for `.dialog` by **OVOS-INTENT-2 §4.2**).
>
> Each message names the clause it failed, so a red lint points straight at
> the violated MUST.

`ovos-spec-lint` checks a skill's locale folder against both specs at once:
the **syntax** of every template (OVOS-INTENT-1) and the **naming and layout**
of every file (OVOS-INTENT-2). It reports *every* problem rather than
stopping at the first.

## The command

```bash
ovos-spec-lint path/to/locale
```

The argument may be a whole `locale/` directory (every language subdirectory is
checked) or a single `<lang>/` directory. The parent of that target is also
read as the skill's Python source, for the repeated-registration rule below.
Give `--skill-source` another path, or an empty one to switch that scan off.
Output is one line per finding:

```
locale/en-US/play.intent: error: single-branch group (button): ...
locale/en-US/old.rx: warning: .rx is a legacy file type, not an OVOS-INTENT-2 role
locale/english: warning: directory name 'english' is not a BCP-47 language tag

2 error(s), 1 warning(s)
```

The exit code is **non-zero when there are errors**, so the command drops
straight into a CI pipeline. With `--strict`, warnings fail the run too.

## What it checks

**Errors**: the file is wrong.

- a template that does not parse, any malformed form of
  [chapter 2](templates.md).
- an empty file (no templates after comments and blank lines).
- a file that is not valid UTF-8.
- a named slot inside a slot-free role (`.entity` / `.voc` / `.blacklist` /
  `.required`).

- templates within one **`.intent`** or **`.dialog`** declaring **different
  slot sets**. Every line of one definition MUST declare the same `{slots}` so
  the engine captures, or the caller fills, the same slots whichever line
  matched or was chosen (OVOS-INTENT-1 §5.5, OVOS-INTENT-2 §4.1/§4.2,
  OVOS-INTENT-3 §5.1).
- a base name outside the allowed charset (lowercase letters, digits,
  underscores).
- an `.entity` whose base name, which names a slot, begins with a digit.
- the same `(role, base name)` appearing twice in one language tree.
- a `<name>` reference to a vocabulary that does not exist.
- one resource registered twice on one method in the skill's Python source.
  See [Repeated registration](#repeated-registration).

**Warnings**: suspicious but not fatal.

- a resource file sitting outside any language directory.
- a language directory not named like a BCP-47 tag.

- a language directory with no resource files.
- a legacy file type (`.value`, `.list`, …), not one of the seven
  OVOS-INTENT-2 roles.
- an `.rx` regex resource. See [Regex resources](#regex-resources).
- an `.intent` file named like a second file of another intent (`_alt`,
  `_alias`, `_extra`, `_2` to `_9`). This is project lint policy, not a spec
  clause. See [File-name policy](#file-name-policy).
- a `.blacklist` with no matching `.intent` to suppress.
- a `.required` with no matching `.intent`. A `.required` pairs only with an
  `.intent` (OVOS-INTENT-2 §4.5). An `.entity` or a `{slot}` of the same base
  name gives it nothing to constrain.
- a sample of an `.intent` that has no slot and contains no keyword of the
  paired `.required`. The intent can never match that sample, so the linter
  reports each such sample with its line (OVOS-INTENT-2 §4.5). A sample with
  a slot is not reported, because a slot value can supply the keyword.
- a file name that is not lowercase.

A `.prompt` is checked too, but not as a template, it is plain text, so only
its naming and non-emptiness are checked, never template syntax.

### Slot-set consistency

OVOS-INTENT-1 §5.5 says every template of one definition MUST declare the
identical slot set, and a tool "MUST reject" one that does not. This is restated
normatively for each slot-bearing role: `.intent` by OVOS-INTENT-2 §4.1 and
OVOS-INTENT-3 §5.1 ("Every template in one intent MUST declare the same set of
named slots"), `.dialog` by OVOS-INTENT-2 §4.2.

So the linter treats a divergent slot set as an **error** for both. A
phrasing that genuinely needs a different slot, such as:

```
(play|put on) {query}
(play|put on) {query} (on|using) {engine}
```

is **two** intents, not one: §5.5 says "place them in separate files and handle
them individually". (The two-line block above appears as a *worked example* in
OVOS-INTENT-3 §5.3, but that example is illustrative and itself violates the
§5.5 MUST it does not restate. The normative rule governs.)

## Targeting an older spec version

A skill may need to run on a device that has not been updated. `--spec-version`
flags any feature **newer than a target version**, so you learn before
shipping that a skill will not work there:

| Version | Adds |
|---------|------|
| `0` | the legacy, undocumented Mycroft/OVOS de-facto behaviour |
| `1` | the formalized specs, and the `.blacklist` role |
| `2` | `<name>` inline vocabulary references |
| `3` | the `.prompt` role |
| `4` | the `.required` role *(the default)* |

```bash
ovos-spec-lint my-skill/locale --spec-version 1
```

With `--spec-version 1`, a template using `<name>` is an **error**. A
version-1 runtime cannot expand it.

With `--spec-version 3`, a `.required` file is a **warning**. With
`--spec-version 2`, a `.prompt` file is a warning too, and with
`--spec-version 0` a `.blacklist` file also. An older runtime ignores a role
it does not know, so that resource has no effect there. The default, `4`,
flags nothing extra.

## Using it as a library

The CLI is a thin wrapper over `lint_locale`, which returns the findings so a
tool can process them:

```python
from ovos_spec_tools import lint_locale

findings = lint_locale("my-skill/locale")
for finding in findings:
    print(finding.severity, finding.path, finding.message)

errors = [f for f in findings if f.severity == "error"]
```

Each `Finding` has `.severity` (`"error"` or `"warning"`), `.path`, and
`.message`.

## In CI

Add a step that lints the locale folder of any skill you maintain:

```yaml
- run: pip install ovos-spec-tools
- run: ovos-spec-lint locale
```

A malformed template fails the build instead of failing a user's device. The
exit code is non-zero for an error only. A warning fails the run only with
`--strict`.

## Repeated registration

OVOS-INTENT-3 §8 requires "at most one registration per method per intent".
The linter reads the skill's Python with `ast` and imports nothing. It reports
an error when one method carries the same resource name in two
`@intent_handler` decorators:

```python
@intent_handler("create_alarm.intent")
@intent_handler("create_alarm.intent")
def handle_create_alarm(self, message): ...
```

```
skill.py: error: handle_create_alarm() registers 'create_alarm.intent' 2
times (OVOS-INTENT-3 §8: at most one registration per method per intent)
```

Two decorators with different resource names are two intents on one handler.
A handler that calls another handler is a second method. The specification
allows both, and the linter reports neither. The walk skips a directory named
`test`, `tests`, `site-packages`, `build` or `dist`, and a virtual
environment (`.venv`, `venv`, `env`, `.env`, `virtualenv`, `.direnv`). A file
that does not parse gives one warning.

## Regex resources

A `.rx` file is a warning. OVOS-INTENT-3 §4.4 states that "defining an intent
with regular expressions is **recommended against**", and OVOS-INTENT-2
defines no regex resource role. The slot that the regex captures belongs in an
`.intent` template.

```
locale/en-US/location.rx: warning: regex resources are deprecated:
OVOS-INTENT-3 §4.4 recommends against defining an intent with regular
expressions; model the slot in an .intent file
```

## File-name policy

An `.intent` file whose base name ends in `_alt`, `_alias`, `_extra` or `_2`
to `_9` gets a warning. This is project lint policy, not a spec clause. Under
OVOS-INTENT-2 §4.1 the base name is the intent name, so
`create_alarm_alt.intent` is a conformant second intent. The policy keeps the
phrasings of one intent in one file.

```
locale/en-US/create_alarm_alt.intent: warning: create_alarm_alt.intent looks
like a second file for the intent 'create_alarm': fold its templates into
create_alarm.intent. This is project lint policy, not a spec clause
```

The suffix list is closed. `set_alarm_recurring` is a distinct intent and
gets no finding.

## Next

[API reference](api-reference.md), every public name at a glance.

---
[← Keyword intents](intents.md) · [Home](index.md) · [Next →](api-reference.md)
