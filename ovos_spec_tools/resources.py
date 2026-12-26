"""The OVOS-INTENT-2 loader of locale resource files.

It finds the resource files of a skill, reads them with the common reader
(§3), and loads each of the seven roles in its format (§4). ``.intent`` and
``.dialog`` hold slots. ``.entity``, ``.voc``, ``.blacklist`` and ``.required``
(§4.5) are slot-free. ``.prompt`` is one whole-file text (§4.4).

The caller gives the user-override path (§2.1), and gives the language on each
query, so one :class:`LocaleResources` serves every language of a skill.
"""
from __future__ import annotations

import logging
import re
import string
import unicodedata
from functools import lru_cache

from pathlib import Path
from typing import (Callable, Dict, Iterator, List, Optional, Sequence, Set,
                    Tuple, Union)

from ovos_spec_tools.expansion import (expand, bare_pipe_reason,
                                       BARE_PIPE_ROLES)
from ovos_spec_tools.language import (
    DEFAULT_MAX_LANGUAGE_DISTANCE,
    closest_lang,
    standardize_lang,
)

__all__ = [
    "LocaleResources",
    "MalformedResource",
    "find_lang_dir",
    "iter_locale_dirs",
    "keyword_form",
    "normalize_for_match",
    "read_resource_file",
    "read_prompt_file",
    "required_keywords_reject",
    "split_unspaced",
    "strip_samples",
    "utterance_contains",
    "SLOT_BEARING_ROLES",
    "SLOT_FREE_ROLES",
    "PROMPT_ROLE",
]

_log = logging.getLogger(__name__)

# OVOS-INTENT-2 §1: the resource roles, by file extension.
SLOT_BEARING_ROLES = (".intent", ".dialog")
SLOT_FREE_ROLES = (".entity", ".voc", ".blacklist", ".required")
PROMPT_ROLE = ".prompt"

# A resolver maps a requested language and the available language tags to the
# best one, or None — the signature of `ovos_spec_tools.language.closest_lang`.
LanguageResolver = Callable[[str, Sequence[str], int], Optional[str]]


class MalformedResource(ValueError):
    """A resource file or skill layout that violates OVOS-INTENT-2.

    Raised for an empty resource file (§5), a duplicate ``(role, base name)``
    within one language tree (§2), and a named slot in a slot-free role (§4.3).
    """


def read_resource_file(path: Path) -> List[str]:
    """The template lines of one file, read with the OVOS-INTENT-2 §3 common reader.

    The file is UTF-8, and a byte-order mark is discarded. ``LF`` and ``CRLF``
    are accepted. Each line is stripped. A blank line and a line that starts
    with ``#`` are dropped. A file with no template line gives ``[]``.
    """
    text = path.read_text(encoding="utf-8-sig")  # utf-8-sig discards a BOM
    templates: List[str] = []
    for raw_line in text.splitlines():  # splitlines() accepts LF and CRLF
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        templates.append(line)
    return templates


def read_resource_file_numbered(path: Path) -> List[Tuple[int, str]]:
    """The §3 reader, as ``(line number, template)`` pairs.

    The number is the 1-based line in the file, for a ``file:line`` diagnostic.
    """
    text = path.read_text(encoding="utf-8-sig")  # utf-8-sig discards a BOM
    numbered: List[Tuple[int, str]] = []
    for number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        numbered.append((number, line))
    return numbered


def iter_locale_dirs(root: Path,
                     native_langs: Optional[Sequence[str]] = None,
                     max_distance: int = DEFAULT_MAX_LANGUAGE_DISTANCE
                     ) -> Iterator[Tuple[str, Path]]:
    """Yield ``(lang, path)`` for each ``<root>/locale/<lang>/`` directory, in sorted order (OVOS-INTENT-2 §2, §5 step 1).

    ``lang`` is the directory name after :func:`standardize_lang`. A name that
    is not a language tag is skipped. With ``native_langs``, a directory is
    yielded only when :func:`closest_lang` finds one of them within
    ``max_distance`` (§2.2).
    """
    root = Path(root)
    locales_root = root / "locale"
    if not locales_root.is_dir():
        return
    natives_norm = ([standardize_lang(lang) for lang in native_langs]
                    if native_langs is not None else None)
    for entry in sorted(locales_root.iterdir()):
        if not entry.is_dir():
            continue
        try:
            lang_norm = standardize_lang(entry.name)
        except Exception:
            continue
        if natives_norm is not None:
            if closest_lang(lang_norm, natives_norm,
                            max_distance=max_distance) is None:
                continue
        yield lang_norm, entry


def find_lang_dir(base_path: Union[str, Path], lang: str,
                  lang_resolver: Optional["LanguageResolver"] = None,
                  max_distance: int = DEFAULT_MAX_LANGUAGE_DISTANCE
                  ) -> Optional[Path]:
    """The ``<base_path>/<lang>/`` directory that best matches ``lang``, or ``None``.

    An exact match after :func:`standardize_lang` wins, so ``eu-ES`` is kept
    when an ``eu`` tree is also present. Otherwise the resolver (default
    :func:`closest_lang`) picks the closest directory within ``max_distance``
    (OVOS-INTENT-2 §2.2).
    """
    base = Path(base_path)
    if not base.is_dir():
        return None
    names = [c.name for c in base.iterdir() if c.is_dir()]
    if lang_resolver is None:
        target = standardize_lang(lang)
        for name in names:
            if standardize_lang(name) == target:
                return base / name
    resolver = lang_resolver if lang_resolver is not None else closest_lang
    match = resolver(lang, names, max_distance)
    if match is None:
        return None
    # The resolver can return a normalized tag. Return the directory with the
    # name it has on disk.
    for name in names:
        if standardize_lang(name) == standardize_lang(match):
            return base / name
    return None


def keyword_form(template_line: str,
                 vocabularies: Optional[Dict[str, List[str]]] = None
                 ) -> Tuple[str, List[str]]:
    """One slot-free template line as ``(entity, aliases)``.

    The line is expanded, lowercased, deduplicated and sorted. The first item
    is the entity and the others are its aliases: ``(hi|hello|hey)`` gives
    ``("hello", ["hey", "hi"])``. The spec has no canonical member
    (OVOS-INTENT-1 §4). The sort makes the choice deterministic.

    An empty line, and a line that does not expand, give ``("", [])``. Only
    the keyword iterators use this lenient form. The loaders raise.
    """
    if not template_line.strip():
        return "", []
    try:
        samples = expand(template_line, vocabularies)
    except Exception:
        # Lenient by design: see the docstring.
        return "", []
    options = sorted({s.lower() for s in samples})
    if not options:
        return "", []
    return options[0], options[1:]


# Marks INSIDE one word. They are deleted and the word stays whole
# (OVOS-INTENT-2 §4.3; architecture, T-7149): the apostrophes (`don't`), the
# interpuncts (Catalan `pàl·lid`) and the Hebrew geresh marks. The `Pc`
# connectors and the `Pd` dashes are deleted by category in `_punctuation_fold`.
_INTRA_WORD_MARKS = frozenset(
    "\u055a"   # ՚ Armenian apostrophe
    "\u05f3"   # ׳ Hebrew geresh
    "\u05f4"   # ״ Hebrew gershayim
    "\u0387"   # · Greek ano teleia, which NFD-decomposes to U+00B7
    "\u0027"   # ' apostrophe
    "\u2019"   # ’ right single quotation mark, the typographic apostrophe
    "\u02bc"   # ʼ modifier letter apostrophe
    "\u00b7"   # · middle dot
    "\u2027"   # ‧ hyphenation point
)


@lru_cache(maxsize=None)
def _punctuation_fold(char: str) -> Optional[str]:
    """How *char* folds: ``None`` to delete it, ``" "`` to separate words, else the character.

    OVOS-INTENT-2 §4.3 and OVOS-INTENT-3 §4.1 define occurrence over whole
    words, so a dropped mark must not join two words (architecture, T-7149).
    A mark between words becomes a space. A mark inside one word is deleted:
    :data:`_INTRA_WORD_MARKS`, the ``Pc`` connectors and the ``Pd`` dashes, so
    that ``x-ray`` matches ``xray``. U+2212 MINUS SIGN is ``Sm`` and is kept.

    Punctuation is every Unicode ``P*`` category and
    :data:`string.punctuation`, which adds the ASCII symbols that Unicode
    files under ``S*``. Combining marks (``M*``) and format characters
    (``Cf``, such as the U+200C zero-width non-joiner of Persian) are kept.
    """
    if char in _INTRA_WORD_MARKS:
        return None
    category = unicodedata.category(char)
    if category in ("Pc", "Pd"):
        return None
    if category.startswith("P") or char in string.punctuation:
        return " "
    return char


def normalize_for_match(text: str, *,
                        strip_diacritics: bool = True,
                        strip_punct: bool = True) -> str:
    """``text`` lowercased and stripped, for :func:`utterance_contains` and :func:`strip_samples`.

    - ``strip_diacritics`` drops combining marks after NFD: ``"olá"`` gives ``"ola"``.
    - ``strip_punct`` folds punctuation with :func:`_punctuation_fold` and
      collapses whitespace: ``yes,please`` gives ``yes please`` and ``don't``
      gives ``dont`` (OVOS-INTENT-2 §4.3).

    A ``{...}`` span is kept verbatim: the slot name charset (OVOS-INTENT-1
    §3.4) includes ``_``, which is punctuation. Set a flag to ``False`` for a
    language where the distinction has meaning, such as French ``ou`` / ``où``.
    """
    text = text.strip().lower()
    if strip_diacritics and not text.isascii():
        parts = re.split(r"(\{[^{}]*\})", text)
        text = "".join(
            part if part.startswith("{") and part.endswith("}") else
            "".join(
                c for c in unicodedata.normalize("NFD", part)
                if not unicodedata.combining(c)
            )
            for part in parts
        )
    if strip_punct:
        parts = re.split(r"(\{[^{}]*\})", text)
        text = "".join(
            part if part.startswith("{") and part.endswith("}") else
            # §4.3 counts words: collapse the spaces that the separators
            # left. Per part, because a {...} span keeps its interior.
            re.sub(r"\s+", " ",
                   "".join(folded for c in part
                           if (folded := _punctuation_fold(c)) is not None))
            for part in parts
        )
        text = text.strip()
    return text


#: One character of Han, Hiragana, Katakana, Thai, Lao, Khmer or Myanmar:
#: the scripts that do not separate words with spaces (OVOS-INTENT-2 §4.3).
_UNSPACED_CHAR = re.compile(
    "([\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u19e0-\u19ff"
    "\u2e80-\u2fdf\u3005\u3007\u3021-\u3029\u3038-\u303b"
    "\u3041-\u30ff\u31f0-\u31ff\u3400-\u4dbf\u4e00-\u9fff"
    "\uf900-\ufaff\uff66-\uff9f\U00020000-\U000323af])")


def split_unspaced(text: str) -> str:
    """``text`` with each character of an unspaced script as its own word, single-spaced.

    OVOS-INTENT-2 §4.3 counts whole words, and Han, Hiragana, Katakana, Thai,
    Lao, Khmer and Myanmar write no spaces: ``"在WordNet中"`` gives
    ``"在 WordNet 中"``. Text with no such character is returned unchanged.
    """
    if not _UNSPACED_CHAR.search(text):
        return text
    return " ".join(_UNSPACED_CHAR.sub(r" \1 ", text).split())


def utterance_contains(utterance: str, samples: Sequence[str],
                       *,
                       exact: bool = False,
                       strip_diacritics: bool = True,
                       strip_punct: bool = True) -> bool:
    """True when ``utterance`` matches a sample, after :func:`normalize_for_match` on both sides.

    The default is the OVOS-INTENT-2 §4.3 occurrence rule: the words of a
    sample appear as a contiguous sequence of whole words, so ``yes`` matches
    ``"yes, please"`` and not ``"yesterday"``. ``exact=True`` requires
    equality. An empty utterance or sample set gives False.
    """
    if not utterance or not samples:
        return False
    def norm(value: str) -> str:
        return normalize_for_match(
            value,
            strip_diacritics=strip_diacritics,
            strip_punct=strip_punct,
        )
    utt = norm(utterance)
    norm_samples = [norm(s) for s in samples]
    if exact:
        return any(s and s == utt for s in norm_samples)
    utt = split_unspaced(utt)
    norm_samples = [split_unspaced(s) for s in norm_samples]
    # `(?<!\w)...(?!\w)` is whole-word like `\b...\b` but also matches
    # samples that begin or end in non-word characters (e.g. ``c++``).
    return any(
        s and re.search(
            r"(?<!\w)" + re.escape(s) + r"(?!\w)", utt) is not None
        for s in norm_samples
    )


def required_keywords_reject(utterance: str,
                             required_keywords: Sequence[str],
                             *,
                             strip_diacritics: bool = True,
                             strip_punct: bool = True) -> bool:
    """True when ``required_keywords`` suppresses its intent for ``utterance`` (OVOS-INTENT-2 §4.5).

    The intent is rejected when no keyword occurs in the utterance, by the
    §4.3 occurrence rule. An empty set never rejects (OVOS-INTENT-4 §6.1).
    """
    if not required_keywords:
        return False
    return not utterance_contains(utterance, required_keywords,
                                  strip_diacritics=strip_diacritics,
                                  strip_punct=strip_punct)


def strip_samples(utterance: str, samples: Sequence[str]) -> str:
    """``utterance`` without the whole-word occurrences of any sample (OVOS-INTENT-2 §4.3).

    Samples are removed longest first, without regard to case. The spaces
    that a removal leaves are not collapsed.
    """
    for s in sorted({s for s in samples if s and s.strip()},
                    key=len, reverse=True):
        # `(?<!\w)...(?!\w)` rather than `\b...\b` so samples ending in
        # non-word characters (``c++``, ``yes!``) still strip cleanly.
        utterance = re.sub(
            r"(?<!\w)" + re.escape(s) + r"(?!\w)",
            "", utterance, flags=re.IGNORECASE)
    return utterance


def read_prompt_file(path: Path) -> str:
    """The whole text of a ``.prompt`` (OVOS-INTENT-2 §3, §4.4).

    No line is stripped or dropped: every character is part of the prompt
    (§4.4). A byte-order mark is discarded (§3).
    """
    return path.read_text(encoding="utf-8-sig")  # utf-8-sig discards a BOM (§3)


class LocaleResources:
    """Loads the OVOS-INTENT-2 resource files of one skill, in any language.

    A resource is found by the §2.1 precedence: user overrides, then skill
    resources, then core resources. Each source is searched in its ``<lang>/``
    directory and below.

    Skill and core trees are read once, at construction, and stay in memory:
    make a new instance after the installed resources change. The user tree
    is read on each call. With ``langs``, only the directories that those
    tags resolve to are read, and a request outside them raises
    :class:`LookupError`.

    When ``lang`` has no directory, the nearest language is used
    (OVOS-INTENT-2 §2.2, non-normative).
    """

    def __init__(self, skill_locale: str,
                 core_locale: Optional[str] = None,
                 user_locale: Optional[str] = None,
                 lang_resolver: Optional[LanguageResolver] = None,
                 max_language_distance: int = DEFAULT_MAX_LANGUAGE_DISTANCE,
                 langs: Optional[Sequence[str]] = None):
        """
        Args:
            skill_locale: the ``locale/`` directory of the skill.
            core_locale: the ``locale/`` directory of the assistant core.
            user_locale: the user-override ``locale/`` directory (§2.1).
            lang_resolver: ``(target, available, max_distance) -> best | None``.
                The default is :func:`ovos_spec_tools.language.closest_lang`.
            max_language_distance: the fallback accepts a language whose
                distance is below this (§2.2). ``0`` disables the fallback.
            langs: the languages to read. ``None`` reads every language.
        """
        if isinstance(langs, str):
            raise TypeError(f"langs must be a list of tags, not {langs!r}")
        self._user_source = Path(user_locale) if user_locale is not None else None
        # Highest static precedence first (§2.1): skill, core.
        self._static_sources: List[Path] = [
            Path(p) for p in (skill_locale, core_locale) if p is not None
        ]
        # Retained for the source-ordered keyword iterators: user, skill, core.
        self._sources: List[Path] = ([self._user_source]
                                     if self._user_source is not None else [])
        self._sources.extend(self._static_sources)
        self._uses_default_lang_resolver = lang_resolver is None
        self._lang_resolver: LanguageResolver = (
            lang_resolver if lang_resolver is not None else closest_lang)
        self.max_language_distance = max_language_distance

        # source -> original language directory name ->
        # (base name, extension) -> every matching path. Multiple paths are
        # retained so the duplicate-resource error remains local to access.
        self._static_index: Dict[
            Path, Dict[str, Dict[Tuple[str, str], Tuple[Path, ...]]]
        ] = {}
        self._static_lines: Dict[Path, Tuple[str, ...]] = {}
        self._static_prompts: Dict[Path, str] = {}
        #: read failures from the snapshot, deferred to first access
        self._static_errors: Dict[Path, Exception] = {}
        self._static_language_cache: Dict[
            Tuple[Path, str], Optional[str]
        ] = {}
        self._expanded_resources: Dict[
            Tuple[str, str, str], Tuple[str, ...]
        ] = {}
        #: languages already expanded by :meth:`_preload_expanded_resources`
        self._preloaded_languages: Set[str] = set()
        self._langs: Optional[Tuple[str, ...]] = (
            tuple(langs) if langs is not None else None)
        #: source -> every language directory name, snapshotted or not
        self._static_lang_names: Dict[Path, Tuple[str, ...]] = {}
        for source in self._static_sources:
            entries = source.iterdir() if source.is_dir() else ()
            self._static_lang_names[source] = tuple(
                sorted(d.name for d in entries if d.is_dir()))
        #: the ``langs`` tags plus every directory name they resolve to
        self._snapshot_langs: Tuple[str, ...] = ()
        wanted: Optional[Set[str]] = None
        if self._langs is not None:
            # A load resolves one source's directory name against the other
            # sources, so resolve the resolved names too until none is new.
            tags = set(self._langs)
            while True:
                wanted = {self._resolve_lang(tag, names) for tag in tags
                          for names in self._static_lang_names.values()}
                wanted.discard(None)
                if wanted <= tags:
                    break
                tags |= wanted
            self._snapshot_langs = tuple(sorted(tags))
        self._snapshot_static_sources(wanted)

    def _snapshot_static_sources(self, wanted: Optional[Set[str]]) -> None:
        """Read and index the installed skill and core resource files. The live user tree is not read."""
        line_roles = set(SLOT_BEARING_ROLES + SLOT_FREE_ROLES)
        lines_by_target: Dict[Path, Tuple[str, ...]] = {}
        prompts_by_target: Dict[Path, str] = {}
        for source in self._static_sources:
            language_index: Dict[
                str, Dict[Tuple[str, str], Tuple[Path, ...]]
            ] = {}
            indexes_by_target: Dict[
                Path, Dict[Tuple[str, str], Tuple[Path, ...]]
            ] = {}
            if source.is_dir():
                for name in self._static_lang_names[source]:
                    if wanted is not None and name not in wanted:
                        continue
                    lang_dir = source / name
                    lang_target = lang_dir.resolve()
                    if lang_target in indexes_by_target:
                        language_index[lang_dir.name] = indexes_by_target[
                            lang_target
                        ]
                        continue
                    mutable: Dict[Tuple[str, str], List[Path]] = {}
                    for path in sorted(lang_target.rglob("*")):
                        if not path.is_file():
                            continue
                        key = (path.stem, path.suffix)
                        mutable.setdefault(key, []).append(path)
                        # A read failure must not fail construction: the
                        # file can be in a language that nobody asks for. The
                        # accessor raises it.
                        if path.suffix in line_roles:
                            target = path.resolve()
                            if target not in lines_by_target:
                                try:
                                    lines_by_target[target] = tuple(
                                        read_resource_file(path)
                                    )
                                except Exception as error:
                                    self._static_errors[path] = error
                                    continue
                            self._static_lines[path] = lines_by_target[target]
                        elif path.suffix == PROMPT_ROLE:
                            target = path.resolve()
                            if target not in prompts_by_target:
                                try:
                                    prompts_by_target[target] = read_prompt_file(path)
                                except Exception as error:
                                    self._static_errors[path] = error
                                    continue
                            self._static_prompts[path] = prompts_by_target[target]
                    resource_index = {
                        key: tuple(paths) for key, paths in mutable.items()
                    }
                    indexes_by_target[lang_target] = resource_index
                    language_index[lang_dir.name] = resource_index
            self._static_index[source] = language_index

    def _preload_expanded_resources(self, lang: str) -> None:
        """Expand the installed resources of one language, on its first use.

        Only the requested language is expanded, because a tree holds every
        language of its package. A malformed resource does not raise here: the
        access that needs it raises.
        """
        expanded_roles = {".intent", *SLOT_FREE_ROLES}
        requests = set()
        for source in self._static_sources:
            lang_name = self._static_lang_name(source, lang)
            if lang_name is None:
                continue
            for base_name, extension in self._static_index[source][lang_name]:
                if extension in expanded_roles:
                    requests.add((base_name, extension, lang_name))
        for base_name, extension, lang_name in sorted(requests):
            try:
                self._load_expanded(base_name, extension, lang_name)
            except (FileNotFoundError, ValueError):
                continue

    def _static_lang_name(self, source: Path, lang: str) -> Optional[str]:
        """Resolve a requested language against one immutable source index."""
        cache_key = (source, lang)
        if cache_key in self._static_language_cache:
            return self._static_language_cache[cache_key]
        resolved = self._resolve_lang(lang, self._static_lang_names[source])
        if self._langs is not None:
            if resolved is None:
                target = standardize_lang(lang)
                outside = (all(standardize_lang(name) != target
                               for name in self._snapshot_langs)
                           and self._resolve_lang(lang, self._snapshot_langs)
                           is None)
            else:
                outside = resolved not in self._static_index[source]
            if outside:
                raise LookupError(
                    f"language {lang!r} is outside this LocaleResources "
                    f"snapshot, built with langs={list(self._langs)}")
        self._static_language_cache[cache_key] = resolved
        return resolved

    def _resolve_lang(self, lang: str, names: Sequence[str]) -> Optional[str]:
        """Resolve ``lang`` against available language names (§2.2)."""
        resolved = None
        if self._uses_default_lang_resolver:
            target = standardize_lang(lang)
            for name in names:
                if standardize_lang(name) == target:
                    resolved = name
                    break
        if resolved is None:
            match = self._lang_resolver(
                lang, names, self.max_language_distance
            )
            if match is not None:
                if match in names:
                    resolved = match
                else:
                    match = standardize_lang(match)
                    for name in names:
                        if standardize_lang(name) == match:
                            resolved = name
                            break
        return resolved

    def _static_paths(self, source: Path, base_name: str, extension: str,
                      lang: str) -> Tuple[Path, ...]:
        """Return snapshotted paths for one resource lookup."""
        lang_name = self._static_lang_name(source, lang)
        if lang_name is None:
            return ()
        return self._static_index[source][lang_name].get(
            (base_name, extension), ()
        )

    def _iter_source_paths(self, source: Path, extension: str,
                           lang: str) -> Iterator[Path]:
        """Yield role paths from a live user source or a static snapshot."""
        if self._user_source is not None and source == self._user_source:
            lang_dir = self._lang_dir(source, lang)
            if lang_dir is not None:
                yield from (path for path in sorted(lang_dir.rglob(
                    f"*{extension}")) if path.is_file())
            return
        lang_name = self._static_lang_name(source, lang)
        if lang_name is None:
            return
        resources = self._static_index[source][lang_name]
        for (_, resource_extension), paths in resources.items():
            if resource_extension == extension:
                yield from paths

    def _resource_lines(self, path: Path) -> Tuple[str, ...]:
        """Return cached static lines or freshly read user-override lines."""
        if path in self._static_lines:
            return self._static_lines[path]
        if path in self._static_errors:
            raise self._static_errors[path]
        return tuple(read_resource_file(path))

    def _prompt_text(self, path: Path) -> str:
        """Return cached static prompt text or a live user override."""
        if path in self._static_prompts:
            return self._static_prompts[path]
        if path in self._static_errors:
            raise self._static_errors[path]
        return read_prompt_file(path)

    def _lang_dir(self, source: Path, lang: str) -> Optional[Path]:
        """The ``<lang>/`` directory for ``lang`` under one source, by the language resolver (§2.2)."""
        resolver = (None if self._uses_default_lang_resolver
                    else self._lang_resolver)
        return find_lang_dir(source, lang,
                             lang_resolver=resolver,
                             max_distance=self.max_language_distance)

    def find(self, base_name: str, extension: str,
             lang: str) -> Optional[Path]:
        """The path of ``<base_name><extension>`` in ``lang``, or ``None``.

        The first match in the §2.1 precedence wins: the live user tree, then
        the skill and core snapshots. Raises :class:`MalformedResource` when
        one language tree holds the name twice (OVOS-INTENT-2 §2).
        """
        filename = base_name + extension
        if self._user_source is not None:
            lang_dir = self._lang_dir(self._user_source, lang)
            matches = (sorted(p for p in lang_dir.rglob(filename)
                              if p.is_file()) if lang_dir is not None else [])
            if len(matches) > 1:
                raise MalformedResource(
                    f"duplicate resource {filename!r} within {lang_dir} — "
                    f"a (role, base name) must be unique per language tree")
            if matches:
                return matches[0]
        for source in self._static_sources:
            matches = self._static_paths(source, base_name, extension, lang)
            if len(matches) > 1:
                lang_name = self._static_lang_name(source, lang)
                raise MalformedResource(
                    f"duplicate resource {filename!r} within "
                    f"{source / (lang_name or lang)} — a (role, base name) "
                    "must be "
                    "unique per language tree")
            if matches:
                return matches[0]
        return None

    def vocabularies(self, lang: str) -> Dict[str, List[str]]:
        """Every ``.voc`` for ``lang`` as ``{name: templates}``, for ``<name>`` references during expansion."""
        vocs: Dict[str, List[str]] = {}
        # Lowest precedence first, so a higher-precedence file overrides.
        for source in reversed(self._sources):
            for path in self._iter_source_paths(source, ".voc", lang):
                vocs[path.stem] = list(self._resource_lines(path))
        return vocs

    def entities(self, lang: str) -> Dict[str, List[str]]:
        """Every ``.entity`` for ``lang`` as ``{name: expanded values}``."""
        names = set()
        for source in self._sources:
            for path in self._iter_source_paths(source, ".entity", lang):
                names.add(path.stem)
        return {name: self.load_entity(name, lang) for name in sorted(names)}

    def _keywords_for(self, extension: str, lang: str
                      ) -> Iterator[Tuple[str, str, List[str]]]:
        """Yield ``(resource_name, entity, aliases)`` for each template line of one slot-free role, by :func:`keyword_form`."""
        vocabularies = self.vocabularies(lang)
        for source in self._sources:
            for path in self._iter_source_paths(source, extension, lang):
                for template in self._resource_lines(path):
                    entity, aliases = keyword_form(template, vocabularies)
                    if entity:
                        yield path.stem, entity, aliases

    def vocabulary_keywords(self, lang: str
                            ) -> Iterator[Tuple[str, str, List[str]]]:
        """Yield ``(voc_name, entity, aliases)`` for each line of each ``.voc`` in ``lang`` (OVOS-INTENT-2 §4.3)."""
        return self._keywords_for(".voc", lang)

    def entity_keywords(self, lang: str
                        ) -> Iterator[Tuple[str, str, List[str]]]:
        """Yield ``(entity_name, entity, aliases)`` for each line of each ``.entity`` in ``lang``."""
        return self._keywords_for(".entity", lang)

    def voc_list(self, base_name: str, lang: str) -> List[str]:
        """The samples of a ``.voc``, or ``[]`` when it does not exist for the language."""
        try:
            return self.load_vocabulary(base_name, lang)
        except FileNotFoundError:
            return []

    def voc_match(self, utterance: str, base_name: str, lang: str, *,
                  exact: bool = False,
                  strip_diacritics: bool = True,
                  strip_punct: bool = True) -> bool:
        """True when ``utterance`` matches a sample of a ``.voc``, by :func:`utterance_contains`.

        False when the ``.voc`` does not exist for the language.
        """
        try:
            samples = self.load_vocabulary(base_name, lang)
        except FileNotFoundError:
            return False
        return utterance_contains(
            utterance, samples, exact=exact,
            strip_diacritics=strip_diacritics, strip_punct=strip_punct)

    def remove_voc(self, utterance: str, base_name: str,
                   lang: str) -> str:
        """``utterance`` without the samples of a ``.voc``, by :func:`strip_samples`.

        Unchanged when the ``.voc`` does not exist for the language.
        """
        if not utterance:
            return utterance
        try:
            samples = self.load_vocabulary(base_name, lang)
        except FileNotFoundError:
            return utterance
        return strip_samples(utterance, samples)

    def _bare_pipe_lines(self, path: Path, extension: str,
                         templates: Sequence[str]) -> frozenset:
        """Log a warning for each template with a bare pipe, and return those templates.

        The rule covers the input roles (OVOS-INTENT-1 §2) and ``.dialog``
        (OVOS-INTENT-2 §4.2), not ``.prompt`` (§4.4). The file is read again,
        with line numbers, only when a fault is present.
        """
        if extension not in BARE_PIPE_ROLES:
            return frozenset()
        faults = {template: reason for template in templates
                  if (reason := bare_pipe_reason(template)) is not None}
        if not faults:
            return frozenset()
        for number, line in read_resource_file_numbered(path):
            if line in faults:
                _log.warning("%s:%d: %r skipped -- %s",
                             path, number, line, faults[line])
        return frozenset(faults)

    @staticmethod
    def _all_malformed_error(path: Path, unit: str) -> "MalformedResource":
        """The error for a file in which the §3.6 skip left nothing.

        It is the same end state as the empty file that §5 rejects. An empty
        list would not tell the caller about the fault.
        """
        return MalformedResource(
            f"every {unit} in {path} is malformed (OVOS-INTENT-1 §3.6); "
            f"the WARN lines above name each one")

    def _load_expanded_uncached(self, base_name: str, extension: str,
                                lang: str) -> Tuple[str, ...]:
        """Load and expand one resource into an immutable snapshot value."""
        path = self.find(base_name, extension, lang)
        if path is None:
            raise FileNotFoundError(
                f"no {extension} resource named {base_name!r} for "
                f"language {lang!r}")
        templates = self._resource_lines(path)
        if not templates:
            raise MalformedResource(
                f"empty resource file {path} — every file must contribute at "
                f"least one template (§5)")
        vocabularies = self.vocabularies(lang)
        slot_free = extension in SLOT_FREE_ROLES
        malformed = self._bare_pipe_lines(path, extension, templates)
        samples: List[str] = []
        seen = set()
        for template in templates:
            if template in malformed:
                # Skipped, not raised: one bad line must not take the skill
                # off the bus.
                continue
            for sample in expand(template, vocabularies):
                if slot_free and "{" in sample:
                    raise MalformedResource(
                        f"{extension} resource {path} is slot-free but "
                        f"template {template!r} contains a named slot")
                if sample not in seen:
                    seen.add(sample)
                    samples.append(sample)
        if malformed and not samples:
            raise self._all_malformed_error(path, "template")
        return tuple(samples)

    def _load_expanded(self, base_name: str, extension: str,
                       lang: str) -> List[str]:
        """Return a mutable copy of static or live expanded resource data."""
        if self._user_source is not None:
            return list(self._load_expanded_uncached(
                base_name, extension, lang
            ))
        standard = standardize_lang(lang)
        if standard not in self._preloaded_languages:
            # Mark first: the preload loads through this method, and must not
            # re-enter for the language it is already expanding.
            self._preloaded_languages.add(standard)
            self._preload_expanded_resources(lang)
        cache_key = (base_name, extension, standard)
        if cache_key not in self._expanded_resources:
            self._expanded_resources[cache_key] = self._load_expanded_uncached(
                base_name, extension, lang
            )
        return list(self._expanded_resources[cache_key])

    def load_intent(self, base_name: str, lang: str) -> List[str]:
        """Load an ``.intent`` as its sample set, named slots intact (§4.1)."""
        return self._load_expanded(base_name, ".intent", lang)

    def load_entity(self, base_name: str, lang: str) -> List[str]:
        """Load an ``.entity`` value set (§4.3)."""
        return self._load_expanded(base_name, ".entity", lang)

    def load_vocabulary(self, base_name: str, lang: str) -> List[str]:
        """Load a ``.voc`` phrase set (§4.3)."""
        return self._load_expanded(base_name, ".voc", lang)

    def load_blacklist(self, base_name: str, lang: str) -> List[str]:
        """Load a ``.blacklist`` phrase set (§4.3)."""
        return self._load_expanded(base_name, ".blacklist", lang)

    def load_required_keywords(self, base_name: str, lang: str) -> List[str]:
        """Load a ``.required`` keyword set (§4.5): the ``required_keywords`` of an intent registration (OVOS-INTENT-4 §6.1).

        A missing file raises ``FileNotFoundError``. The intent then has no
        keyword requirement.
        """
        return self._load_expanded(base_name, ".required", lang)

    def load_dialog(self, base_name: str, lang: str) -> List[str]:
        """Load a ``.dialog`` as its phrase strings.

        They are not expanded here: a renderer expands the phrase that it
        chooses (§4.2).
        """
        path = self.find(base_name, ".dialog", lang)
        if path is None:
            raise FileNotFoundError(
                f"no .dialog resource named {base_name!r} for "
                f"language {lang!r}")
        phrases = self._resource_lines(path)
        if not phrases:
            raise MalformedResource(
                f"empty resource file {path} — every file must contribute at "
                f"least one template (§5)")
        # A .dialog line is a template (OVOS-INTENT-2 §4.2), so the §3.6
        # bare-pipe rule applies: skip the phrase, and raise when none is left.
        malformed = self._bare_pipe_lines(path, ".dialog", phrases)
        kept = [phrase for phrase in phrases if phrase not in malformed]
        if not kept:
            raise self._all_malformed_error(path, "phrase")
        return kept

    def load_prompt(self, base_name: str, lang: str) -> str:
        """Load a ``.prompt`` as its whole text (§4.4).

        Raises FileNotFoundError when there is none for ``lang``, and
        MalformedResource when the file is empty or only whitespace (§5).
        """
        path = self.find(base_name, PROMPT_ROLE, lang)
        if path is None:
            raise FileNotFoundError(
                f"no .prompt resource named {base_name!r} for "
                f"language {lang!r}")
        text = self._prompt_text(path)
        if not text.strip():
            raise MalformedResource(
                f"empty resource file {path} — every file must contribute "
                f"content (§5)")
        return text
