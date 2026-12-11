"""Reading Word (.docx) files ahead of an import: what styles, fonts, page
set-up, headers and tables a document uses, so its design can be mapped onto
InDesign styles and parents. Pure Python (zipfile + ElementTree); no Word needed.
"""

from __future__ import annotations

import re
import unicodedata
import zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
TWIP_MM = 25.4 / 1440
HEBREW = re.compile(r"[֐-׿יִ-ﭏ]")


def _val(el, tag, attr="val"):
    if el is None:
        return None
    x = el.find(W + tag)
    if x is None:
        return None
    v = x.get(W + attr)
    return True if v is None else v


def _on(el, tag) -> bool | None:
    v = _val(el, tag)
    if v is None:
        return None
    return v not in ("0", "false", "off")


def _mm(v) -> float | None:
    return None if v is None else round(int(v) * TWIP_MM, 1)


def _text(p) -> str:
    out = []
    for el in p.iter():
        if el.tag == W + "t":
            out.append(el.text or "")
        elif el.tag == W + "tab":
            out.append("\t")
        elif el.tag in (W + "br", W + "cr"):
            out.append("\n")
        elif el.tag == W + "sym":
            out.append(chr(int(el.get(W + "char"), 16)))
    return "".join(out)


def _fonts(rpr) -> dict:
    f = rpr.find(W + "rFonts") if rpr is not None else None
    if f is None:
        return {}
    out = {}
    for k, name in (("ascii", "latin"), ("hAnsi", "latin"), ("cs", "complex_script")):
        v = f.get(W + k)
        if v and name not in out:
            out[name] = v
    return out


def _run_props(rpr) -> dict:
    d = {}
    if rpr is None:
        return d
    d.update(_fonts(rpr))
    sz = _val(rpr, "sz")
    if sz:
        d["size"] = int(sz) / 2
    szcs = _val(rpr, "szCs")
    if szcs:
        d["complex_script_size"] = int(szcs) / 2
    for k, name in (("b", "bold"), ("i", "italic"), ("caps", "all_caps"), ("smallCaps", "small_caps"),
                    ("bCs", "complex_script_bold")):
        v = _on(rpr, k)
        if v is not None:
            d[name] = v
    va = _val(rpr, "vertAlign")
    if va:
        d["position"] = va
    col = _val(rpr, "color")
    if col and col != "auto":
        d["color"] = "#" + col
    sp = _val(rpr, "spacing")
    if sp:
        d["tracking_pt"] = int(sp) / 20
    return d


def _para_props(ppr) -> dict:
    d = {}
    if ppr is None:
        return d
    jc = _val(ppr, "jc")
    if jc:
        d["alignment"] = jc
    if _on(ppr, "bidi"):
        d["direction"] = "rtl"
    sp = ppr.find(W + "spacing")
    if sp is not None:
        for k, name in (("before", "space_before_pt"), ("after", "space_after_pt")):
            if sp.get(W + k):
                d[name] = int(sp.get(W + k)) / 20
        if sp.get(W + "line"):
            rule = sp.get(W + "lineRule") or "auto"
            v = int(sp.get(W + "line"))
            d["line_spacing"] = f"{v / 240:.2f}x" if rule == "auto" else f"{v / 20}pt {rule}"
    ind = ppr.find(W + "ind")
    if ind is not None:
        for k, name in (("left", "left_indent_mm"), ("start", "left_indent_mm"), ("right", "right_indent_mm"),
                        ("end", "right_indent_mm"), ("firstLine", "first_line_indent_mm")):
            if ind.get(W + k):
                d[name] = _mm(ind.get(W + k))
        if ind.get(W + "hanging"):
            d["first_line_indent_mm"] = -_mm(ind.get(W + "hanging"))
    for k, name in (("keepNext", "keep_with_next"), ("keepLines", "keep_lines_together"),
                    ("pageBreakBefore", "page_break_before")):
        v = _on(ppr, k)
        if v is not None:
            d[name] = v
    if ppr.find(W + "numPr") is not None:
        d["list"] = True
    if ppr.find(W + "shd") is not None and (ppr.find(W + "shd").get(W + "fill") or "auto") != "auto":
        d["shading"] = "#" + ppr.find(W + "shd").get(W + "fill")
    if ppr.find(W + "pBdr") is not None:
        d["border"] = True
    return d


def _section(s) -> dict:
    pg, mar, cols = s.find(W + "pgSz"), s.find(W + "pgMar"), s.find(W + "cols")
    out = {}
    if pg is not None:
        out["page_mm"] = [_mm(pg.get(W + "w")), _mm(pg.get(W + "h"))]
    if mar is not None:
        out["margins_mm"] = {k: _mm(mar.get(W + k)) for k in ("top", "bottom", "left", "right", "gutter", "header", "footer")
                             if mar.get(W + k) is not None}
    if cols is not None and cols.get(W + "num"):
        out["columns"] = int(cols.get(W + "num"))
        if cols.get(W + "space"):
            out["column_gap_mm"] = _mm(cols.get(W + "space"))
    t = _val(s, "type")
    if t:
        out["starts"] = t
    refs = [(r.tag.replace(W, ""), r.get(W + "type"), r.get(R + "id")) for r in s if r.tag.endswith("Reference")]
    if refs:
        out["headers_footers"] = refs
    if s.find(W + "titlePg") is not None:
        out["different_first_page"] = True
    return out


def _field_text(root) -> str:
    """Header/footer text with fields shown as {PAGE}, {STYLEREF "Heading 1"} etc."""
    def field(instr: str) -> str:
        return "{" + re.sub(r"\s+\\\*.*$", "", instr.strip()).strip() + "}"

    def walk(el, out, state):
        for ch in el:
            tag = ch.tag
            if tag == W + "fldSimple":           # cached result is a child: show the field instead
                out.append(field(ch.get(W + "instr") or ""))
                continue
            if tag == W + "fldChar":
                t = ch.get(W + "fldCharType")
                state["skip"] = t == "separate"  # skip the cached result until "end"
                continue
            if tag == W + "instrText":
                out.append(field(ch.text or ""))
                continue
            if not state["skip"]:
                if tag == W + "t":
                    out.append(ch.text or "")
                elif tag == W + "tab":
                    out.append("\t")
            walk(ch, out, state)

    lines = []
    for p in root.iter(W + "p"):
        out: list[str] = []
        walk(p, out, {"skip": False})
        lines.append("".join(out))
    return "\n".join(lines).strip()


def inspect_docx(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        raise ValueError(f"File not found: {path}")
    if p.suffix.lower() != ".docx":
        raise ValueError("Only .docx files can be inspected (save .doc/.rtf as .docx first)")
    with zipfile.ZipFile(p) as z:
        names = set(z.namelist())
        doc = ET.fromstring(z.read("word/document.xml"))
        styles_root = ET.fromstring(z.read("word/styles.xml")) if "word/styles.xml" in names else None
        rels = z.read("word/_rels/document.xml.rels").decode("utf-8") if "word/_rels/document.xml.rels" in names else ""
        settings = ET.fromstring(z.read("word/settings.xml")) if "word/settings.xml" in names else None
        part_xml = {}
        for rid, target in re.findall(r'Id="(rId\d+)"[^>]*Target="((?:header|footer)\d+\.xml)"', rels):
            part_xml[rid] = (target, ET.fromstring(z.read("word/" + target)))
        images = sum(1 for n in names if n.startswith("word/media/"))
        has_footnotes = "word/footnotes.xml" in names

    # ---- styles
    styles, by_id = {}, {}
    defaults = {}
    if styles_root is not None:
        dd = styles_root.find(W + "docDefaults")
        if dd is not None:
            defaults = {**_run_props(dd.find(f"{W}rPrDefault/{W}rPr")), **_para_props(dd.find(f"{W}pPrDefault/{W}pPr"))}
        for s in styles_root.findall(W + "style"):
            sid, name = s.get(W + "styleId"), _val(s, "name")
            by_id[sid] = name
            styles[sid] = {"name": name, "type": s.get(W + "type"), "based_on_id": _val(s, "basedOn"),
                           "next_id": _val(s, "next"), "props": {**_run_props(s.find(W + "rPr")), **_para_props(s.find(W + "pPr"))}}

    # ---- usage
    body = doc.find(W + "body")
    para_use, char_use, direct = Counter(), Counter(), Counter()
    run_fonts = Counter()
    samples: dict[str, str] = {}
    hebrew_paras = words = paragraphs = tables = 0
    sections = []
    for el in body.iter():
        if el.tag == W + "tbl":
            tables += 1
        elif el.tag == W + "sectPr":
            sections.append(_section(el))
        elif el.tag == W + "p":
            paragraphs += 1
            sid = _val(el.find(W + "pPr"), "pStyle") or next((k for k, v in styles.items() if v["type"] == "paragraph" and v["name"] == "Normal"), "Normal")
            para_use[sid] += 1
            t = _text(el)
            words += len(t.split())
            if HEBREW.search(t):
                hebrew_paras += 1
            if sid not in samples and t.strip():
                samples[sid] = t.strip()[:80]
            for r in el.iter(W + "r"):
                rpr = r.find(W + "rPr")
                if rpr is None:
                    continue
                cs = _val(rpr, "rStyle")
                if cs:
                    char_use[cs] += 1
                rp = _run_props(rpr)
                for k in ("bold", "italic", "all_caps", "small_caps"):
                    if rp.get(k):
                        direct[k] += 1
                if rp.get("position"):
                    direct[rp["position"]] += 1
                if _on(rpr, "rtl"):
                    direct["rtl_runs"] += 1
                for f in _fonts(rpr).values():
                    run_fonts[f] += 1

    def chain(sid):
        seen, out = set(), []
        while sid and sid in styles and sid not in seen:
            seen.add(sid)
            out.append(styles[sid]["name"])
            sid = styles[sid]["based_on_id"]
        return out

    def resolved(sid):
        props, seen, order = {}, set(), []
        while sid and sid in styles and sid not in seen:
            seen.add(sid)
            order.append(styles[sid]["props"])
            sid = styles[sid]["based_on_id"]
        for d in reversed(order):
            props.update(d)
        return {**{k: v for k, v in defaults.items() if k not in props}, **props}

    para_styles = []
    for sid, n in para_use.most_common():
        st = styles.get(sid, {"name": sid, "props": {}})
        para_styles.append({"name": st["name"], "paragraphs": n, "based_on": chain(st.get("based_on_id")) if sid in styles else [],
                            "own": st["props"], "effective": resolved(sid), "sample": samples.get(sid, "")})
    char_styles = [{"name": styles.get(sid, {"name": sid})["name"], "runs": n, "own": styles.get(sid, {}).get("props", {})}
                   for sid, n in char_use.most_common()]

    fonts = Counter()
    for sid in list(para_use) + list(char_use):
        for k, v in resolved(sid).items():
            if k in ("latin", "complex_script"):
                fonts[v] += para_use.get(sid, 0) + char_use.get(sid, 0)
    for f, n in run_fonts.items():
        fonts[f] += n

    # The last sectPr describes the section that ends there; list them in order.
    hf = {}
    for sec in sections:
        listed = []
        for kind, typ, rid in sec.get("headers_footers", []):
            if rid not in part_xml:
                continue
            target, xml = part_xml[rid]
            kind = kind.replace("Reference", "")
            hf[target] = {"kind": kind, "type": typ, "text": _field_text(xml)}
            listed.append(f"{kind}:{typ} = {target}")
        if listed:
            sec["headers_footers"] = listed

    out = {
        "file": str(p),
        "paragraphs": paragraphs, "words": words, "tables": tables, "images": images, "footnotes_part": has_footnotes,
        "hebrew_paragraphs": hebrew_paras,
        "sections": sections,
        "even_and_odd_headers": settings is not None and settings.find(W + "evenAndOddHeaders") is not None,
        "mirror_margins": settings is not None and settings.find(W + "mirrorMargins") is not None,
        "headers_footers": hf,
        "paragraph_styles": para_styles,
        "character_styles": char_styles,
        "direct_formatting": dict(direct),
        "fonts": dict(fonts.most_common()),
        "defaults": defaults,
    }
    return out


def _key(name: str) -> str:
    """Loose style-name key: Unicode-composed, case-folded, spacing collapsed.
    For matching style *names* only; document text is never normalised."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", name)).strip().casefold()


def resolve_names(requested: dict[str, str], available: list[str]) -> tuple[dict[str, str], list[str]]:
    """Match the keys of a Word-name -> target map against the style names
    InDesign actually created. Tolerates different Unicode forms, case and
    InDesign's clash renames ("Title 2"). Returns (resolved map, unmatched keys)."""
    index: dict[str, list[str]] = {}
    for a in available:
        index.setdefault(_key(a), []).append(a)
        base = re.sub(r" \d+$", "", a)
        if base != a:
            index.setdefault(_key(base), []).append(a)
    out, missing = {}, []
    for word_name, target in requested.items():
        hits = index.get(_key(word_name))
        if not hits:
            missing.append(word_name)
            continue
        for h in hits:
            out[h] = target
    return out, missing
