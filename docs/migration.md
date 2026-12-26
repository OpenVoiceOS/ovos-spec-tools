# Move from older OVOS helpers
<!-- agent-hint
covers: what to change when code moves from older OVOS helpers to ovos-spec-tools
source: ovos_spec_tools/language.py, ovos_spec_tools/session.py, ovos_spec_tools/messages.py, ovos_spec_tools/dialog.py, ovos_spec_tools/expansion.py
generated: no
verify: python3 docs/check_examples.py
see: index.md
-->

This page lists the differences that matter when you replace older helper code with `ovos-spec-tools`. `CHANGELOG.md` lists the changes of each version.

## Language tags

`standardize_lang(tag)` gives the standard BCP-47 form: `en-us` gives `en-US`, and `pt` stays `pt`.

`lang_distance` and `closest_lang` measure a tag with no region from its default region. This region is not always the region with the most speakers: `closest_lang("pt", ["pt-BR", "pt-PT"])` gives `pt-PT`, and `en` is `en-GB`. See [Language matching](language-matching.md).

## Sessions

- `Session` has no `extras` attribute. `Session.from_dict` drops unknown keys.
- `SessionManager` keeps the unknown keys of an inbound session and puts them back on the messages that it derives from that session. See [Bus messages](message.md#the-live-session).
- No specification defines a topic that pushes a session. `SessionManager` has no `handle_sync` method, and `SpecMessage` has no `SESSION_SYNC` member.

## Topics

Use `MIGRATION_MAP` and `NamespaceTranslator` and not your own table of legacy topics. See [Bus topics and the legacy bridge](bus-namespaces.md).

## Dialogs

`DialogRenderer` renders one named dialog. Make one object for each dialog name, and give the language on each `render` call. No class renders a full locale folder. For one render with no memory of the last phrase, use `render`. See [Dialog and prompts](dialog.md).

## Templates

`iter_expand` gives the samples of `expand`, one at a time. An engine that keeps only some samples does not have to build all of them. See [Sentence templates](templates.md#take-only-some-samples).

---
[← Spec traceability](spec-traceability.md) · [Home](index.md)
