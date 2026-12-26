# Language matching
<!-- agent-hint
covers: how language tags are standardized, measured and matched
source: ovos_spec_tools/language.py, test/test_language.py
generated: no
verify: python3 docs/check_examples.py
see: message.md
-->

This page answers one question: a request names a language, so which of the available languages fits best? OVOS asks it for locale folders, voices and speech models.

The functions come from [linguatag](https://github.com/TigreGotico/linguatag), and `ovos_spec_tools.language` re-exports them. The linguatag pages [Matching](https://github.com/TigreGotico/linguatag/blob/dev/docs/matching.md) and [Likely subtags and default regions](https://github.com/TigreGotico/linguatag/blob/dev/docs/likely-subtags.md) describe the rules. [OVOS-INTENT-2 §2.2](https://github.com/OpenVoiceOS/architecture/blob/dev/intent-2.md) suggests a fallback to the nearest language and does not require it.

## Standardize a tag

```python
from ovos_spec_tools import standardize_lang

standardize_lang("en_us")    # 'en-US'
standardize_lang("tgl")      # 'tl'
```

Tagalog stays `tl`. It is not folded into Filipino (`fil`).

## Measure the distance

`lang_distance(desired, supported)` returns a number. `0` means the same language. A match is usable when the number is 10 or less (`DEFAULT_MAX_LANGUAGE_DISTANCE`).

```python
from ovos_spec_tools import lang_distance, lang_matches

lang_distance("en-US", "en_us")     # 0
lang_distance("pt", "pt-PT")        # 0
lang_matches("de-DE", "de-AT")      # True
lang_matches("en-US", "fr-FR")      # False
```

The order of the two tags is important: the first tag is the request.

## Default regions

A tag with no region takes a default region. For most languages this is the region that CLDR names. linguatag replaces it with the region where the language started, for some languages: `en` is `GB`, `pt` is `PT`, `ur` is `IN` and `yue` is `CN`. A bare `ar` is Modern Standard Arabic, with the world region `001`.

```python
from ovos_spec_tools import default_region, with_default_region

default_region("ar")           # '001'
with_default_region("en")      # 'en-GB'
```

## Pick the closest tag

`closest_lang(target, available)` returns the candidate with the smallest distance, as it is written in the list. It returns `None` when no candidate is near enough.

```python
from ovos_spec_tools import closest_lang

closest_lang("en-AU", ["pt-BR", "en-US", "de-DE"])   # 'en-US'
closest_lang("pt", ["pt-BR", "pt-PT"])               # 'pt-PT'
closest_lang("zz-ZZ", ["en-US", "pt-BR"])            # None
```

`max_distance` sets the limit, and `0` accepts only a tag at distance 0:

```python
closest_lang("en-AU", ["en-US"], max_distance=0)     # None
```

Because a bare `en` is `en-GB`, `closest_lang("en", ["en-US", "en-AU"])` gives `en-AU` and not `en-US` ([issue #247](https://github.com/OpenVoiceOS/ovos-spec-tools/issues/247)). Ask for `en-US` to get the American resource.

## Matches between language codes

A match does not stay inside one language code. Some pairs of codes are near in CLDR:

```python
closest_lang("yue-HK", ["zh-HK"])   # 'zh-HK'
closest_lang("arz", ["arb"])        # 'arb'
closest_lang("yue", ["zh-CN"])      # None
```

- A request for an Arabic variety in Arabic script can fall back to Modern Standard Arabic. The reverse does not happen.
- Cantonese does not reach Mandarin in Simplified script.

## Voice and model names

A string that is not a language tag is measured as its longest leading part that is a tag:

```python
lang_distance("en_GB-alan-low", "en-GB")       # 0
lang_distance("zh-HK-HiuMaanNeural", "zh-HK")  # 0
```

---
[← Dialog and prompts](dialog.md) · [Home](index.md) · [Next →](message.md)
