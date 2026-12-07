"""The OVOS-INTENT-2 §4.4 ``.prompt`` renderer.

A ``.prompt`` is whole-file plain text for a language model. No OVOS-INTENT-1
grammar applies. The only substitution point is ``{{name}}``, with the slot
name charset of OVOS-INTENT-1 §3.4. A single ``{name}`` and a lone brace are
literal text, because prompts hold JSON and code.

A ``{{name}}`` is replaced only when the caller supplied a value for the name
and the token is not inside a fenced code block. An unfilled ``{{name}}``
stays as text. A line whose first non-whitespace content is three backticks
opens or closes a fence, and an open fence extends to the end of the file.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional

__all__ = ["render_prompt", "PromptRenderer"]

# OVOS-INTENT-2 §4.4: ``{{name}}`` is the only substitution token. A single
# ``{name}`` does not match.
_SLOT_RE = re.compile(r"\{\{([a-z][a-z0-9_]*)\}\}")


def render_prompt(text: str,
                  slots: Optional[Dict[str, object]] = None) -> str:
    """Render a ``.prompt`` string (OVOS-INTENT-2 §4.4).

    Each ``{{name}}`` outside a fenced code block that has a value in ``slots``
    is replaced by ``str(value)``. All other text, line endings included, is
    returned unchanged.
    """
    values = slots or {}

    def replace(match: "re.Match") -> str:
        name = match.group(1)
        if name in values:
            return str(values[name])
        return match.group(0)  # an unfilled {{name}} stays literal (§4.4)

    rendered: List[str] = []
    in_fence = False
    for line in text.splitlines(keepends=True):
        # §4.4: a line that starts with three backticks opens or closes a fence.
        if line.lstrip(" \t").startswith("```"):
            in_fence = not in_fence
            rendered.append(line)
        elif in_fence:
            rendered.append(line)
        else:
            rendered.append(_SLOT_RE.sub(replace, line))
    return "".join(rendered)


class PromptRenderer:
    """Renders one named ``.prompt`` from a :class:`~ovos_spec_tools.resources.LocaleResources`.

    The language is given on each :meth:`render` call. ``slots`` holds default
    values, and a value given to :meth:`render` overrides a default.
    """

    def __init__(self, resources, name: str,
                 slots: Optional[Dict[str, object]] = None):
        self.resources = resources
        self.name = name
        self.default_slots: Dict[str, object] = dict(slots or {})

    def render(self, lang: str,
               slots: Optional[Dict[str, object]] = None) -> str:
        """Render the prompt in ``lang``. A value in ``slots`` overrides a default.

        Raises FileNotFoundError when the prompt does not exist for ``lang``,
        and MalformedResource when its file is empty.
        """
        text = self.resources.load_prompt(self.name, lang)
        effective = dict(self.default_slots)
        if slots:
            effective.update(slots)
        return render_prompt(text, effective)
