# Spec traceability
<!-- agent-hint
covers: the specification section behind each public name
source: ovos_spec_tools/__init__.py, the specifications in OpenVoiceOS/architecture
generated: no
verify: python3 docs/check_examples.py
see: api-reference.md
-->

This page maps each name that `ovos_spec_tools` imports at the top level to the specification section that it follows. The specifications are in [OpenVoiceOS/architecture](https://github.com/OpenVoiceOS/architecture). A row with "none" in the Spec column is a tool of the library that no specification defines.

## Sentence templates

| Name | Spec | Section |
| :--- | :--- | :--- |
| `expand` | OVOS-INTENT-1 | §3, §4 |
| `iter_expand` | OVOS-INTENT-1 | §4 |
| `inline_keywords` | OVOS-INTENT-1 | §3.7 |
| `REGISTERED_TYPES` | OVOS-INTENT-1 | §5.6 |
| `MalformedTemplate` | OVOS-INTENT-1 | §3.6 |

## Locale resources

| Name | Spec | Section |
| :--- | :--- | :--- |
| `LocaleResources` | OVOS-INTENT-2 | §2, §4 |
| `find_lang_dir` | OVOS-INTENT-2 | §2.2 |
| `iter_locale_dirs` | OVOS-INTENT-2 | §2, §2.2 |
| `read_resource_file` | OVOS-INTENT-2 | §3 |
| `read_prompt_file` | OVOS-INTENT-2 | §4.4 |
| `keyword_form` | OVOS-INTENT-2 | §4.3 |
| `normalize_for_match` | OVOS-INTENT-2 | §4.3 |
| `utterance_contains` | OVOS-INTENT-2 | §4.3 |
| `strip_samples` | OVOS-INTENT-2 | §4.3 |
| `required_keywords_reject` | OVOS-INTENT-2 | §4.5 |
| `split_unspaced` | OVOS-INTENT-2 | §4.3 |
| `MalformedResource` | OVOS-INTENT-2 | §2, §4.3, §4.4, §4.5, §5 |

## Dialog and prompts

| Name | Spec | Section |
| :--- | :--- | :--- |
| `render` | OVOS-INTENT-2 | §4.2 |
| `DialogRenderer` | OVOS-INTENT-2 | §4.2 |
| `UnfilledSlot` | OVOS-INTENT-2 | §4.2 |
| `verify_slot_consistency` | OVOS-INTENT-1 | §5.5 |
| `render_prompt` | OVOS-INTENT-2 | §4.4 |
| `PromptRenderer` | OVOS-INTENT-2 | §4.4 |

## Language matching

| Name | Spec | Section |
| :--- | :--- | :--- |
| `standardize_lang` | OVOS-INTENT-2 | §2.2, not normative |
| `lang_distance` | OVOS-INTENT-2 | §2.2, not normative |
| `lang_matches` | OVOS-INTENT-2 | §2.2, not normative |
| `closest_lang` | OVOS-INTENT-2 | §2.2, not normative |
| `default_region` | none | |
| `with_default_region` | none | |
| `DEFAULT_MAX_LANGUAGE_DISTANCE` | none | |

## Bus messages

| Name | Spec | Section |
| :--- | :--- | :--- |
| `Message` | OVOS-MSG-1 | §2, §5, §6 |
| `MalformedMessage` | OVOS-MSG-1 | §6.1, §7 |
| `is_valid_type` | OVOS-MSG-1 | §2.1 |
| `DEFAULT_SESSION_ID` | OVOS-SESSION-1 | §3.1 |

## Sessions

| Name | Spec | Section |
| :--- | :--- | :--- |
| `Session` | OVOS-SESSION-1 | §2, §3 |
| `SESSION1_OWNED_FIELDS` | OVOS-SESSION-1 | §3 |
| `SESSION1_REGISTERED_FIELDS` | OVOS-SESSION-1 | §3 |
| `MalformedSession` | OVOS-SESSION-1 | §2.5 |
| `DEFAULT_CONVERSE_HANDLERS_CAP` | OVOS-CONVERSE-1 | §2.1 |

## Intent context

| Name | Spec | Section |
| :--- | :--- | :--- |
| `is_live` | OVOS-CONTEXT-1 | §2 |
| `prune` | OVOS-CONTEXT-1 | §4 |
| `decrement` | OVOS-CONTEXT-1 | §4 |
| `resolve_key` | OVOS-CONTEXT-1 | §3.1 |
| `normalize_declaration` | OVOS-CONTEXT-1 | §6 |
| `gate_satisfied` | OVOS-CONTEXT-1 | §6, §6.1 |
| `context_slot_candidates` | OVOS-CONTEXT-1 | §7 |
| `context_supplied_slots` | OVOS-CONTEXT-1 | §7 |
| `enforce_cap` | OVOS-CONTEXT-1 | §2 |

## Intents and typed slots

| Name | Spec | Section |
| :--- | :--- | :--- |
| `Intent` | OVOS-INTENT-3 | §4 |
| `IntentBuilder` | OVOS-INTENT-3 | §4 |
| `open_intent_envelope` | OVOS-INTENT-4 | §5 |
| `voc_match` | OVOS-INTENT-2 | §4.3 |
| `MalformedIntent` | OVOS-INTENT-3 | §4.2 |
| `validate_typed_slots` | OVOS-INTENT-1 | §5.6 |
| `drop_unregistered_typed_slots` | OVOS-INTENT-1 | §5.6 |
| `MalformedTypedSlots` | OVOS-INTENT-1 | §5.6 |

## Topics

| Name | Spec | Section |
| :--- | :--- | :--- |
| `SpecMessage` | the specifications that own each topic | [table](bus-namespaces.md#specmessage) |
| `MIGRATION_MAP` | none | |
| `SPEC_TO_LEGACY` | none | |
| `MIGRATION_PAYLOAD_TRANSFORMS` | none | |
| `migration_counterpart` | none | |
| `mirror_counterpart` | none | |
| `NamespaceTranslator` | none | |
| `is_intent_topic` | OVOS-MSG-1 | §2.1.1 |
| `canonical_intent_topic` | OVOS-MSG-1 | §2.1.1 |
| `legacy_intent_topic` | none | |
| `intent_topic_counterpart` | none | |
| `INTENT_FILE_SUFFIX` | none | |
| `NON_SKILL_NAMESPACES` | none | |
| `RESERVED_INTENT_NAMES` | OVOS-PIPELINE-1 | §7.3 |

## Linting and tools

| Name | Spec | Section |
| :--- | :--- | :--- |
| `lint_locale` | OVOS-INTENT-1, OVOS-INTENT-2 | INTENT-1 §3, INTENT-2 §2, §4 |
| `Finding` | none | |
| `declared_slots` | OVOS-INTENT-3 | §5 |
| `derive_required_slots` | none | |
| `validate_required_slots` | OVOS-INTENT-3, OVOS-INTENT-4 | INTENT-3 §5.3, INTENT-4 §6.3 |
| `lint_required_slots` | OVOS-INTENT-3, OVOS-INTENT-4 | INTENT-3 §5.3, INTENT-4 §6.3 |
| `declared_slot_types` | OVOS-INTENT-1 | §5.6 |
| `validate_slot_types` | OVOS-INTENT-4 | §6 |
| `lint_slot_types` | OVOS-INTENT-4 | §6 |
| `__version__` | none | |

---
[← API reference](api-reference.md) · [Home](index.md) · [Next →](migration.md)
