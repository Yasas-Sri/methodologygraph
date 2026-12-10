"""Parser-independent text helpers: normalization, heading numbers, section roles."""

from __future__ import annotations

import re

LIGATURES = str.maketrans({"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st"})


def normalize(text: str) -> str:
    """Fix ligatures and collapse whitespace. Evidence offsets refer to this form."""
    return " ".join(text.translate(LIGATURES).split())


def join_lines(lines: list[str]) -> str:
    """Join a block's lines, undoing hyphenation at line breaks ("pipe-" + "line" → "pipeline")."""
    out = ""
    for raw in lines:
        line = normalize(raw)
        if not line:
            continue
        if re.search(r"[a-z]-$", out) and line[0].islower():
            out = out[:-1] + line
        else:
            out = f"{out} {line}" if out else line
    return out


# "2.2 Hybrid ...", "3. Training", "A.1 Hyperparameters"; letters only count as numbers in appendices.
_NUMBERED = re.compile(r"^((?:\d{1,2}|[A-Z])(?:\.\d{1,2})*)\.?\s+(\S.*)$")


def split_number(heading: str, allow_letters: bool) -> tuple[str | None, str]:
    """ "2.2 Hybrid Retrieval" → ("2.2", "Hybrid Retrieval"); unnumbered → (None, heading)."""
    m = _NUMBERED.match(heading)
    if not m or (m.group(1)[0].isalpha() and not allow_letters):
        return None, heading
    return m.group(1), m.group(2)


def level_of(number: str | None) -> int:
    return 1 if number is None else min(number.count(".") + 1, 6)


# First match wins, so more specific patterns come first.
_ROLES: list[tuple[str, re.Pattern[str]]] = [
    (role, re.compile(rf"\b(?:{pattern})", re.IGNORECASE))
    for role, pattern in [
        ("abstract", "abstract"),
        ("other", "acknowledg"),
        ("references", "references|bibliography"),
        ("appendix", "appendi|supplementary"),
        ("related_work", "related work|background|prior work|literature"),
        ("introduction", "introduction|motivation"),
        ("experiments", "experiment|setup|implementation details|training details|evaluation|benchmark"),
        ("results", "result|ablation|analysis"),
        ("method", "method|approach|model|architecture|framework|training|fine-?tun|pre-?train|algorithm|proposed"),
        ("discussion", "discussion|limitation"),
        ("conclusion", "conclusion|future work|summary"),
    ]
]


def role_of(heading: str) -> str | None:
    """Coarse role from heading keywords; None when nothing matches (callers inherit or use "other")."""
    for role, pattern in _ROLES:
        if pattern.search(heading):
            return role
    return None


def slug(text: str, limit: int = 40) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:limit].strip("_")
    return s or "x"
