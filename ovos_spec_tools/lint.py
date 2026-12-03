"""Locale resource linter for the OVOS specifications.

Validates the **syntax** (OVOS-INTENT-1) and the **naming and layout**
(OVOS-INTENT-2) of every resource file under a locale directory, and reports
every problem found rather than stopping at the first. Each finding is phrased
to point at the exact spec clause it enforces, so a failing lint tells the
author which MUST they violated.

Clause map (which spec rule each rule enforces):

- *empty file* → OVOS-INTENT-2 §5 step 5 — "Reject an empty file … every file
  MUST contribute at least one template" (and for ``.prompt``, content).
- *duplicate (role, base name)* → OVOS-INTENT-2 §2 — "Two files with the same
  extension MUST NOT share a base name anywhere within one language directory
  tree".
- *base-name / ``.entity`` charset* → OVOS-INTENT-2 §2 + OVOS-INTENT-1 §3.4 —
  base names are lowercase letters/digits/underscores; an ``.entity`` name also
  obeys the slot-name rule (not beginning with a digit).
- *not-a-BCP-47 directory* → OVOS-INTENT-2 §2 — "Language directories are named
  with BCP-47 language tags".
- *``.rx`` regex resource* → OVOS-INTENT-3 §4.4 — "defining an intent with
  regular expressions is **recommended against**", and OVOS-INTENT-2 "defines
  no regex resource role". A recommendation is not a MUST, so a ``.rx`` is a
  :data:`WARNING`.
- *legacy extension / unknown role* → OVOS-INTENT-2 §1 + §5 — only the seven
  defined roles exist; a loader "MUST NOT introduce additional resource file
  roles". Legacy Mycroft types are flagged, not parsed.
- *named slot in a slot-free role* → OVOS-INTENT-2 §4.3, §4.5 — ``.entity`` /
  ``.voc`` / ``.blacklist`` / ``.required`` are slot-free.
- *template syntax* → OVOS-INTENT-1 §3.6 (delegated to
  :func:`~ovos_spec_tools.expansion.expand`). Two forms of §3.6 are scoped by
  direction (§2): *adjacent slots* and *slot-only template* are reported for
  the input-direction roles (``.intent``, ``.entity``, ``.voc``,
  ``.blacklist``, ``.required``) only. A ``.dialog`` is output-direction and
  caller-filled (§5.1, §6), so two of its slots may touch, a phrase may be a single slot, and
  the linter reports neither.
- *slot-set consistency* → OVOS-INTENT-2 §4.2 (``.dialog`` only): a ``.dialog``
  whose phrases declare different slot sets is an ERROR (the caller fills the
  slots of the rendered phrase, so all phrases must expose the same slots).
  ``.intent`` templates MAY declare different slot sets — their union is the
  intent's slot set (OVOS-INTENT-2 §4.1, OVOS-INTENT-3 §5.1) — and are NOT
  flagged.
- *``_alt``-style ``.intent`` name* → project lint policy, not a spec clause.
  OVOS-INTENT-2 §4.1 makes the base name the intent name, so
  ``create_alarm_alt.intent`` is a conformant second intent. The policy keeps
  one intent's phrasings in one file; the finding is a :data:`WARNING`.
- *one resource registered twice on one method* → OVOS-INTENT-3 §8 — "at most
  one registration per method per intent". Reported by
  :func:`lint_skill_source` as an ERROR. Stacked decorators that name
  different resources are different intents, and a handler that calls another
  handler is a second method, so neither is reported.
- *unpaired ``.blacklist``* → OVOS-INTENT-2 §4.3 — a ``.blacklist`` pairs
  by base name with either an ``.intent`` (match suppression: "paired by base
  name with exactly one ``.intent``") or an ``.entity`` / ``{slot}`` /
  vocabulary (slot-value exclusion: "its phrase set lists values that MUST
  NOT fill that slot"). A ``.blacklist`` that matches neither is inert and
  is flagged; ``{slot}`` names declared inline in an ``.intent`` template
  count as a pairing target.
- *unpaired ``.required``* → OVOS-INTENT-2 §4.5 — "A ``.required`` pairs only
  with an ``.intent``"; one with no ``.intent`` of its base name constrains
  nothing and is flagged.
- *sample with no required keyword* → OVOS-INTENT-2 §4.5 — "A sample with no
  slots and no required keyword can never match. A linter **SHOULD** flag each
  such sample." Each one is a :data:`WARNING` on the ``.intent``; the file is
  not malformed on its account.
- *required slot declared by no template* → OVOS-INTENT-3 §5.3 — "A
  ``required_slots`` entry that no template declares is malformed: the intent
  can never match, and a tool MUST reject the definition at registration
  time." This is a registration rule, not a single-file rule: a locale has no
  ``required_slots`` list, because the required slots follow from the
  templates (:func:`derive_required_slots`). The check is exposed as
  :func:`validate_required_slots` (raises) and :func:`lint_required_slots`
  (returns a :class:`Finding`) for the registration path that has both the
  ``required_slots`` list and the templates in hand.

Exposed as the ``ovos-spec-lint`` command::

    ovos-spec-lint path/to/locale

The argument may be a ``locale/`` directory (every language subdirectory is
checked) or a single ``<lang>/`` directory. The parent of that target is also
read as the skill's Python source (:func:`lint_skill_source`); give
``--skill-source`` another path, or an empty one to switch that scan off.

The ``--spec-version`` option additionally flags features newer than a target
OVOS spec version, for skills that must run on older deployments:

- **0** — the legacy, undocumented Mycroft/OVOS de-facto behaviour;
- **1** — the formalized specs; adds the ``.blacklist`` role;
- **2** — adds ``<name>`` inline vocabulary references;
- **3** — adds the ``.prompt`` role;
- **4** — adds the ``.required`` role.
"""
from __future__ import annotations

import argparse
import ast
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from collections import Counter
from typing import Dict, List, Optional, Sequence

from ovos_spec_tools.expansion import (
    INPUT_DIRECTION,
    INPUT_DIRECTION_ROLES,
    OUTPUT_DIRECTION,
    REGISTERED_TYPES,
    MalformedTemplate,
    expand,
    fold_double_braces,
    iter_expand,
    strip_type_prefixes,
    bare_pipe_reason,
    BARE_PIPE_ROLES,
)
from ovos_spec_tools.resources import (
    PROMPT_ROLE,
    SLOT_BEARING_ROLES,
    SLOT_FREE_ROLES,
    read_prompt_file,
    read_resource_file,
    read_resource_file_numbered,
    utterance_contains,
)

__all__ = [
    "Finding",
    "lint_locale",
    "lint_skill_source",
    "declared_slots",
    "declared_slot_types",
    "derive_required_slots",
    "validate_required_slots",
    "lint_required_slots",
    "validate_slot_types",
    "lint_slot_types",
    "main",
]

# The seven OVOS-INTENT-2 resource roles.
ROLE_EXTENSIONS = SLOT_BEARING_ROLES + SLOT_FREE_ROLES + (PROMPT_ROLE,)
# File types OVOS-INTENT-2 deliberately does not define — flagged, not parsed.
LEGACY_EXTENSIONS = (".rx", ".value", ".list", ".word", ".template", ".qml")

# The OVOS spec version that introduced each feature. This ladder is a *tooling*
# concept, not a clause in any single spec: it lets a skill target an older
# deployment by flagging roles/tokens that a runtime predating their
# introduction will silently ignore (a forward-compatibility lint, not a
# conformance check). Mapping: V1 = the formalized OVOS-INTENT-1/2 (adds the
# `.blacklist` role over the legacy V0 set), V2 = the `<name>` inline vocabulary
# reference (OVOS-INTENT-1 §3.7), V3 = the `.prompt` role (OVOS-INTENT-2 §4.4),
# V4 = the `.required` role (OVOS-INTENT-2 §4.5).
DEFAULT_SPEC_VERSION = 4
_BLACKLIST_SINCE = 1        # the `.blacklist` role
_VOCABULARY_REFERENCE_SINCE = 2  # the `<name>` inline vocabulary reference
_PROMPT_ROLE_SINCE = 3      # the `.prompt` role
_REQUIRED_ROLE_SINCE = 4    # the `.required` role
# Roles introduced after V0, by the spec version that added them.
_ROLE_SINCE = {".blacklist": _BLACKLIST_SINCE, PROMPT_ROLE: _PROMPT_ROLE_SINCE,
               ".required": _REQUIRED_ROLE_SINCE}

_BASE_NAME_RE = re.compile(r"[a-z0-9_]+")
_SLOT_NAME_RE = re.compile(r"[a-z][a-z0-9_]*")
_LANG_TAG_RE = re.compile(r"[a-z]{2,3}(-[A-Za-z0-9]+)*")
_SLOT_RE = re.compile(r"\{([a-z][a-z0-9_]*)\}")
# Project lint policy, not a spec clause: `create_alarm_alt.intent` is a
# conformant intent name under OVOS-INTENT-2 §4.1. The list is closed on
# purpose, because `set_alarm_recurring` is a distinct, well-formed intent.
_DUPLICATE_SUFFIX_RE = re.compile(r"^(?P<base>[a-z0-9_]*[a-z0-9])"
                                  r"_(?:alt|alias|extra|[2-9])$")
_TYPED_SLOT_RE = re.compile(r"\{([a-z][a-z0-9_]*):([a-z][a-z0-9_]*)\}")
_VOCABULARY_REFERENCE_RE = re.compile(r"<([^<>]*)>")

ERROR = "error"
WARNING = "warning"


@dataclass
class Finding:
    """One problem found by the linter.

    Severity is :data:`ERROR` for a spec **MUST** violation (a malformed
    template, a duplicate ``(role, base name)``, an empty file, a slot in a
    slot-free role) and :data:`WARNING` for a **SHOULD**/advisory issue (a
    legacy file type, a non-BCP-47 directory name, an unpaired ``.blacklist``
    or ``.required``, a sample that can never meet its ``.required``).
    Only errors fail a non-``--strict`` run.

    Attributes:
        severity: :data:`ERROR` or :data:`WARNING`.
        path: the offending file or directory, as a string.
        message: a human-readable description, citing the spec clause violated.
        line: the 1-based file line the finding points at, when the finding is
            about one template rather than the file as a whole. Optional and
            last, so every existing caller and every existing ``Finding(...)``
            keeps working unchanged.
    """

    severity: str  # ERROR or WARNING
    path: str
    message: str
    line: Optional[int] = None

    def __str__(self) -> str:
        where = self.path if self.line is None else f"{self.path}:{self.line}"
        return f"{where}: {self.severity}: {self.message}"


def declared_slots(templates: Sequence[str]) -> frozenset:
    """The union of the named slots declared across ``templates``.

    An intent's slot set is the **union** of the slots declared by its
    templates (OVOS-INTENT-2 §4.1, OVOS-INTENT-3 §5.1): the engine extracts
    only the slots of whichever template matched, so a slot the intent can
    ever fill is one declared by *some* template. Both equivalent spellings
    ``{name}`` and ``{{name}}`` (OVOS-INTENT-1 §3.4) count, so each template is
    folded to the single-brace canonical form before its slots are read.

    Args:
        templates: the template lines of one ``.intent`` definition.

    Returns:
        The frozen union of every named slot any template declares.
    """
    slots: set = set()
    for template in templates:
        bare = strip_type_prefixes(fold_double_braces(template))
        slots.update(_SLOT_RE.findall(bare))
    return frozenset(slots)


def derive_required_slots(templates: Sequence[str]) -> frozenset:
    """The required slots of an intent, derived from its templates.

    OVOS-INTENT-3 §5.3: "a slot is required when it appears in **every**
    expanded sample of the intent". Each template is expanded (OVOS-INTENT-1
    §4) and the result is the intersection of the slot sets of all samples.
    A slot inside an optional group ``[x]``, in only some branches of an
    alternative, or in only some templates is absent from at least one
    sample, so it is not required. A producer fills the ``required_slots``
    field of the registration (OVOS-INTENT-4 §6.1) from this value.

    A vocabulary is slot-free (OVOS-INTENT-2 §4.3), so its members cannot
    change which slots a sample carries. Each ``<name>`` reference therefore
    expands to one stand-in word, and no ``.voc`` is needed.

    Args:
        templates: the template lines of one ``.intent``, or its expanded
            samples; a sample expands to itself.

    Returns:
        The frozen set of bare slot names present in every sample. An intent
        with no templates, or with no slot common to every sample, has none.

    Raises:
        MalformedTemplate: a template is malformed (OVOS-INTENT-1 §3.6).
    """
    required: Optional[frozenset] = None
    for template in templates:
        stand_ins = {name: ["vocabulary"]
                     for name in _VOCABULARY_REFERENCE_RE.findall(template)}
        for sample in iter_expand(template, stand_ins):
            slots = frozenset(_SLOT_RE.findall(sample))
            required = slots if required is None else required & slots
    return required or frozenset()


def validate_required_slots(
        required_slots: Sequence[str],
        templates: Sequence[str]) -> None:
    """Verify every required slot is declared by at least one template (§5.3).

    OVOS-INTENT-3 §5.3 makes this a **MUST** at registration time: "A
    ``required_slots`` entry that no template declares is malformed: the
    intent can never match, and a tool MUST reject the definition at
    registration time." A producer that fills ``required_slots`` with
    :func:`derive_required_slots` always passes this check.

    ``required_slots`` is a registration field (OVOS-INTENT-4 §6.1) — it
    lives above the raw ``.intent`` file, alongside the templates. This
    validator is the place that sees both together; call it when registering
    or loading an intent definition so a malformed one (a required slot no
    template can fill) is rejected before it can silently never fire.

    Args:
        required_slots: the slot names the intent declares as required.
        templates: the intent's template lines (its ``.intent`` samples).

    Raises:
        MalformedTemplate: a required slot is declared by no template, so the
            intent can never match (OVOS-INTENT-3 §5.3).
    """
    available = declared_slots(templates)
    missing = [name for name in required_slots if name not in available]
    if missing:
        have = "{" + ", ".join(sorted(available)) + "}" if available else "{}"
        raise MalformedTemplate(
            f"required slot(s) {{{', '.join(missing)}}} declared by no "
            f"template — the intent's templates declare only {have}, so the "
            "intent can never match. A required slot MUST be declared by at "
            "least one template (OVOS-INTENT-3 §5.3)")


def lint_required_slots(
        path: str,
        required_slots: Sequence[str],
        templates: Sequence[str]) -> List[Finding]:
    """Lint an intent's ``required_slots`` against its templates (§5.3).

    A :class:`Finding`-returning wrapper over :func:`validate_required_slots`,
    for callers that lint intent definitions (where ``required_slots`` metadata
    is available alongside the templates) and want findings rather than an
    exception. Each undeclared required slot is an :data:`ERROR` (a §5.3 MUST).

    Args:
        path: the offending intent's identifier (file path or name), reported
            on the finding.
        required_slots: the slot names the intent declares as required.
        templates: the intent's template lines.

    Returns:
        One :data:`ERROR` finding if any required slot is undeclared, else an
        empty list.
    """
    try:
        validate_required_slots(required_slots, templates)
    except MalformedTemplate as exc:
        return [Finding(ERROR, path, str(exc))]
    return []


def declared_slot_types(templates: Sequence[str]) -> Dict[str, str]:
    """The ``slot_types`` map declared by ``templates`` (OVOS-INTENT-4 §6.1).

    Reads every registered type prefix (OVOS-INTENT-1 §3.4, §5.6) off
    ``templates`` and maps each slot's bare name to its declared type. Only
    registered types (:data:`~ovos_spec_tools.expansion.REGISTERED_TYPES`) are
    reported — an unregistered prefix degrades to an untyped slot (§3.6) and
    so declares no type. When two templates disagree on a slot's type, the
    first-seen prefix wins.

    Args:
        templates: the template lines of one intent definition.

    Returns:
        A ``slot name -> type name`` map, for the optional ``slot_types``
        field of the OVOS-INTENT-4 §6.1 registration payload.
    """
    slot_types: Dict[str, str] = {}
    for template in templates:
        for slot_type, name in _TYPED_SLOT_RE.findall(fold_double_braces(template)):
            if slot_type in REGISTERED_TYPES:
                slot_types.setdefault(name, slot_type)
    return slot_types


def validate_slot_types(
        slot_types: Dict[str, str],
        templates: Sequence[str]) -> None:
    """Validate a ``slot_types`` map against its templates (§6.1, §5.6).

    Each key MUST name a slot the templates declare (§5.5: a type prefix does
    not change which slot set a template declares) and each value MUST be a
    registered type (§5.6): an unregistered type cannot be declared, since the
    grammar itself degrades an unregistered prefix to an untyped slot.

    Args:
        slot_types: the ``slot name -> type name`` map to validate.
        templates: the intent's template lines.

    Raises:
        MalformedTemplate: a key names a slot declared by no template, or a
            value is not a registered type.
    """
    available = declared_slots(templates)
    for name, slot_type in slot_types.items():
        if name not in available:
            raise MalformedTemplate(
                f"slot_types names {name!r}, which no template declares "
                f"(OVOS-INTENT-1 §5.5, OVOS-INTENT-4 §6.1)")
        if slot_type not in REGISTERED_TYPES:
            raise MalformedTemplate(
                f"slot_types[{name!r}] = {slot_type!r} is not a registered "
                f"type; registered types are {REGISTERED_TYPES} "
                f"(OVOS-INTENT-1 §5.6)")


def lint_slot_types(
        path: str,
        slot_types: Dict[str, str],
        templates: Sequence[str]) -> List[Finding]:
    """Lint an intent's ``slot_types`` against its templates (§6.1, §5.6).

    A :class:`Finding`-returning wrapper over :func:`validate_slot_types`,
    mirroring :func:`lint_required_slots`.

    Args:
        path: the offending intent's identifier (file path or name).
        slot_types: the ``slot name -> type name`` map to validate.
        templates: the intent's template lines.

    Returns:
        One :data:`ERROR` finding if ``slot_types`` is invalid, else an empty
        list.
    """
    try:
        validate_slot_types(slot_types, templates)
    except MalformedTemplate as exc:
        return [Finding(ERROR, path, str(exc))]
    return []


def lint_locale(path, spec_version: int = DEFAULT_SPEC_VERSION) -> List[Finding]:
    """Lint a locale directory, or a single language directory.

    The argument is dispatched by its name: a directory whose name matches the
    BCP-47 shape (OVOS-INTENT-2 §2) is treated as a single ``<lang>/`` tree;
    anything else is treated as the ``locale/`` root and each immediate
    subdirectory is linted as a language tree. This lets the linter accept
    either ``locale`` or ``locale/en-US`` as its target.

    Args:
        path: a ``locale/`` directory or a single ``<lang>/`` directory.
        spec_version: the target OVOS spec version; a resource using a feature
            newer than it is flagged (see the module docstring's version ladder).

    Returns:
        Every :class:`Finding`, in file order — never short-circuiting, so one
        run surfaces all problems. A non-directory ``path`` yields a single
        :data:`ERROR` finding.
    """
    root = Path(path)
    if not root.is_dir():
        return [Finding(ERROR, str(root), "not a directory")]

    if _LANG_TAG_RE.fullmatch(root.name):
        return _lint_language_tree(root, spec_version)

    findings: List[Finding] = []
    for child in sorted(root.iterdir()):
        if child.is_file() and child.suffix in ROLE_EXTENSIONS:
            # §2: resources live under locale/<lang>/, never loose at the root.
            findings.append(Finding(
                WARNING, str(child),
                "resource file is not inside a language directory "
                "(OVOS-INTENT-2 §2)"))
    language_dirs = [c for c in sorted(root.iterdir()) if c.is_dir()]
    if not language_dirs:
        findings.append(Finding(
            WARNING, str(root),
            "no language directories found (OVOS-INTENT-2 §2)"))
    for language_dir in language_dirs:
        findings.extend(_lint_language_tree(language_dir, spec_version))
    return findings


def _lint_language_tree(language_dir: Path, spec_version: int) -> List[Finding]:
    """Lint one ``<lang>/`` directory and all its subdirectories."""
    findings: List[Finding] = []
    if not _LANG_TAG_RE.fullmatch(language_dir.name):
        # §2: "Language directories are named with BCP-47 language tags."
        findings.append(Finding(
            WARNING, str(language_dir),
            f"directory name {language_dir.name!r} is not a BCP-47 "
            f"language tag (OVOS-INTENT-2 §2)"))

    role_files: List[Path] = []
    for path in sorted(language_dir.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix in ROLE_EXTENSIONS:
            role_files.append(path)
        elif path.suffix == ".rx":
            # OVOS-INTENT-3 §4.4 recommends against regex; a recommendation
            # is a warning.
            findings.append(Finding(
                WARNING, str(path),
                "regex resources are deprecated: OVOS-INTENT-3 §4.4 "
                "recommends against defining an intent with regular "
                "expressions; model the slot in an .intent file"))
        elif path.suffix in LEGACY_EXTENSIONS:
            # §1 defines exactly seven roles; §5 forbids a loader inventing more.
            # Legacy Mycroft types are flagged (not parsed) so an author knows
            # the file will be silently ignored by a conformant loader.
            findings.append(Finding(
                WARNING, str(path),
                f"{path.suffix} is a legacy file type, not an "
                f"OVOS-INTENT-2 resource role (OVOS-INTENT-2 §1)"))

    if not role_files:
        findings.append(Finding(
            WARNING, str(language_dir),
            "language directory contains no resource files "
            "(OVOS-INTENT-2 §2)"))

    # Duplicate (role, base name) within one language tree (OVOS-INTENT-2 §2).
    first_seen: Dict[tuple, Path] = {}
    for path in role_files:
        key = (path.suffix, path.stem)
        if key in first_seen:
            findings.append(Finding(
                ERROR, str(path),
                f"duplicate {path.suffix} resource {path.stem!r} — also at "
                f"{first_seen[key]} (OVOS-INTENT-2 §2: a (role, base name) "
                f"must be unique per language tree)"))
        else:
            first_seen[key] = path

    # `_alt`-style names: a lint policy, see _DUPLICATE_SUFFIX_RE.
    for path in role_files:
        match = _DUPLICATE_SUFFIX_RE.fullmatch(path.stem)
        if path.suffix == ".intent" and match:
            findings.append(Finding(
                WARNING, str(path),
                f"{path.name} looks like a second file for the intent "
                f"{match.group('base')!r}: fold its templates into "
                f"{match.group('base')}.intent. This is project lint policy, "
                f"not a spec clause"))

    # Per-role spec-version gate (a role newer than the target is flagged),
    # plus the `.blacklist` pairing check (§4.3).
    intent_names = {stem for (ext, stem) in first_seen if ext == ".intent"}
    # §4.3: a .blacklist pairs by base name with EITHER an .intent (match
    # suppression) OR an .entity / vocabulary (slot-value exclusion). Slot
    # names may also be declared inline as `{slot}` in an .intent template.
    slot_names = {stem for (ext, stem) in first_seen if ext in (".entity", ".voc")}
    for (ext, stem), path in first_seen.items():
        if ext == ".intent":
            try:
                slot_names.update(declared_slots(read_resource_file(path)))
            except (OSError, UnicodeError):
                pass
    for path in role_files:
        since = _ROLE_SINCE.get(path.suffix)
        if since is not None and spec_version < since:
            findings.append(Finding(
                WARNING, str(path),
                f"the {path.suffix} role requires spec version {since}; a "
                f"version-{spec_version} runtime ignores it"))
        if (path.suffix == ".blacklist"
                and path.stem not in intent_names
                and path.stem not in slot_names):
            # §4.3: an unpaired .blacklist — matching neither an .intent to
            # suppress nor an .entity/{slot}/vocabulary to exclude — is inert.
            findings.append(Finding(
                WARNING, str(path),
                f"blacklist {path.stem!r} has no matching {path.stem}.intent "
                f"to suppress nor {path.stem}.entity/{{{path.stem}}} slot to "
                f"exclude (OVOS-INTENT-2 §4.3)"))
        if path.suffix == ".required" and path.stem not in intent_names:
            # §4.5: "A .required pairs only with an .intent". Unlike a
            # .blacklist it has no slot-value role, so an .entity or {slot}
            # of its base name gives it nothing to constrain.
            findings.append(Finding(
                WARNING, str(path),
                f"required {path.stem!r} has no matching {path.stem}.intent "
                f"to constrain; a .required pairs only with an .intent "
                f"(OVOS-INTENT-2 §4.5)"))

    # Vocabularies, for resolving <name> references during expansion.
    vocabularies: Dict[str, List[str]] = {}
    for path in role_files:
        if path.suffix == ".voc":
            try:
                vocabularies[path.stem] = read_resource_file(path)
            except (OSError, UnicodeError):
                pass  # _lint_file reports the read error below

    for path in role_files:
        findings.extend(_lint_file(path, vocabularies, spec_version))
    for (ext, stem), path in first_seen.items():
        intent_path = first_seen.get((".intent", stem))
        if ext == ".required" and intent_path is not None:
            findings.extend(_lint_required_samples(
                intent_path, path, vocabularies))
    return findings


def _lint_required_samples(intent_path: Path, required_path: Path,
                           vocabularies: Dict[str, Sequence[str]]
                           ) -> List[Finding]:
    """Flag each sample of an ``.intent`` that its ``.required`` rejects.

    OVOS-INTENT-2 §4.5: "A sample with no slots and no required keyword can
    never match. A linter **SHOULD** flag each such sample. The file is not
    malformed on its account." A sample with a slot is not flagged, because a
    slot value can supply the keyword at match time. A file that does not
    read or expand cleanly is skipped here; :func:`_lint_file` reports it.
    """
    try:
        keywords = [keyword
                    for template in read_resource_file(required_path)
                    for keyword in expand(template, vocabularies)]
        numbered = read_resource_file_numbered(intent_path)
    except (OSError, UnicodeError, MalformedTemplate):
        return []
    if not keywords or any("{" in keyword for keyword in keywords):
        return []
    findings: List[Finding] = []
    for number, template in numbered:
        try:
            samples = expand(template, vocabularies)
        except MalformedTemplate:
            continue
        for sample in samples:
            if "{" in sample or utterance_contains(sample, keywords):
                continue
            findings.append(Finding(
                WARNING, str(intent_path),
                f"sample has no slot and no keyword of "
                f"{required_path.name}, so the intent can never match it "
                f"(OVOS-INTENT-2 §4.5)  [in: {sample!r}]", number))
    return findings


def _lint_file(path: Path,
               vocabularies: Dict[str, Sequence[str]],
               spec_version: int) -> List[Finding]:
    """Lint one resource file: naming, then the syntax of every template.

    Order mirrors the loader steps of OVOS-INTENT-2 §5: naming (§2), then the
    common reader (§3), then the per-format rule (§4) — for templated roles via
    a conformant expander (OVOS-INTENT-1), for ``.prompt`` as a whole-file
    non-empty check (§4.4).

    Args:
        path: the resource file to lint.
        vocabularies: every ``.voc`` in this language tree, so a ``<name>``
            reference (OVOS-INTENT-1 §3.7) resolves during expansion instead of
            being mis-reported as undefined.
        spec_version: the target spec version, for the feature gates.

    Returns:
        Every :class:`Finding` for this file.
    """
    findings: List[Finding] = []
    extension = path.suffix
    base_name = path.stem

    # --- naming (OVOS-INTENT-2 §2) ------------------------------------------
    if not _BASE_NAME_RE.fullmatch(base_name):
        findings.append(Finding(
            ERROR, str(path),
            f"base name {base_name!r} must be lowercase ASCII letters, "
            f"digits and underscores only (OVOS-INTENT-2 §2)"))
    if extension == ".entity" and not _SLOT_NAME_RE.fullmatch(base_name):
        # §2: where a base name names a slot (an .entity names its {slot}), it
        # additionally obeys the slot-name rule of OVOS-INTENT-1 §3.4.
        findings.append(Finding(
            ERROR, str(path),
            f".entity base name {base_name!r} names a slot and must not "
            f"begin with a digit (OVOS-INTENT-2 §2 / OVOS-INTENT-1 §3.4)"))
    if path.name != path.name.lower():
        # §2: base names and extensions are lowercase. Reported as a warning
        # (not an error) because the casefold is recoverable on case-insensitive
        # filesystems; on case-sensitive ones it will fail lookup.
        findings.append(Finding(
            WARNING, str(path),
            "file name should be lowercase (OVOS-INTENT-2 §2)"))

    # --- `.prompt` — a whole-file document, not a template list (§4.4) ------
    if extension == PROMPT_ROLE:
        try:
            text = read_prompt_file(path)
        except (OSError, UnicodeError) as exc:
            findings.append(Finding(
                ERROR, str(path), f"cannot read file: {exc}"))
        else:
            if not text.strip():
                findings.append(Finding(
                    ERROR, str(path),
                    "empty file — every resource file must contribute "
                    "content (OVOS-INTENT-2 §5)"))
        return findings

    # --- read (OVOS-INTENT-2 §3) --------------------------------------------
    try:
        templates = read_resource_file(path)
    except (OSError, UnicodeError) as exc:
        findings.append(Finding(ERROR, str(path), f"cannot read file: {exc}"))
        return findings
    if not templates:
        findings.append(Finding(
            ERROR, str(path),
            "empty file — every resource file must contribute at least one "
            "template (OVOS-INTENT-2 §5)"))
        return findings

    # --- §3.6 malformed form: a pipe outside a group -------------------------
    # OVOS-INTENT-1 §3.6 names the form: a `|` inside no group, where a group
    # is `( ... )` or `[ ... ]`. `plata|argent` in an .entity is malformed,
    # and the author means two lines or one group. The input-direction
    # roles are held to it under §2, and .dialog with them, because
    # OVOS-INTENT-2 §4.2 makes a .dialog line a template whose metacharacters
    # are structural. Reported with the line, because the author has to open
    # it.
    bare_pipe_lines = set()
    if extension in BARE_PIPE_ROLES:
        for number, line in read_resource_file_numbered(path):
            reason = bare_pipe_reason(line)
            if reason is not None:
                bare_pipe_lines.add(line)
                findings.append(Finding(
                    ERROR, str(path), f"{reason}  [in: {line!r}]", number))

    # --- syntax (OVOS-INTENT-1) ---------------------------------------------
    # The direction of the role (OVOS-INTENT-1 §2) selects which §3.6 forms
    # apply. `.intent` and the slot-free roles are input-direction:
    # an engine trains on them and a matcher fills their slots, so the
    # adjacent-slot and slot-only forms apply. `.dialog` is output-direction and
    # caller-filled (§5.1, §6); the linter therefore reports neither in it.
    # Every other §3.6 form is reported in both.
    direction = (INPUT_DIRECTION if extension in INPUT_DIRECTION_ROLES
                 else OUTPUT_DIRECTION)
    slot_free = extension in SLOT_FREE_ROLES
    slot_bearing = extension in SLOT_BEARING_ROLES
    slot_sets: List[frozenset] = []
    for template in templates:
        if spec_version < _VOCABULARY_REFERENCE_SINCE and "<" in template:
            findings.append(Finding(
                ERROR, str(path),
                f"an inline vocabulary reference <…> requires spec version "
                f"{_VOCABULARY_REFERENCE_SINCE}; a version-{spec_version} "
                f"runtime will not expand this template  [in: {template!r}]"))
        if template in bare_pipe_lines:
            # Already reported above, with the line number this loop does not
            # have. ``expand`` raises for the same fault (OVOS-INTENT-1 §3.6),
            # and one fault must not be reported twice.
            continue
        try:
            samples = expand(template, vocabularies, direction=direction)
        except MalformedTemplate as exc:
            findings.append(Finding(
                ERROR, str(path), f"{exc}  [in: {template!r}]"))
            continue
        if slot_free and any("{" in sample for sample in samples):
            # §4.3, §4.5: .entity/.voc/.blacklist/.required are the slot-free
            # format — no {name}.
            findings.append(Finding(
                ERROR, str(path),
                f"{extension} is slot-free but a template contains a named "
                f"slot (OVOS-INTENT-2 §4.3, §4.5)  [in: {template!r}]"))
        if slot_bearing:
            # Fold ``{{name}}`` to ``{name}`` and strip any type prefix first
            # (OVOS-INTENT-1 §3.4, §5.5) so the equivalent slot spellings yield
            # the identical slot set and a template mixing them is not
            # mis-flagged as slot-inconsistent.
            bare = strip_type_prefixes(fold_double_braces(template))
            slot_sets.append(frozenset(_SLOT_RE.findall(bare)))

    # --- slot consistency: `.dialog` ONLY -----------------------------------
    # `.dialog` phrases MUST all declare the same slot set: the caller fills the
    # slots of whichever phrase is rendered, so every phrase must expose the
    # identical slots (OVOS-INTENT-2 §4.2; OVOS-INTENT-1 §5.5). A `.dialog`
    # whose phrases diverge is malformed — ERROR.
    #
    # `.intent` is the deliberate OPPOSITE: its templates MAY declare different
    # slot sets, and the intent's slot set is their union — the engine extracts
    # only the slots of the template that matched (OVOS-INTENT-2 §4.1,
    # OVOS-INTENT-3 §5.1). A tool MUST NOT reject a `.intent` for divergent
    # slots, so divergence is NOT flagged for the `.intent` role.
    if extension == ".dialog" and len(set(slot_sets)) > 1:
        findings.append(Finding(
            ERROR, str(path),
            "a .dialog's phrases declare different slot sets — every phrase in "
            "one .dialog MUST declare the same {slots} (OVOS-INTENT-2 §4.2; "
            "OVOS-INTENT-1 §5.5)"))

    return findings


_HANDLER_DECORATORS = ("intent_handler", "intent_file_handler")
# Not the skill's own source: environments, vendored code and its tests.
_SKIPPED_DIRS = {".git", ".venv", "venv", "env", ".env", "virtualenv",
                 ".direnv", "site-packages", "test", "tests", "build", "dist",
                 "node_modules", "__pycache__", ".tox", ".eggs"}


def lint_skill_source(path) -> List[Finding]:
    """Report a resource registered twice on one method (OVOS-INTENT-3 §8).

    Reads the Python source with :mod:`ast` and imports nothing. Two
    ``@intent_handler("x.intent")`` decorators with the same resource name on
    one method are two registrations of one intent for one method, which §8
    forbids: "at most one registration per method per intent".

    Args:
        path: a directory to walk, or a single ``.py`` file.

    Returns:
        One ERROR per repeated resource. A file that does not parse yields one
        :data:`WARNING` and is skipped.
    """
    root = Path(path)
    if root.is_file():
        sources = [root]
    else:
        sources = [f for f in sorted(root.rglob("*.py"))
                   if not _SKIPPED_DIRS & set(f.relative_to(root).parts)]

    findings: List[Finding] = []
    for source in sources:
        try:
            tree = ast.parse(source.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, SyntaxError) as exc:
            findings.append(Finding(
                WARNING, str(source),
                f"cannot be parsed, so it was not checked for repeated "
                f"intent registrations: {exc}"))
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            resources: Counter = Counter()
            for decorator in node.decorator_list:
                if not isinstance(decorator, ast.Call) or not decorator.args:
                    continue
                func, first = decorator.func, decorator.args[0]
                name = (func.id if isinstance(func, ast.Name)
                        else func.attr if isinstance(func, ast.Attribute)
                        else None)
                if name in _HANDLER_DECORATORS \
                        and isinstance(first, ast.Constant) \
                        and isinstance(first.value, str):
                    resources[first.value] += 1
            for resource, count in resources.items():
                if count > 1:
                    findings.append(Finding(
                        ERROR, str(source),
                        f"{node.name}() registers {resource!r} {count} times "
                        f"(OVOS-INTENT-3 §8: at most one registration per "
                        f"method per intent)"))
    return findings


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Entry point for the ``ovos-spec-lint`` command.

    Lints the target, prints every :class:`Finding`, then a count summary.

    Args:
        argv: command-line arguments (defaults to ``sys.argv[1:]``).

    Returns:
        ``0`` on success; ``1`` if any error was found, or — with ``--strict``
        — if any warning was found (so a CI step can gate on locale health).
    """
    parser = argparse.ArgumentParser(
        prog="ovos-spec-lint",
        description="Validate OVOS locale resource files against "
                    "OVOS-INTENT-1 (syntax) and OVOS-INTENT-2 (naming).")
    parser.add_argument(
        "locale", help="path to a locale/ directory, or a <lang>/ directory")
    parser.add_argument(
        "--skill-source", default=None,
        help="path to the skill's Python source, checked for a resource "
             "registered twice on one method. Default: the parent of the "
             "locale target. Pass an empty value to skip.")
    parser.add_argument(
        "--strict", action="store_true",
        help="exit non-zero if there are warnings as well as errors")
    parser.add_argument(
        "--spec-version", type=int, choices=(0, 1, 2, 3, 4),
        default=DEFAULT_SPEC_VERSION,
        help="target OVOS spec version; flags features newer than it "
             "(0: legacy, 1: adds .blacklist, 2: adds <name> references, "
             "3: adds the .prompt role, 4: adds the .required role). "
             f"Default {DEFAULT_SPEC_VERSION}.")
    args = parser.parse_args(argv)

    findings = lint_locale(args.locale, spec_version=args.spec_version)
    source = args.skill_source
    if source is None:
        source = str(Path(args.locale).resolve().parent)
    if source:
        findings.extend(lint_skill_source(source))
    errors = [f for f in findings if f.severity == ERROR]
    warnings = [f for f in findings if f.severity == WARNING]

    for finding in findings:
        print(finding)
    if findings:
        print()
    print(f"{len(errors)} error(s), {len(warnings)} warning(s)")

    if errors or (args.strict and warnings):
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
