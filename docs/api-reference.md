# API reference
<!-- agent-hint
covers: each public name of ovos_spec_tools with its signature
source: ovos_spec_tools/__init__.py, ovos_spec_tools/*.py
generated: no
verify: python3 docs/check_examples.py
see: spec-traceability.md
-->

This page lists each name that `ovos_spec_tools` imports at the top level, and the `SessionManager` class of `ovos_spec_tools.session`. Each name in these tables can be imported like this:

```python
from ovos_spec_tools import expand, LocaleResources, render, closest_lang
```

The names that `__all__` omits (`MalformedIntent`, `iter_expand` and the intent context functions) are also importable by name.

The signatures omit type annotations. A default such as `DEFAULT_MAX_LANGUAGE_DISTANCE` is the constant of that name.

## Expansion

See [Sentence templates](templates.md).

| Name | Call | Does |
| :--- | :--- | :--- |
| `expand` | `expand(template, vocabularies=None, *, direction='input')` | returns the sample set as a list |
| `iter_expand` | `iter_expand(template, vocabularies=None, *, direction='input')` | yields the samples one at a time |
| `inline_keywords` | `inline_keywords(template, vocabularies=None, *, max_values=None)` | replaces `<name>` references only |
| `REGISTERED_TYPES` | `('number', 'duration', 'date', 'color', 'language', 'location', 'timezone')` | the slot types |
| `MalformedTemplate` | `class MalformedTemplate(ValueError)` | a template breaks the grammar |

## Locale resources

See [Locale resources](locale-resources.md).

| Name | Call | Does |
| :--- | :--- | :--- |
| `LocaleResources` | `LocaleResources(skill_locale, core_locale=None, user_locale=None, lang_resolver=None, max_language_distance=DEFAULT_MAX_LANGUAGE_DISTANCE, langs=None)` | loads the resources of one skill |
| `find_lang_dir` | `find_lang_dir(base_path, lang, lang_resolver=None, max_distance=DEFAULT_MAX_LANGUAGE_DISTANCE)` | finds the nearest language directory |
| `iter_locale_dirs` | `iter_locale_dirs(root, native_langs=None, max_distance=DEFAULT_MAX_LANGUAGE_DISTANCE)` | yields `(lang, path)` under `<root>/locale/` |
| `read_resource_file` | `read_resource_file(path)` | reads the lines of a line-based file, without comments |
| `read_prompt_file` | `read_prompt_file(path)` | reads a whole `.prompt` file |
| `keyword_form` | `keyword_form(template_line, vocabularies=None)` | gives one line as `(entity, aliases)` |
| `normalize_for_match` | `normalize_for_match(text, *, strip_diacritics=True, strip_punct=True)` | folds case, accents and punctuation |
| `utterance_contains` | `utterance_contains(utterance, samples, *, exact=False, strip_diacritics=True, strip_punct=True)` | tests if a sample occurs as whole words |
| `required_keywords_reject` | `required_keywords_reject(utterance, required_keywords, *, strip_diacritics=True, strip_punct=True)` | applies the `.required` rule |
| `strip_samples` | `strip_samples(utterance, samples)` | removes the samples from the utterance |
| `split_unspaced` | `split_unspaced(text)` | splits text of languages without spaces into characters |
| `MalformedResource` | `class MalformedResource(ValueError)` | a resource file breaks the format |

`LocaleResources` methods:

| Method | Call |
| :--- | :--- |
| `LocaleResources.find` | `find(base_name, extension, lang)` |
| `LocaleResources.load_intent` | `load_intent(base_name, lang)` |
| `LocaleResources.load_entity` | `load_entity(base_name, lang)` |
| `LocaleResources.load_vocabulary` | `load_vocabulary(base_name, lang)` |
| `LocaleResources.load_blacklist` | `load_blacklist(base_name, lang)` |
| `LocaleResources.load_required_keywords` | `load_required_keywords(base_name, lang)` |
| `LocaleResources.load_dialog` | `load_dialog(base_name, lang)` |
| `LocaleResources.load_prompt` | `load_prompt(base_name, lang)` |
| `LocaleResources.vocabularies` | `vocabularies(lang)` |
| `LocaleResources.entities` | `entities(lang)` |
| `LocaleResources.vocabulary_keywords` | `vocabulary_keywords(lang)` |
| `LocaleResources.entity_keywords` | `entity_keywords(lang)` |
| `LocaleResources.voc_list` | `voc_list(base_name, lang)` |
| `LocaleResources.voc_match` | `voc_match(utterance, base_name, lang, *, exact=False, strip_diacritics=True, strip_punct=True)` |
| `LocaleResources.remove_voc` | `remove_voc(utterance, base_name, lang)` |

## Dialog and prompts

See [Dialog and prompts](dialog.md).

| Name | Call | Does |
| :--- | :--- | :--- |
| `render` | `render(phrases, slots=None, vocabularies=None, rng=None)` | renders one phrase of a list |
| `verify_slot_consistency` | `verify_slot_consistency(phrases)` | checks that the phrases declare the same slots |
| `DialogRenderer` | `DialogRenderer(resources, name, rng=None, slots=None)` | renders one named dialog |
| `DialogRenderer.render` | `render(lang, slots=None)` | renders it in one language |
| `UnfilledSlot` | `class UnfilledSlot(ValueError)` | a slot has no value |
| `render_prompt` | `render_prompt(text, slots=None)` | fills the `{{name}}` slots of a prompt |
| `PromptRenderer` | `PromptRenderer(resources, name, slots=None)` | renders one named prompt |
| `PromptRenderer.render` | `render(lang, slots=None)` | renders it in one language |

## Language matching

These functions come from linguatag. See [Language matching](language-matching.md).

| Name | Call | Does |
| :--- | :--- | :--- |
| `standardize_lang` | `standardize_lang(tag, macro=False)` | gives the standard form of a tag |
| `lang_distance` | `lang_distance(desired, supported, lects=None)` | gives the distance between two tags |
| `lang_matches` | `lang_matches(a, b, max_distance=DEFAULT_MAX_LANGUAGE_DISTANCE)` | tests if two tags are near enough |
| `closest_lang` | `closest_lang(target, available, max_distance=DEFAULT_MAX_LANGUAGE_DISTANCE, lects=None, *, within_language=False)` | gives the nearest candidate, or `None` |
| `default_region` | `default_region(tag)` | gives the region of a tag, or its default region |
| `with_default_region` | `with_default_region(tag)` | gives the tag with its default region |
| `DEFAULT_MAX_LANGUAGE_DISTANCE` | `10` | the largest distance that is a match |

## Bus messages

See [Bus messages](message.md).

| Name | Call | Does |
| :--- | :--- | :--- |
| `Message` | `Message(msg_type, data=None, context=None)` | the message envelope |
| `Message.forward` | `forward(msg_type, data=None)` | same context, new topic |
| `Message.reply` | `reply(msg_type, data=None, context=None)` | swaps `source` and `destination` |
| `Message.response` | `response(data=None, context=None)` | a reply on `<topic>.response` |
| `Message.serialize` | `serialize()` | gives the JSON string |
| `Message.deserialize` | `deserialize(payload)` | reads a string, bytes or dictionary |
| `Message.as_dict` | `as_dict` | the envelope as a dictionary (property) |
| `is_valid_type` | `is_valid_type(msg_type)` | tests the topic syntax |
| `MalformedMessage` | `class MalformedMessage(ValueError, AssertionError)` | a message breaks the format |
| `DEFAULT_SESSION_ID` | `'default'` | the session of the device itself |

## Sessions

See [Sessions and intent context](sessions-and-context.md).

| Name | Call | Does |
| :--- | :--- | :--- |
| `Session` | `Session(session_id=None, lang=None, ...)` | the session carrier |
| `Session.from_dict` | `from_dict(payload)` | reads a dictionary |
| `Session.deserialize` | `deserialize(payload)` | reads a string, bytes or dictionary |
| `Session.to_dict` | `to_dict()` | gives the dictionary |
| `Session.serialize` | `serialize()` | gives the JSON string |
| `Session.propagate` | `propagate()` | gives an independent copy |
| `Session.materialize_default` | `materialize_default()` | gives a session with ID `"default"` |
| `Session.update_from` | `update_from(other)` | replaces the state with that of `other`, and keeps `session_id` |
| `Session.resolved_session_id` | `resolved_session_id()` | gives the ID, or `"default"` |
| `Session.is_default` | `is_default` | `True` for the default session (property) |
| `Session.active` | `active` | `True` when `active_handlers` is not empty (property) |
| `Session.add_active_handler` | `add_active_handler(skill_id, activated_at=None)` | records a skill as active |
| `Session.remove_active_handler` | `remove_active_handler(skill_id)` | removes it |
| `Session.add_converse_handler` | `add_converse_handler(skill_id, activated_at=None, cap=64)` | adds a skill to the converse list |
| `Session.remove_converse_handler` | `remove_converse_handler(skill_id)` | removes it |
| `Session.prune_converse_handlers` | `prune_converse_handlers(ttl, now=None)` | removes old entries |
| `Session.response_holder` | `response_holder(now=None)` | the skill with an open answer window |
| `Session.set_response_mode` | `set_response_mode(skill_id, expires_at)` | opens an answer window |
| `Session.clear_response_mode` | `clear_response_mode(skill_id=None)` | closes it |
| `MalformedSession` | `class MalformedSession(ValueError)` | a session value has the wrong shape |
| `SESSION1_OWNED_FIELDS` | `frozenset` | the field names that SESSION-1 owns, and `site_id` |
| `SESSION1_REGISTERED_FIELDS` | `frozenset` | all field names of `Session` |
| `DEFAULT_CONVERSE_HANDLERS_CAP` | `64` | the limit of the converse list |

`SessionManager` is in `ovos_spec_tools.session`:

| Method | Call |
| :--- | :--- |
| `SessionManager.fold_inbound` | `fold_inbound(message)` |
| `SessionManager.get` | `get(message=None)` |
| `SessionManager.bind` | `bind(message, session)` |
| `SessionManager.bound` | `bound(message)` |
| `SessionManager.update` | `update(sess)` |
| `SessionManager.get_default_session` | `get_default_session()` |
| `SessionManager.reset_default_session` | `reset_default_session()` |
| `SessionManager.stamp_derived` | `stamp_derived(message, source)` |
| `SessionManager.sync_message_session` | `sync_message_session(message)` |

## Intent context

See [Intent context](sessions-and-context.md#intent-context).

| Name | Call | Does |
| :--- | :--- | :--- |
| `is_live` | `is_live(entry, now=None)` | tests one entry |
| `resolve_key` | `resolve_key(key, scope, owner_id)` | gives the stored key |
| `normalize_declaration` | `normalize_declaration(entry)` | gives a declaration as `{key, scope}` |
| `gate_satisfied` | `gate_satisfied(intent_context, requires, excludes, owner_id, now=None)` | tests the context gate |
| `context_slot_candidates` | `context_slot_candidates(intent_context, slot_names, owner_id, now=None)` | offers values for slots |
| `context_supplied_slots` | `context_supplied_slots(intent_context, requires, slot_names, owner_id, filled_slots=None, now=None)` | fills slots after a match |
| `prune` | `prune(intent_context, now=None)` | removes dead entries |
| `decrement` | `decrement(intent_context, only_keys=None)` | lowers `turns_remaining` |
| `enforce_cap` | `enforce_cap(intent_context, max_entries=1024, now=None)` | limits the number of entries |

## Intents and typed slots

See [Keyword intents and typed slots](intents.md).

| Name | Call | Does |
| :--- | :--- | :--- |
| `Intent` | `Intent(name='', requires=None, at_least_one=None, optional=None, excludes=None)` | a keyword intent |
| `Intent.validate` | `validate()` | raises for a malformed intent |
| `Intent.to_keyword_payload` | `to_keyword_payload(skill_id=None, lang=None, samples=None)` | gives the registration payload |
| `IntentBuilder` | `IntentBuilder(intent_name)` | builds an `Intent` |
| `IntentBuilder.require` | `require(entity_type, attribute_name=None, optional=False)` | adds a vocabulary that must occur |
| `IntentBuilder.optionally` | `optionally(entity_type, attribute_name=None)` | adds a vocabulary that can occur |
| `IntentBuilder.one_of` | `one_of(*args)` | adds a group of which one must occur |
| `IntentBuilder.exclude` | `exclude(entity_type)` | adds a vocabulary that must not occur |
| `IntentBuilder.build` | `build()` | gives the `Intent` |
| `voc_match` | `voc_match(utterance, voc_name, lang, locale, *, exact=False, strip_diacritics=True, strip_punct=True)` | tests one `.voc` against an utterance |
| `open_intent_envelope` | `open_intent_envelope(message)` | reads an `Intent` from a registration message |
| `validate_typed_slots` | `validate_typed_slots(typed_slots)` | checks a `typed_slots` map |
| `drop_unregistered_typed_slots` | `drop_unregistered_typed_slots(typed_slots)` | removes unknown types and empty lists |
| `MalformedIntent` | `class MalformedIntent(ValueError)` | a keyword intent is malformed |
| `MalformedTypedSlots` | `class MalformedTypedSlots(ValueError)` | a `typed_slots` map is malformed |

## Topics

See [Bus topics and the legacy bridge](bus-namespaces.md).

| Name | Call | Does |
| :--- | :--- | :--- |
| `SpecMessage` | `class SpecMessage(str, Enum)` | the static `ovos.*` topics |
| `MIGRATION_MAP` | `dict` | legacy topic to `SpecMessage` |
| `SPEC_TO_LEGACY` | `dict` | the reverse map |
| `MIGRATION_PAYLOAD_TRANSFORMS` | `dict` | the payload functions of the reshaped pairs |
| `migration_counterpart` | `migration_counterpart(topic)` | gives the other name of a topic |
| `mirror_counterpart` | `mirror_counterpart(topic)` | the same, with intent topics |
| `NamespaceTranslator` | `NamespaceTranslator(modernize=True, emit_legacy=True, window=1.0)` | the rules of the bridge |
| `NamespaceTranslator.counterpart_topics` | `counterpart_topics(msg_type)` | the other topics to send |
| `NamespaceTranslator.translate_payload` | `translate_payload(from_topic, to_topic, data)` | reshapes a payload |
| `NamespaceTranslator.is_migrated` | `is_migrated(topic)` | tests the legacy map and `<skill_id>:stop` |
| `NamespaceTranslator.has_mirror` | `has_mirror(topic)` | tests the map and intent topics |
| `NamespaceTranslator.new_mirror_guard` | `new_mirror_guard(clock=None)` | gives a mirror test for one handler |
| `is_intent_topic` | `is_intent_topic(msg_type)` | tests for `<skill_id>:<intent_name>` |
| `canonical_intent_topic` | `canonical_intent_topic(msg_type)` | removes the `.intent` suffix |
| `legacy_intent_topic` | `legacy_intent_topic(msg_type)` | adds the `.intent` suffix |
| `intent_topic_counterpart` | `intent_topic_counterpart(msg_type)` | gives the other spelling, or `None` |
| `INTENT_FILE_SUFFIX` | `'.intent'` | the suffix |
| `NON_SKILL_NAMESPACES` | `frozenset` | first parts that are not a skill ID |
| `RESERVED_INTENT_NAMES` | `frozenset` | names that are not an intent |

## Linting

See [Linting](linting.md).

| Name | Call | Does |
| :--- | :--- | :--- |
| `lint_locale` | `lint_locale(path, spec_version=4)` | checks a locale folder |
| `Finding` | `Finding(severity, path, message, line=None)` | one finding |
| `declared_slots` | `declared_slots(templates)` | the slot names of the templates |
| `declared_slot_types` | `declared_slot_types(templates)` | the type of each typed slot |
| `derive_required_slots` | `derive_required_slots(templates)` | the slots that are in each sample |
| `validate_required_slots` | `validate_required_slots(required_slots, templates)` | raises for an undeclared slot |
| `lint_required_slots` | `lint_required_slots(path, required_slots, templates)` | the same, as findings |
| `validate_slot_types` | `validate_slot_types(slot_types, templates)` | raises for a wrong slot type |
| `lint_slot_types` | `lint_slot_types(path, slot_types, templates)` | the same, as findings |

The command `ovos-spec-lint <path> [--strict] [--spec-version {0,1,2,3,4}]` calls `lint_locale`.

## Package

| Name | Call | Does |
| :--- | :--- | :--- |
| `__version__` | `str` | the version of the installed package |

---
[← Linting](linting.md) · [Home](index.md) · [Next →](spec-traceability.md)
