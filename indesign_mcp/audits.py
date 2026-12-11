"""Audit analysis: right-to-left settings and glyph coverage.

InDesign supplies raw paragraph and text-run data (jsx/audits.jsx); the
rules live here so they are fast and testable without InDesign.
"""

from __future__ import annotations

import unicodedata
from collections import Counter
from functools import lru_cache
from pathlib import Path

WORLD_READY = "World-Ready"
RTL = "RIGHT_TO_LEFT_DIRECTION"
LTR = "LEFT_TO_RIGHT_DIRECTION"

# Characters InDesign uses as markers, or that are never drawn from a font.
_INVISIBLE = set(range(0x00, 0x20)) | {
    0x00AD, 0x200B, 0x200C, 0x200D, 0x200E, 0x200F, 0x2028, 0x2029,
    0x202A, 0x202B, 0x202C, 0x202D, 0x202E, 0x2060, 0x2066, 0x2067, 0x2068, 0x2069,
    0xFEFF, 0xFFFC, 0xFFFD,
}
_TRAILING_NEUTRALS = set(".,:;!?)]}\"'”’»…-–—׃׀")


def is_hebrew_letter(ch: str) -> bool:
    o = ord(ch)
    return 0x05D0 <= o <= 0x05EA or 0x05EF <= o <= 0x05F2 or 0xFB1D <= o <= 0xFB4F


def is_hebrew_mark(ch: str) -> bool:
    o = ord(ch)
    return 0x0591 <= o <= 0x05C7 and unicodedata.category(ch) == "Mn"


# Mark order Koren fonts (and others) need for correct layout, per letter:
# letter, shin/sin dot, dagesh (or rafe), nikkud, meteg, trop.
# This is NOT Unicode canonical order (NFC puts nikkud before dagesh and shin dot).
MARK_ORDER = ("shin/sin dot", "dagesh", "nikkud", "meteg", "trop")


def mark_rank(ch: str) -> int | None:
    """Position of a Hebrew mark in the house order, or None if not a ranked mark."""
    o = ord(ch)
    if o in (0x05C1, 0x05C2):
        return 0                                  # shin dot, sin dot
    if o in (0x05BC, 0x05BF):
        return 1                                  # dagesh/mapiq/shuruq dot, rafe
    if 0x05B0 <= o <= 0x05BB or o == 0x05C7:
        return 2                                  # nikkud, incl. holam haser for vav and qamats qatan
    if o == 0x05BD:
        return 3                                  # meteg
    if 0x0591 <= o <= 0x05AF or o in (0x05C4, 0x05C5):
        return 4                                  # te'amim, upper/lower dots
    return None


def mark_order_problems(text: str, limit: int = 5) -> tuple[int, list[dict]]:
    """Letters whose marks are out of the house order. Returns (count, first `limit` examples)."""
    count, examples = 0, []
    i, n = 0, len(text)
    while i < n:
        if not is_hebrew_letter(text[i]):
            i += 1
            continue
        j = i + 1
        while j < n and is_hebrew_mark(text[j]):
            j += 1
        ranks = [r for r in (mark_rank(c) for c in text[i + 1:j]) if r is not None]
        bad = next((k for k in range(1, len(ranks)) if ranks[k] < ranks[k - 1]), None)
        if bad is not None:
            count += 1
            if len(examples) < limit:
                examples.append({
                    "offset": i, "cluster": text[i:j],
                    "codepoints": " ".join(f"U+{ord(c):04X}" for c in text[i:j]),
                    "problem": f"{MARK_ORDER[ranks[bad - 1]]} before {MARK_ORDER[ranks[bad]]}",
                    "context": text[max(0, i - 12):j + 12],
                })
        i = j
    return count, examples



def reorder_marks(text: str) -> str:
    """Put each letter's marks in the house order (stable within a group; unranked
    marks keep their place after the ranked mark before them). Letters, marks and
    everything else are unchanged; only the order of marks on a letter moves."""
    out, i, n = [], 0, len(text)
    while i < n:
        out.append(text[i])
        if not is_hebrew_letter(text[i]):
            i += 1
            continue
        j = i + 1
        while j < n and is_hebrew_mark(text[j]):
            j += 1
        keyed, last = [], 0
        for k, c in enumerate(text[i + 1:j]):
            r = mark_rank(c)
            last = last if r is None else r
            keyed.append((last, k, c))
        out.extend(c for _, _, c in sorted(keyed))
        i = j
    return "".join(out)


def mark_order_fixes(text: str) -> list[tuple[int, str, str]]:
    """(offset of first mark, marks as they are, marks in house order) for each letter out of order."""
    fixes, i, n = [], 0, len(text)
    while i < n:
        if not is_hebrew_letter(text[i]):
            i += 1
            continue
        j = i + 1
        while j < n and is_hebrew_mark(text[j]):
            j += 1
        old = text[i + 1:j]
        new = reorder_marks(text[i] + old)[1:]
        if new != old:
            fixes.append((i + 1, old, new))
        i = j
    return fixes

def is_latin_letter(ch: str) -> bool:
    return ch.isalpha() and ord(ch) < 0x0250


def strong(ch: str) -> str | None:
    if is_hebrew_letter(ch):
        return "hebrew"
    if is_latin_letter(ch):
        return "latin"
    return None


def _preview(text: str, n: int = 60) -> str:
    text = text.replace("\r", " ").strip()
    return text if len(text) <= n else text[: n - 1] + "…"


def analyse_paragraphs(stories: list[dict], include_info: bool = True) -> tuple[list[dict], dict]:
    """Return (issues, stats) for paragraph data from jsx paragraphData."""
    issues: list[dict] = []
    stats = Counter()

    def add(story_id, index, rule, severity, message, row):
        text, direction, composer, language, style = row
        issues.append({
            "story_id": story_id, "paragraph": index, "rule": rule, "severity": severity,
            "message": message, "style": style, "direction": direction,
            "composer": composer, "language": language, "preview": _preview(text),
        })

    for story in stories:
        if story.get("overset"):
            issues.append({"story_id": story["id"], "paragraph": None, "rule": "overset", "severity": "warning",
                           "message": "Story has overset text (it does not all fit in its frames)"})
        for index, row in enumerate(story["paragraphs"]):
            text, direction, composer, language, style = row
            text = text.rstrip("\r")
            stats["paragraphs"] += 1
            hebrew = sum(1 for c in text if is_hebrew_letter(c))
            latin = sum(1 for c in text if is_latin_letter(c))
            marks = sum(1 for c in text if is_hebrew_mark(c))
            if hebrew == 0 and latin == 0:
                continue
            dominant = "hebrew" if hebrew >= latin else "latin"
            stats[f"{dominant}_paragraphs"] += 1
            if hebrew and latin:
                stats["mixed_paragraphs"] += 1
            if marks:
                stats["pointed_paragraphs"] += 1
            rtl = direction == RTL

            if dominant == "hebrew" and not rtl:
                add(story["id"], index, "direction", "error",
                    "Mostly Hebrew but the paragraph direction is left to right", row)
            elif dominant == "latin" and rtl:
                add(story["id"], index, "direction", "error",
                    "Mostly English/Latin but the paragraph direction is right to left", row)

            if hebrew and WORLD_READY not in (composer or ""):
                add(story["id"], index, "composer", "error",
                    "Contains Hebrew but does not use a World-Ready composer, so Hebrew will not lay out correctly", row)

            if dominant == "hebrew" and language != "Hebrew":
                add(story["id"], index, "language", "warning",
                    f"Mostly Hebrew but the language is {language!r}: spelling and hyphenation will be wrong", row)
            elif dominant == "latin" and language == "Hebrew":
                add(story["id"], index, "language", "warning",
                    "Mostly English/Latin but the language is Hebrew", row)

            if marks:
                bad, examples = mark_order_problems(text, limit=3)
                if bad:
                    add(story["id"], index, "mark_order", "warning",
                        f"{bad} letter(s) with marks out of order for Koren-style fonts. Required order: letter, "
                        f"shin/sin dot, dagesh, nikkud, meteg, trop. First: "
                        + "; ".join(f"{e['cluster']} ({e['problem']})" for e in examples), row)
                    issues[-1]["mark_order_examples"] = examples

            if not include_info:
                continue
            strongs = [s for s in map(strong, text) if s]
            para_script = "hebrew" if rtl else "latin"
            trimmed = text.rstrip()
            if strongs and trimmed and trimmed[-1] in _TRAILING_NEUTRALS and strongs[-1] != para_script:
                add(story["id"], index, "bidi_trailing_punctuation", "info",
                    f"Ends with {strongs[-1]} text followed by punctuation in a "
                    f"{'right-to-left' if rtl else 'left-to-right'} paragraph: the punctuation may display on the "
                    "wrong side. Check the preview; fix with the right paragraph direction or a direction mark", row)
            # Only when the direction itself is right; otherwise "direction" covers it.
            if strongs and strongs[0] != para_script and dominant == para_script:
                add(story["id"], index, "bidi_leading_run", "info",
                    f"Starts with {strongs[0]} text in a {'right-to-left' if rtl else 'left-to-right'} paragraph: "
                    "check the order of the opening words in the preview", row)

    return issues, dict(stats)


# ------------------------------------------------------------------ fonts

@lru_cache(maxsize=128)
def font_cmap(path: str, indesign_name: str) -> frozenset[int] | None:
    """Code points a font file maps, or None if it can't be read."""
    try:
        from fontTools.ttLib import TTCollection, TTFont
    except ImportError:  # pragma: no cover
        return None
    p = Path(path)
    if not p.exists():
        return None
    try:
        if p.suffix.lower() in {".ttc", ".otc"}:
            collection = TTCollection(str(p), lazy=True)
            family, _, style = indesign_name.partition("\t")
            chosen = None
            for font in collection.fonts:
                name = font["name"]
                fam = name.getBestFamilyName() or ""
                sub = name.getBestSubFamilyName() or ""
                if fam == family and (not style or sub == style):
                    chosen = font
                    break
            fonts = [chosen] if chosen else collection.fonts
            cps: set[int] = set()
            for font in fonts:
                cps |= set(font.getBestCmap() or {})
            return frozenset(cps)
        font = TTFont(str(p), lazy=True, fontNumber=0)
        return frozenset(font.getBestCmap() or {})
    except Exception:  # noqa: BLE001 - unreadable or unsupported font format
        return None


def analyse_fonts(stories: list[dict], fonts: list[dict]) -> dict:
    missing_fonts = [f["name"] for f in fonts if f.get("status") not in ("INSTALLED", None)]
    unchecked: set[str] = set()
    gaps: dict[tuple[str, int], dict] = {}

    for story in stories:
        for start, text, name, location, status in story["runs"]:
            if not name or not location:
                if name:
                    unchecked.add(name)
                continue
            cmap = font_cmap(location, name)
            if cmap is None:
                unchecked.add(name)
                continue
            for offset, ch in enumerate(text):
                cp = ord(ch)
                if cp in _INVISIBLE or cp in cmap:
                    continue
                key = (name, cp)
                if key not in gaps:
                    gaps[key] = {"font": name.replace("\t", " "), "codepoint": f"U+{cp:04X}",
                                 "character": ch, "unicode_name": unicodedata.name(ch, "UNKNOWN"),
                                 "count": 0, "first": [story["id"], start + offset],
                                 "context": _preview(text[max(0, offset - 12): offset + 12], 30)}
                gaps[key]["count"] += 1

    items = sorted(gaps.values(), key=lambda g: (-g["count"], g["font"], g["codepoint"]))
    return {
        "missing_fonts": [n.replace("\t", " ") for n in missing_fonts],
        "unchecked_fonts": sorted(n.replace("\t", " ") for n in unchecked),
        "missing_glyphs": items,
    }
