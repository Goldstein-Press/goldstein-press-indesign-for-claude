"""Compare layout text with a source text, word by word.

Comparison never changes either text: marks are put in canonical order (and
optionally stripped) only to build comparison keys, so reports quote the
text exactly as it stands.
"""

from __future__ import annotations

import re
import unicodedata
import zipfile
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from xml.etree import ElementTree

PARA = "¶"

# Accents: te'amim U+0591-U+05AF, plus meteg (U+05BD) and paseq (U+05C0).
TEAMIM = {chr(c) for c in range(0x0591, 0x05B0)} | {"ֽ", "׀"}
# Every Hebrew point and accent (nikud, dagesh, shin/sin dots, te'amim).
HEBREW_MARKS = {chr(c) for c in range(0x0591, 0x05C8) if unicodedata.category(chr(c)) == "Mn"} | {"׀"}

# Never compared: invisible formatting and InDesign marker characters.
_INVISIBLE = {chr(c) for c in range(0x00, 0x20) if chr(c) not in "\n\t"} | set(
    "­​‌‍‎‏‪‫‬‭‮⁠⁦⁧⁨⁩﻿￼"
)
_TYPOGRAPHIC = str.maketrans({
    "’": "'", "‘": "'", "׳": "'", "`": "'", "´": "'",
    "”": '"', "“": '"', "״": '"', "„": '"',
    "–": "-", "—": "-", "‐": "-", "‑": "-", "־": "-",
    " ": " ", " ": " ", " ": " ", " ": " ", " ": " ",
})

Mode = str  # "exact" | "ignore_teamim" | "letters"


@dataclass
class Token:
    text: str          # as it appears
    key: str           # what is compared
    para: int          # paragraph index (layout: in story; source: non-empty line number)
    index: int | None  # story character index (layout only)


def clean(text: str) -> str:
    return "".join(c for c in text if c not in _INVISIBLE)


def make_key(word: str, mode: Mode, ignore_typographic: bool, ignore_punctuation: bool) -> str:
    w = unicodedata.normalize("NFD", word)  # canonical mark order, for comparison only
    if ignore_typographic:
        w = w.translate(_TYPOGRAPHIC)
    if mode == "ignore_teamim":
        w = "".join(c for c in w if c not in TEAMIM)
    elif mode == "letters":
        w = "".join(c for c in w if c not in HEBREW_MARKS)
    if ignore_punctuation:
        w = "".join(c for c in w if not unicodedata.category(c).startswith("P"))
    return w


def tokenize(paragraphs: list[tuple], *, mode: Mode, ignore_typographic: bool,
             ignore_punctuation: bool, paragraph_breaks: bool, para_numbers: list[int] | None = None) -> list[Token]:
    """paragraphs: (story index of paragraph start or None, text). Empty
    paragraphs are skipped, so runs of blank lines count as one break."""
    tokens: list[Token] = []
    for n, entry in enumerate(paragraphs):
        # (start, text) or (start, text, fixed): fixed entries (table cells) report
        # every word at `start`, the table's anchor, since cell text has no story index.
        start, text = entry[0], entry[1]
        fixed = len(entry) > 2 and bool(entry[2])
        text = clean(text.rstrip("\r\n"))
        if ignore_typographic:
            text = text.translate({0x00A0: " ", 0x2009: " ", 0x202F: " "})
        words = list(re.finditer(r"\S+", text))
        para_no = para_numbers[n] if para_numbers else n
        added = False
        for m in words:
            key = make_key(m.group(), mode, ignore_typographic, ignore_punctuation)
            if not key:
                continue
            tokens.append(Token(m.group(), key, para_no, None if start is None else (start if fixed else start + m.start())))
            added = True
        if paragraph_breaks and added:
            tokens.append(Token(PARA, PARA, para_no, None))
    if tokens and tokens[-1].key == PARA:
        tokens.pop()
    return tokens


def _clusters(word: str) -> list[str]:
    """Split into base character + following combining marks."""
    out: list[str] = []
    for ch in word:
        if out and unicodedata.combining(ch):
            out[-1] += ch
        else:
            out.append(ch)
    return out


def _mark_names(cluster: str) -> list[str]:
    return sorted(unicodedata.name(c, f"U+{ord(c):04X}").replace("HEBREW ", "").lower() for c in cluster[1:])


def explain(layout: str, source: str) -> str:
    """Human-readable reason two words differ."""
    a, b = unicodedata.normalize("NFD", layout), unicodedata.normalize("NFD", source)
    if a == b:
        return "same text, marks typed in a different order"
    la = "".join(c for c in a if not unicodedata.combining(c))
    lb = "".join(c for c in b if not unicodedata.combining(c))
    if la != lb:
        return "letters differ"
    ca, cb = _clusters(a), _clusters(b)
    notes = []
    for i, (x, y) in enumerate(zip(ca, cb), start=1):
        if x != y:
            have, want = _mark_names(x), _mark_names(y)
            extra = [m for m in have if m not in want]
            missing = [m for m in want if m not in have]
            bits = []
            if missing:
                bits.append("source has " + ", ".join(missing))
            if extra:
                bits.append("layout has " + ", ".join(extra))
            notes.append(f"letter {i} ({x[0]}): " + "; ".join(bits))
    return "marks differ – " + " | ".join(notes) if notes else "marks differ"


def compare(layout: list[Token], source: list[Token], limit: int = 100) -> dict:
    sm = SequenceMatcher(None, [t.key for t in layout], [t.key for t in source], autojunk=False)
    diffs = []
    counts = {"changed": 0, "missing_from_layout": 0, "extra_in_layout": 0, "paragraph_breaks": 0}
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            continue
        lay, src = layout[i1:i2], source[j1:j2]
        # A difference that is only paragraph breaks is reported separately.
        if all(t.key == PARA for t in lay + src):
            counts["paragraph_breaks"] += 1
            kind = "paragraph_break_missing" if src else "paragraph_break_extra"
        else:
            kind = {"replace": "changed", "delete": "extra_in_layout", "insert": "missing_from_layout"}[op]
            counts[kind] += 1
        anchor = next((t for t in lay if t.index is not None), None)
        if anchor is None:  # insertion: point at the layout word before it
            anchor = next((t for t in reversed(layout[:i1]) if t.index is not None), None)
        item = {
            "type": kind,
            "layout": " ".join(t.text for t in lay),
            "source": " ".join(t.text for t in src),
            "paragraph": anchor.para if anchor else None,
            "index": anchor.index if anchor else None,
            "source_line": (src[0].para if src else (source[j1 - 1].para if j1 else 0)) + 1,
        }
        lw = [t for t in lay if t.key != PARA]
        sw = [t for t in src if t.key != PARA]
        if kind == "changed" and len(lw) == len(sw):
            item["details"] = [f"{x.text} ≠ {y.text}: {explain(x.text, y.text)}"
                               for x, y in zip(lw, sw) if x.key != y.key]
        diffs.append(item)
    return {
        "similarity": round(sm.ratio(), 4),
        "layout_words": sum(1 for t in layout if t.key != PARA),
        "source_words": sum(1 for t in source if t.key != PARA),
        "counts": counts,
        "differences_total": len(diffs),
        "differences": diffs[:limit],
    }


def read_source(text: str | None, path: str | None) -> list[str]:
    """Source paragraphs from inline text, or a .txt/.md/.docx file."""
    if text is not None:
        return text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if not path:
        raise ValueError("Give source_text or source_path")
    p = Path(path)
    if not p.exists():
        raise ValueError(f"Source file not found: {path}")
    if p.suffix.lower() == ".docx":
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        with zipfile.ZipFile(p) as z:
            root = ElementTree.fromstring(z.read("word/document.xml"))
        paras = []
        for para in root.iter(f"{{{ns['w']}}}p"):
            parts = []
            for node in para.iter():
                if node.tag == f"{{{ns['w']}}}t" and node.text:
                    parts.append(node.text)
                elif node.tag == f"{{{ns['w']}}}tab":
                    parts.append("\t")
                elif node.tag in (f"{{{ns['w']}}}br", f"{{{ns['w']}}}cr"):
                    parts.append("\n")
            paras.extend("".join(parts).split("\n"))
        return paras
    return p.read_text(encoding="utf-8-sig").replace("\r\n", "\n").split("\n")
