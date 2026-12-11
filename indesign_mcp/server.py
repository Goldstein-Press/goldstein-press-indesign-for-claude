"""MCP server exposing Adobe InDesign (Windows, via COM) to Claude.

Phase 1: document status and structure, story text read/write, page
previews, PDF export, and a raw-script escape hatch.
"""

from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path
from typing import Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.utilities.types import Image

from .bridge import Bridge

mcp = MCPServer(
    "indesign",
    instructions=(
        "Controls Adobe InDesign on this computer. Documents are addressed by name "
        "(default: the active document), pages by 1-based position in the document "
        "(not the printed page number), stories by the id from indesign_document_info, "
        "and paragraphs by 0-based index within a story. Every edit is one undo step "
        "in InDesign. Hebrew text is passed through exactly: never normalise it (NFC/NFD "
        "reorder marks wrongly). Hebrew marks must follow each letter in this order, or "
        "Koren fonts (and others) lay them out wrongly: letter, shin/sin dot, dagesh, "
        "nikkud, meteg, trop. Write any Hebrew you supply in that order. "
        "Prefer applying paragraph and character styles over local formatting. "
        "Before editing Hebrew or styles, run indesign_audit_rtl, indesign_audit_fonts and "
        "indesign_find_overrides. Pass paragraph_style when inserting paragraphs, or they inherit "
        "a neighbour's direction. "
        "After layout or text changes, check the result with indesign_preview_page."
    ),
)
bridge = Bridge()
PREVIEW_DIR = Path(tempfile.gettempdir()) / "indesign-mcp" / "previews"


def _doc(document: str | None) -> dict:
    return {"document": document} if document else {}


@mcp.tool()
async def indesign_status() -> dict:
    """InDesign version and the open documents (name, path, page count, unsaved changes)."""
    return await bridge.call("status")


@mcp.tool()
async def indesign_open_document(path: str) -> dict:
    """Open an .indd/.idml/.indt file and make it the active document."""
    return await bridge.call("openDocument", {"path": path})


@mcp.tool()
async def indesign_save_document(document: str | None = None, path: str | None = None) -> dict:
    """Save a document. Give `path` to save under a new name (required if never saved)."""
    return await bridge.call("saveDocument", {**_doc(document), "path": path})


@mcp.tool()
async def indesign_create_document(
    width_mm: float = 210,
    height_mm: float = 297,
    pages: int = 1,
    facing_pages: bool = True,
    right_to_left: bool = False,
    margins_mm: dict | None = None,
    text_frames: bool = True,
    save_path: str | None = None,
) -> dict:
    """Create a document (units: millimetres).

    right_to_left: binds the book right to left and sets [Basic Paragraph] to RTL
    direction, the World-Ready composer and Hebrew language.
    margins_mm: {"top", "bottom", "inside", "outside"}, default 15 each.
    text_frames: add one margin-sized text frame per page, threaded into a single
    story (its id is returned as main_story_id).
    """
    return await bridge.call(
        "createDocument",
        {
            "width_mm": width_mm,
            "height_mm": height_mm,
            "pages": pages,
            "facing_pages": facing_pages,
            "right_to_left": right_to_left,
            "margins_mm": margins_mm or {},
            "text_frames": text_frames,
            "save_path": save_path,
        },
    )


@mcp.tool()
async def indesign_document_info(
    document: str | None = None, story_offset: int = 0, story_limit: int = 100
) -> dict:
    """Document structure: page size and units, binding, stories (id, length, frames,
    first page, overset, direction of first paragraph, preview), paragraph and
    character styles, and fonts with their status (look for NOT_AVAILABLE).
    Stories are paged with story_offset/story_limit for large documents."""
    return await bridge.call(
        "documentInfo", {**_doc(document), "story_offset": story_offset, "story_limit": story_limit}
    )


@mcp.tool()
async def indesign_page_items(page: int, document: str | None = None) -> dict:
    """Items on one page (1-based position): id, type, bounds [top, left, bottom, right]
    in document units, layer, and for text frames their story id, overflow and preview."""
    return await bridge.call("pageItems", {**_doc(document), "page": page})


@mcp.tool()
async def indesign_get_story_text(
    story_id: int, start: int = 0, count: int = 50, document: str | None = None
) -> dict:
    """Read paragraphs from a story: index, paragraph style, direction, language and
    text (paragraph mark removed). Page through long stories with start/count."""
    return await bridge.call(
        "storyText", {**_doc(document), "story_id": story_id, "start": start, "count": count}
    )


@mcp.tool()
async def indesign_set_story_text(
    story_id: int, text: str, paragraph_style: str | None = None, document: str | None = None
) -> dict:
    """Replace a story's entire text. Separate paragraphs with newlines. Local
    formatting is lost; optionally apply one paragraph style to every paragraph. Hebrew marks: letter, shin/sin dot, dagesh, nikkud, meteg, trop."""
    return await bridge.call(
        "setStoryText",
        {**_doc(document), "story_id": story_id, "text": text, "paragraph_style": paragraph_style},
        undo_name="Claude: set story text",
    )


@mcp.tool()
async def indesign_replace_paragraph(
    story_id: int, index: int, text: str, document: str | None = None
) -> dict:
    """Replace one paragraph's text, keeping its paragraph style and attributes.
    New text takes the character formatting at the paragraph's start. A newline in
    `text` splits it into several paragraphs with the same style. Hebrew marks: letter, shin/sin dot, dagesh, nikkud, meteg, trop."""
    return await bridge.call(
        "replaceParagraph",
        {**_doc(document), "story_id": story_id, "index": index, "text": text},
        undo_name="Claude: replace paragraph",
    )


@mcp.tool()
async def indesign_insert_paragraphs(
    story_id: int,
    index: int,
    text: str,
    position: Literal["before", "after"] = "after",
    paragraph_style: str | None = None,
    document: str | None = None,
) -> dict:
    """Insert one or more paragraphs (newline-separated) before or after paragraph `index`.
    Without `paragraph_style`, new paragraphs inherit a neighbour's style, including its
    direction: give a style when inserting English next to Hebrew or vice versa. Hebrew marks: letter, shin/sin dot, dagesh, nikkud, meteg, trop."""
    return await bridge.call(
        "insertParagraphs",
        {**_doc(document), "story_id": story_id, "index": index, "text": text,
         "position": position, "paragraph_style": paragraph_style},
        undo_name="Claude: insert paragraphs",
    )


@mcp.tool()
async def indesign_preview_page(
    page: int, resolution: int = 100, spread: bool = False, document: str | None = None
) -> list:
    """Render a page (or its whole spread) to PNG and return the image, to check
    layout, overflow and right-to-left text visually. 100 ppi suits layout checks;
    use 200-300 to inspect nikud and fine typography (larger image)."""
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    out = PREVIEW_DIR / f"page-{page}-{int(time.time() * 1000)}.png"
    info = await bridge.call(
        "exportPng",
        {**_doc(document), "page": page, "resolution": resolution, "spread": spread, "path": str(out)},
    )
    produced = out if out.exists() else next(iter(sorted(PREVIEW_DIR.glob(out.stem + "*.png"))), None)
    if produced is None:
        raise RuntimeError(f"InDesign reported success but no PNG was written near {out}")
    return [f"Page {page} (printed page {info['page_name']}), {resolution} ppi: {produced}", Image(path=produced)]


@mcp.tool()
async def indesign_export_pdf(
    path: str, pages: str | None = None, preset: str = "[High Quality Print]", document: str | None = None
) -> dict:
    """Export to PDF. `pages` uses InDesign page-range syntax; prefix with + for
    absolute positions (e.g. "+1-+4"). Omit for all pages."""
    return await bridge.call(
        "exportPdf", {**_doc(document), "path": path, "pages": pages, "preset": preset}
    )


@mcp.tool()
async def indesign_execute_script(code: str, undo_name: str = "Claude: script", args: dict | None = None) -> object:
    """Run ExtendScript (ES3 JavaScript) inside InDesign, for anything the other
    tools don't cover. `code` is a function body: use `return` to send back plain
    data (objects, arrays, strings, numbers). `args` is available as `args`.
    Helpers: __doc(args) (active or named document), __story(doc, id),
    __page(doc, n). Runs as one undo step with dialogs suppressed."""
    return await bridge.call("__user", args or {}, undo_name=undo_name, user_code=code)


# ===================================================================== phase 2
# Styles

StyleKind = Literal["paragraph", "character"]


@mcp.tool()
async def indesign_list_styles(
    kind: StyleKind = "paragraph", with_usage: bool = False, document: str | None = None
) -> dict:
    """Paragraph or character styles with their key settings: based-on, font, size,
    leading, language, colour and, for paragraph styles, direction, composer,
    justification, spacing and next style. Grouped styles are named "Group/Style".
    with_usage counts the paragraphs (or text runs) using each style; slower on big books."""
    return await bridge.call("listStyles", {**_doc(document), "kind": kind, "with_usage": with_usage})


@mcp.tool()
async def indesign_define_style(
    name: str,
    kind: StyleKind = "paragraph",
    properties: dict | None = None,
    based_on: str | None = None,
    group: str | None = None,
    document: str | None = None,
) -> dict:
    """Create a style, or update it if it exists. Only the properties given change.

    properties (all optional; lengths in points unless noted):
      font, font_style ("Regular", "Bold"), size, leading (number or "auto"),
      tracking, color (swatch name), language ("Hebrew", "English: UK", ...),
      digits ("default", "arabic", "hindi", "farsi", "native"),
      character_direction ("default", "ltr", "rtl").
      Paragraph styles also: direction ("rtl" | "ltr"),
      composer ("world-ready", "world-ready-single-line", "paragraph", "single-line"),
      justification ("left", "right", "center", "justify", "justify-right",
      "justify-all", "towards-spine", "away-from-spine"), space_before, space_after,
      first_line_indent, left_indent, right_indent, last_line_indent (document units),
      keep_with_next (lines of the next paragraph to keep with it, 0-5; true = 2),
      keep_lines_together, hyphenation, drop_cap_lines,
      drop_cap_characters, next_style.
      raw: {InDesign property name: value} for anything else.
    Hebrew paragraph styles need direction "rtl", composer "world-ready" and
    language "Hebrew". Set based_on to build a style hierarchy."""
    return await bridge.call(
        "defineStyle",
        {**_doc(document), "name": name, "kind": kind, "properties": properties or {},
         "based_on": based_on, "group": group},
        undo_name=f"Claude: define style {name}",
    )


@mcp.tool()
async def indesign_apply_paragraph_style(
    story_id: int,
    style: str,
    start: int,
    end: int | None = None,
    clear_overrides: bool = False,
    document: str | None = None,
) -> dict:
    """Apply a paragraph style to paragraphs start..end (inclusive, 0-based; end
    defaults to start, -1 means the last paragraph). clear_overrides also removes
    local formatting, as Alt-clicking the style does in InDesign."""
    return await bridge.call(
        "applyParagraphStyle",
        {**_doc(document), "story_id": story_id, "style": style, "start": start, "end": end,
         "clear_overrides": clear_overrides},
        undo_name=f"Claude: apply {style}",
    )


@mcp.tool()
async def indesign_apply_character_style(
    story_id: int,
    style: str,
    text: str,
    start: int | None = None,
    end: int | None = None,
    case_sensitive: bool = True,
    whole_word: bool = False,
    ignore_diacritics: bool = False,
    document: str | None = None,
) -> dict:
    """Apply a character style to every occurrence of `text` in a story, or only
    within paragraphs start..end. ignore_diacritics matches pointed and unpointed
    Hebrew alike. Use style "[None]" to remove character styles."""
    return await bridge.call(
        "applyCharacterStyle",
        {**_doc(document), "story_id": story_id, "style": style, "text": text, "start": start, "end": end,
         "case_sensitive": case_sensitive, "whole_word": whole_word, "ignore_diacritics": ignore_diacritics},
        undo_name=f"Claude: apply {style}",
    )


@mcp.tool()
async def indesign_find_overrides(
    story_id: int | None = None, limit: int = 100, document: str | None = None
) -> dict:
    """Paragraphs with local formatting that departs from their paragraph style
    (ignoring formatting that comes from character styles), with the properties
    that differ. Omit story_id to scan the whole document."""
    return await bridge.call("findOverrides", {**_doc(document), "story_id": story_id, "limit": limit})


@mcp.tool()
async def indesign_clear_overrides(
    story_id: int,
    start: int,
    end: int | None = None,
    scope: Literal["all", "character", "paragraph"] = "all",
    document: str | None = None,
) -> dict:
    """Remove local formatting from paragraphs start..end so they match their
    paragraph style. Character styles are kept."""
    return await bridge.call(
        "clearOverrides",
        {**_doc(document), "story_id": story_id, "start": start, "end": end, "scope": scope},
        undo_name="Claude: clear overrides",
    )


# Audits

async def _collect(tool: str, document: str | None, story_ids: list[int] | None) -> tuple[list, dict]:
    """Fetch audit data a chunk of stories at a time, so big books don't time out."""
    if story_ids:
        data = await bridge.call(tool, {**_doc(document), "story_ids": story_ids})
        return data["stories"], data
    stories, offset, chunk = [], 0, 50
    while True:
        data = await bridge.call(tool, {**_doc(document), "story_offset": offset, "story_limit": chunk})
        stories.extend(data["stories"])
        offset += chunk
        if offset >= data["stories_total"]:
            return stories, data


async def _add_pages(document: str | None, rows: list[dict], key) -> None:
    targets = [key(r) for r in rows]
    if not targets:
        return
    pages = await bridge.call("locate", {**_doc(document), "items": targets})
    for row, (page, name) in zip(rows, pages):
        row["page"] = page
        row["page_name"] = name


@mcp.tool()
async def indesign_audit_rtl(
    story_ids: list[int] | None = None,
    include_info: bool = True,
    limit: int = 100,
    document: str | None = None,
) -> dict:
    """Check every paragraph's right-to-left setup against its actual text:
    - direction (error): Hebrew-dominant paragraph set LTR, or English set RTL
    - composer (error): Hebrew present without a World-Ready composer
    - language (warning): language doesn't match the dominant script
    - overset (warning): story text that doesn't fit its frames
    - bidi_trailing_punctuation / bidi_leading_run (info): runs of the other
      script at a paragraph's edge, where punctuation and word order often go wrong
    - mark_order (warning): letters whose marks aren't in the order Koren fonts
      (and others) need: letter, shin/sin dot, dagesh, nikkud, meteg, trop. This is
      not Unicode's canonical order, so text from Word or normalised text often fails.
      Each issue has mark_order_examples (cluster, code points, what's out of order).
      Table cells aren't included.
    Returns counts by rule, document stats, and up to `limit` issues with pages."""
    from . import audits

    stories, _ = await _collect("paragraphData", document, story_ids)
    issues, stats = audits.analyse_paragraphs(stories, include_info=include_info)
    by_rule = dict(sorted(((r, sum(1 for i in issues if i["rule"] == r)) for r in {i["rule"] for i in issues})))
    shown = sorted(issues, key=lambda i: {"error": 0, "warning": 1, "info": 2}[i["severity"]])[:limit]
    located = [i for i in shown if i.get("paragraph") is not None]
    await _add_pages(document, located, lambda i: [i["story_id"], "p", i["paragraph"]])
    return {"stories_checked": len(stories), "stats": stats, "issues_by_rule": by_rule,
            "issues_total": len(issues), "issues": shown}


@mcp.tool()
async def indesign_audit_fonts(
    story_ids: list[int] | None = None, limit: int = 100, document: str | None = None
) -> dict:
    """Check that every character is actually in the font applied to it, by reading
    the font files' character maps. Catches what InDesign shows as pink
    missing-glyph highlights, such as a Hebrew font without te'amim or a Latin
    font used for Hebrew. Also lists missing fonts and fonts that couldn't be read."""
    from . import audits

    stories, data = await _collect("fontRunData", document, story_ids)
    result = audits.analyse_fonts(stories, data["fonts"])
    gaps = result["missing_glyphs"]
    result["missing_glyphs_total"] = len(gaps)
    result["missing_glyphs"] = gaps[:limit]
    await _add_pages(document, result["missing_glyphs"], lambda g: [g["first"][0], "c", g["first"][1]])
    result["stories_checked"] = len(stories)
    return result


# ===================================================================== phase 3
# Proofing


@mcp.tool()
async def indesign_find_text(
    text: str | None = None,
    grep: str | None = None,
    story_id: int | None = None,
    case_sensitive: bool = True,
    whole_word: bool = False,
    ignore_diacritics: bool = False,
    include_master_pages: bool = False,
    limit: int = 100,
    context: int = 30,
    document: str | None = None,
) -> dict:
    """Find text (or a GREP pattern) in a story or the whole document. Each match
    comes with its story, paragraph index, character index, printed page and
    surrounding context. ignore_diacritics matches pointed and unpointed Hebrew
    (text search only). GREP uses InDesign's syntax, e.g. "\\d+:\\d+" for verse
    references."""
    if not text and not grep:
        raise ToolError("Give text or grep")
    return await bridge.call(
        "findText",
        {**_doc(document), "text": text, "grep": grep, "story_id": story_id, "case_sensitive": case_sensitive,
         "whole_word": whole_word, "ignore_diacritics": ignore_diacritics,
         "include_master_pages": include_master_pages, "limit": limit, "context": context},
    )


@mcp.tool()
async def indesign_compare_with_source(
    story_id: int,
    source_text: str | None = None,
    source_path: str | None = None,
    start: int = 0,
    count: int | None = None,
    mode: Literal["exact", "ignore_teamim", "letters"] = "exact",
    ignore_typographic: bool = True,
    ignore_punctuation: bool = False,
    compare_paragraph_breaks: bool = True,
    include_tables: bool = True,
    limit: int = 100,
    document: str | None = None,
) -> dict:
    """Proof a story (or paragraphs start..start+count) against a source text,
    word by word. Source: inline source_text, or source_path to a .txt, .md or
    .docx file (one paragraph per line).

    mode: "exact" compares letters, nikud and te'amim; "ignore_teamim" ignores
    cantillation (and meteg/paseq); "letters" ignores all Hebrew marks. Marks are
    always compared in canonical order, so the same marks typed in a different
    order count as equal. ignore_typographic treats curly/straight quotes,
    geresh/gershayim vs apostrophes, dashes, maqaf vs hyphen and special spaces
    as equal. Each difference gives the layout and source wording, the layout
    paragraph and printed page, the source line, and for single-word changes a
    letter-by-letter explanation of which marks differ.

    Tables are read in place, cell by cell, row by row (as a .docx source lists
    them); differences inside a table are located at the table's page. Set
    include_tables false to compare running text only."""
    from . import proofing

    try:
        source_paras = proofing.read_source(source_text, source_path)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    data = await bridge.call(
        "storyWithOffsets", {**_doc(document), "story_id": story_id, "start": start, "count": count,
                             "include_tables": include_tables}
    )
    opts = dict(mode=mode, ignore_typographic=ignore_typographic, ignore_punctuation=ignore_punctuation,
                paragraph_breaks=compare_paragraph_breaks)
    layout = proofing.tokenize([(i, t, cell) for i, t, _, cell in data["paragraphs"]], **opts,
                               para_numbers=[n for _, _, n, _ in data["paragraphs"]])
    source = proofing.tokenize([(None, t) for t in source_paras], **opts)
    result = proofing.compare(layout, source, limit=limit)
    located = [d for d in result["differences"] if d["index"] is not None]
    if located:
        pages = await bridge.call("locate", {**_doc(document), "items": [[story_id, "c", d["index"]] for d in located]})
        for d, (page, name) in zip(located, pages):
            d["page"], d["page_name"] = page, name
    result.update(story_id=story_id, layout_paragraphs=f"{data['start']}-{data['paragraphs'][-1][2] if data['paragraphs'] else data['start']}", tables_read=data.get('tables', 0) if include_tables else 0,
                  mode=mode)
    return result


@mcp.tool()
async def indesign_preview_region(
    target: Literal["paragraph", "text", "item", "bounds"],
    story_id: int | None = None,
    paragraph: int | None = None,
    full_width: bool = False,
    text: str | None = None,
    occurrence: int = 1,
    ignore_diacritics: bool = False,
    item_id: int | None = None,
    page: int | None = None,
    bounds: list[float] | None = None,
    resolution: int = 400,
    padding_mm: float = 4,
    max_width_px: int = 1600,
    document: str | None = None,
) -> list:
    """Zoomed, high-resolution crop of part of a page, for inspecting nikud,
    te'amim, kerning and line breaks closely.

    target "paragraph": story_id + paragraph; cropped to the text itself, or to
      the frame's full width with full_width (to judge alignment and the measure).
    target "text": the Nth `occurrence` of `text` (optionally in story_id).
    target "item": a page item by item_id (from indesign_page_items).
    target "bounds": page + bounds [top, left, bottom, right] in document units.
    Text on more than one page is cropped on its first page (the result says so).
    resolution is the render ppi (default 400); the crop is scaled down to at most
    max_width_px wide."""
    from PIL import Image as PILImage

    region = await bridge.call(
        "regionBounds",
        {**_doc(document), "target": target, "story_id": story_id, "paragraph": paragraph, "full_width": full_width, "text": text,
         "occurrence": occurrence, "ignore_diacritics": ignore_diacritics, "item_id": item_id,
         "page": page, "bounds": bounds},
    )
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    stamp = int(time.time() * 1000)
    full = PREVIEW_DIR / f"full-{region['page']}-{stamp}.png"
    await bridge.call("exportPng", {**_doc(document), "page": region["page"], "resolution": resolution,
                                    "spread": False, "path": str(full)})
    if not full.exists():
        full = next(iter(sorted(PREVIEW_DIR.glob(full.stem + "*.png"))))

    # Map document units to pixels using the page's bounds; pad in mm.
    py1, px1, py2, px2 = region["page_bounds"]
    y1, x1, y2, x2 = region["bounds"]
    to_mm = {"MILLIMETERS": 1, "POINTS": 25.4 / 72, "INCHES": 25.4, "INCHES_DECIMAL": 25.4,
             "CENTIMETERS": 10, "PICAS": 25.4 / 6}.get(region["units"], 1)
    pad = padding_mm / to_mm
    with PILImage.open(full) as img:
        w, h = img.size
        sx, sy = w / (px2 - px1), h / (py2 - py1)
        box = (max(0, int((x1 - pad - px1) * sx)), max(0, int((y1 - pad - py1) * sy)),
               min(w, int((x2 + pad - px1) * sx) + 1), min(h, int((y2 + pad - py1) * sy) + 1))
        crop = img.crop(box)
        if crop.width > max_width_px:
            crop = crop.resize((max_width_px, round(crop.height * max_width_px / crop.width)), PILImage.LANCZOS)
        out = PREVIEW_DIR / f"crop-{region['page']}-{stamp}.png"
        crop.save(out)
    full.unlink(missing_ok=True)
    note = (f"Page {region['page']} (printed {region['page_name']}), {target} at {resolution} ppi, "
            f"{crop.width}×{crop.height}px: {out}")
    if region.get("continues_on_next_page"):
        note += " – the text continues on the next page (not shown)"
    if region.get("matches"):
        note += f" – occurrence {occurrence} of {region['matches']}"
    return [note, Image(path=out)]


# ===================================================================== phase 4
# Layout

@mcp.tool()
async def indesign_create_frame(
    kind: Literal["text", "image", "rectangle"] = "text",
    page: int | None = None,
    parent: str | None = None,
    parent_side: str | None = None,
    area: str | None = None,
    bounds: list[float] | None = None,
    text: str | None = None,
    paragraph_style: str | None = None,
    continue_story_id: int | None = None,
    image_path: str | None = None,
    fit: Literal["proportional", "fill", "stretch", "frame_to_content", "center"] | None = None,
    columns: int | None = None,
    gutter: float | None = None,
    inset: float | None = None,
    vertical_justification: Literal["top", "center", "bottom", "justify"] | None = None,
    layer: str | None = None,
    label: str | None = None,
    fill_color: str | None = None,
    stroke_color: str | None = None,
    stroke_weight: float | None = None,
    document: str | None = None,
) -> dict:
    """Create a text frame, image frame or plain rectangle on a page (1-based
    position) or on a parent page (parent name such as "A-Parent", with
    parent_side "left" / "right" for facing parents).

    Position: area "margins" (default), "page", "bleed" or "column:N" (columns
    counted from the reading side, so right to left in a Hebrew-bound book); or
    bounds [top, left, bottom, right] in document units.

    Text frames: `text` may contain {page}, {next_page}, {previous_page},
    {section} (live page numbers / section marker) and {header:Style Name}, a
    running head showing the current paragraph in that style (e.g. the parsha
    name). continue_story_id threads the new frame onto the end of a story
    instead. Image frames place image_path and fit it (default proportional).
    New layers are created on demand. Returns the new item's id."""
    return await bridge.call(
        "createFrame",
        {**_doc(document), "kind": kind, "page": page, "parent": parent, "parent_side": parent_side,
         "area": area, "bounds": bounds, "text": text, "paragraph_style": paragraph_style,
         "continue_story_id": continue_story_id, "image_path": image_path, "fit": fit, "columns": columns,
         "gutter": gutter, "inset": inset, "vertical_justification": vertical_justification, "layer": layer,
         "label": label, "fill_color": fill_color, "stroke_color": stroke_color, "stroke_weight": stroke_weight},
        undo_name=f"Claude: create {kind} frame",
    )



@mcp.tool()
async def indesign_modify_item(
    item_id: int,
    bounds: list[float] | None = None,
    area: str | None = None,
    move_by: list[float] | None = None,
    page: int | None = None,
    columns: int | None = None,
    gutter: float | None = None,
    inset: float | None = None,
    vertical_justification: Literal["top", "center", "bottom", "justify"] | None = None,
    image_path: str | None = None,
    fit: Literal["proportional", "fill", "stretch", "frame_to_content", "center"] | None = None,
    layer: str | None = None,
    label: str | None = None,
    fill_color: str | None = None,
    stroke_color: str | None = None,
    stroke_weight: float | None = None,
    arrange: Literal["front", "back"] | None = None,
    document: str | None = None,
) -> dict:
    """Change a page item (ids from indesign_page_items or indesign_parents):
    resize with bounds or an area ("margins", "page", "bleed", "column:N" on its
    page); move_by [x, y] in document units; page moves it to the same position on
    another page; text-frame columns, gutter, inset and vertical justification;
    replace or refit an image; layer, label, colours, stacking order."""
    return await bridge.call(
        "modifyItem",
        {**_doc(document), "item_id": item_id, "bounds": bounds, "area": area, "move_by": move_by, "page": page,
         "columns": columns, "gutter": gutter, "inset": inset, "vertical_justification": vertical_justification,
         "image_path": image_path, "fit": fit, "layer": layer, "label": label, "fill_color": fill_color,
         "stroke_color": stroke_color, "stroke_weight": stroke_weight, "arrange": arrange},
        undo_name="Claude: modify item",
    )


@mcp.tool()
async def indesign_delete_items(item_ids: list[int], document: str | None = None) -> dict:
    """Delete page items. Deleting a text frame keeps its story's text if the story
    has other frames; deleting a story's only frame deletes its text. One undo
    step restores them all."""
    return await bridge.call("deleteItems", {**_doc(document), "item_ids": item_ids},
                             undo_name="Claude: delete items")


@mcp.tool()
async def indesign_thread_frames(
    item_ids: list[int], action: Literal["link", "unlink"] = "link", document: str | None = None
) -> dict:
    """link: thread text frames in the order given (reading order), so text flows
    from each into the next. Text already in a later frame is appended to the
    story with no separator, so empty frames are best; add a paragraph break first
    if both hold text. unlink: break the thread after each frame given
    (text after it becomes overset)."""
    return await bridge.call("threadFrames", {**_doc(document), "item_ids": item_ids, "action": action},
                             undo_name=f"Claude: {action} frames")


@mcp.tool()
async def indesign_autoflow(
    story_id: int, max_pages: int = 200, parent: str | None = None, document: str | None = None
) -> dict:
    """Fix overset text by adding pages after the story's last frame, each with a
    margin-sized text frame (using the page's columns) threaded on, until the text
    fits or max_pages is reached. New pages use `parent`, or the parent of the
    page they follow. Pages after the story's last page move along."""
    return await bridge.call(
        "autoflow", {**_doc(document), "story_id": story_id, "max_pages": max_pages, "parent": parent},
        undo_name="Claude: autoflow",
    )


@mcp.tool()
async def indesign_pages(
    action: Literal["add", "delete", "move", "duplicate", "apply_parent", "section"],
    from_page: int | None = None,
    to_page: int | None = None,
    after: int | None = None,
    count: int = 1,
    parent: str | None = None,
    start: int | None = None,
    style: Literal["arabic", "roman", "upper_roman", "letters", "upper_letters", "hebrew", "hebrew_biblical"] | None = None,
    prefix: str | None = None,
    marker: str | None = None,
    document: str | None = None,
) -> dict:
    """Page operations. Pages are 1-based positions; `after` 0 means the start.
    - add: `count` pages after `after` (default: at the end), optionally with `parent`
    - delete: from_page..to_page
    - move / duplicate: from_page to after `after`
    - apply_parent: from_page..to_page get `parent` ("[None]" removes it)
    - section: start a numbering section at from_page: `start` number (omit to
      continue numbering), `style` (hebrew / hebrew_biblical for Hebrew letter
      numbering), optional `prefix` and section `marker` text (shown by {section})."""
    return await bridge.call(
        "managePages",
        {**_doc(document), "action": action, "from": from_page, "to": to_page, "after": after, "count": count,
         "parent": parent, "start": start, "style": style, "prefix": prefix, "marker": marker},
        undo_name=f"Claude: pages {action}",
    )


@mcp.tool()
async def indesign_parents(
    action: Literal["list", "create"] = "list",
    name: str | None = None,
    prefix: str | None = None,
    based_on: str | None = None,
    top: float | None = None,
    bottom: float | None = None,
    inside: float | None = None,
    outside: float | None = None,
    columns: int | None = None,
    gutter: float | None = None,
    document: str | None = None,
) -> dict:
    """Parent pages (formerly master pages). list: each parent's pages with side,
    margins (inside/outside), columns, the items on them, what it's based on and
    how many document pages use it (filter with name). create: a new parent
    (prefix e.g. "B", name e.g. "Chapter Opening"), optionally based on another and
    with its own margins and columns. Add running heads and folios to it with
    indesign_create_frame(parent=...)."""
    payload = {**_doc(document), "action": action, "name": name, "prefix": prefix, "based_on": based_on,
               "top": top, "bottom": bottom, "inside": inside, "outside": outside, "columns": columns,
               "gutter": gutter}
    if action == "create":
        return await bridge.call("parents", payload, undo_name=f"Claude: create parent {prefix or ''}-{name or ''}")
    return await bridge.call("parents", payload)


@mcp.tool()
async def indesign_set_margins(
    from_page: int | None = None,
    to_page: int | None = None,
    parent: str | None = None,
    top: float | None = None,
    bottom: float | None = None,
    inside: float | None = None,
    outside: float | None = None,
    columns: int | None = None,
    gutter: float | None = None,
    document: str | None = None,
) -> dict:
    """Set margins and columns on a parent (affects every page using it) or on
    pages from_page..to_page. inside/outside follow the binding, so they're right
    for Hebrew (right-to-left) books too. Existing frames don't move; resize them
    with indesign_modify_item(area="margins") if needed."""
    if not parent and not from_page:
        raise ToolError("Give a parent or from_page")
    return await bridge.call(
        "setMargins",
        {**_doc(document), "parent": parent, "from": from_page, "to": to_page, "top": top, "bottom": bottom,
         "inside": inside, "outside": outside, "columns": columns, "gutter": gutter},
        undo_name="Claude: set margins",
    )


# ===================================================================== phase 5
# Books


@mcp.tool()
async def indesign_book(
    action: Literal["open", "info", "list", "create", "add", "remove", "move", "style_source", "sync",
                    "repaginate", "export_pdf", "save", "close"],
    book: str | None = None,
    path: str | None = None,
    documents: list[str] | None = None,
    document_ref: str | int | None = None,
    position: int | None = None,
    sync: dict | None = None,
    document_refs: list[str | int] | None = None,
    preset: str | None = None,
    save: bool = False,
) -> dict:
    """Manage an InDesign book (.indb). `book` is its name or .indb path (opened if
    needed; may be omitted when exactly one book is open). Documents in the book
    are referred to by name ("Chapter 2.indd") or 1-based position.
    - open / info: the book's documents in order, with page ranges, status and
      which is the style source; list: every open book
    - create: new empty book at `path`; add: append `documents` (.indd paths)
    - remove: take document_ref out of the book (the file is kept)
    - move: document_ref to `position`
    - style_source: make document_ref the style source
    - sync: copy styles etc. from the style source into the other documents (or
      document_refs). `sync` picks what: paragraph_styles, character_styles,
      swatches (default on), object_styles, table_styles, cell_styles, parents,
      text_variables, numbered_lists, cross_reference_formats, toc_styles,
      conditional_text. NOT UNDOABLE and saved into each document: run
      indesign_book_style_report first and get the user's OK.
    - repaginate: renumber pages across the book and update numbers
    - export_pdf: whole book (or document_refs) to `path`, with `preset`
    - save (optionally to `path`), close (save=True to save the book list)."""
    return await bridge.call(
        "bookManage",
        {"action": action, "book": book, "path": path, "documents": documents, "document_ref": document_ref,
         "position": position, "sync": sync, "document_refs": document_refs, "preset": preset, "save": save},
    )


async def _book_documents(book: str | None):
    """Yield (position, document name) for each document in the book, opening
    closed ones without a window and closing them again (unsaved) afterwards."""
    info = await bridge.call("bookManage", {"action": "info", "book": book})
    for doc in info["documents"]:
        opened = await bridge.call("bookOpenDocument", {"book": book, "position": doc["position"]})
        try:
            yield doc, opened["name"]
        finally:
            if opened["opened_here"]:
                await bridge.call("closeDocument", {"name": opened["name"]})


@mcp.tool()
async def indesign_book_find(
    text: str | None = None,
    grep: str | None = None,
    book: str | None = None,
    case_sensitive: bool = True,
    whole_word: bool = False,
    ignore_diacritics: bool = False,
    limit: int = 200,
) -> dict:
    """Find text or a GREP pattern in every document of a book. Matches give the
    document, story, paragraph, printed page and context; totals are per document.
    Closed documents are opened without a window and closed again."""
    if not text and not grep:
        raise ToolError("Give text or grep")
    matches, per_doc, total = [], [], 0
    async for doc, name in _book_documents(book):
        res = await bridge.call("findText", {"document": name, "text": text, "grep": grep,
                                             "case_sensitive": case_sensitive, "whole_word": whole_word,
                                             "ignore_diacritics": ignore_diacritics,
                                             "limit": max(0, limit - len(matches)) or 1, "context": 30})
        total += res["total"]
        per_doc.append({"document": doc["name"], "matches": res["total"]})
        for m in res["matches"]:
            if len(matches) < limit:
                matches.append({"document": doc["name"], **m})
    return {"total": total, "shown": len(matches), "by_document": per_doc, "matches": matches}


@mcp.tool()
async def indesign_book_audit(
    checks: list[Literal["rtl", "fonts", "overrides"]] | None = None,
    book: str | None = None,
    include_info: bool = False,
    limit_per_document: int = 20,
) -> dict:
    """Run the audits on every document in a book: "rtl" (direction, composer,
    language, overset, and with include_info the bidi/mark-order notes), "fonts"
    (missing fonts and glyphs) and "overrides" (local formatting). Default: all
    three. Returns book-wide totals by rule and, per document, its counts and up to
    limit_per_document issues. Drill into a document with the single-document audits."""
    checks = checks or ["rtl", "fonts", "overrides"]
    totals: dict[str, int] = {}
    documents = []
    async for doc, name in _book_documents(book):
        entry: dict = {"document": doc["name"], "page_range": doc["page_range"]}
        if "rtl" in checks:
            r = await indesign_audit_rtl(include_info=include_info, limit=limit_per_document, document=name)
            entry["rtl"] = {"by_rule": r["issues_by_rule"], "issues": r["issues"]}
            for k, v in r["issues_by_rule"].items():
                totals[k] = totals.get(k, 0) + v
        if "fonts" in checks:
            f = await indesign_audit_fonts(limit=limit_per_document, document=name)
            entry["fonts"] = {"missing_fonts": f["missing_fonts"], "missing_glyphs_total": f["missing_glyphs_total"],
                              "missing_glyphs": f["missing_glyphs"]}
            totals["missing_fonts"] = totals.get("missing_fonts", 0) + len(f["missing_fonts"])
            totals["missing_glyphs"] = totals.get("missing_glyphs", 0) + f["missing_glyphs_total"]
        if "overrides" in checks:
            o = await indesign_find_overrides(limit=limit_per_document, document=name)
            entry["overrides"] = {"count": o["overridden"], "truncated": o["truncated"], "items": o["items"]}
            totals["overridden_paragraphs"] = totals.get("overridden_paragraphs", 0) + o["overridden"]
        documents.append(entry)
    return {"documents_checked": len(documents), "totals": totals, "documents": documents}


_STYLE_KEYS = ["based_on", "font", "font_style", "size", "leading", "language", "color", "direction",
               "composer", "justification", "space_before", "space_after", "first_line_indent", "next_style"]


@mcp.tool()
async def indesign_book_style_report(
    book: str | None = None,
    source: str | int | None = None,
    kinds: list[Literal["paragraph", "character"]] | None = None,
) -> dict:
    """Style drift across a book: compares every document's paragraph and character
    styles with the style source (or `source`, a document name or position).
    Reports styles missing from a document, styles only in a document, and styles
    whose settings differ (with both values). Run before a book sync to see what it
    would change; read-only."""
    kinds = kinds or ["paragraph", "character"]
    info = await bridge.call("bookManage", {"action": "info", "book": book})
    if source is None:
        src = next((d for d in info["documents"] if d["style_source"]), info["documents"][0] if info["documents"] else None)
    elif isinstance(source, int):
        src = info["documents"][source - 1]
    else:
        src = next((d for d in info["documents"] if d["name"] == source), None)
    if not src:
        raise ToolError("No style source document found")

    styles: dict[str, dict[str, dict]] = {}
    async for doc, name in _book_documents(book):
        styles[doc["name"]] = {}
        for kind in kinds:
            res = await bridge.call("listStyles", {"document": name, "kind": kind})
            styles[doc["name"]][kind] = {s["name"]: s for s in res["styles"]}

    reference = styles[src["name"]]
    report = []
    for doc_name, by_kind in styles.items():
        if doc_name == src["name"]:
            continue
        entry = {"document": doc_name}
        for kind in kinds:
            ref, mine = reference[kind], by_kind[kind]
            differing = []
            for name in sorted(set(ref) & set(mine)):
                diffs = {k: {"source": ref[name].get(k), "document": mine[name].get(k)}
                         for k in _STYLE_KEYS if ref[name].get(k) != mine[name].get(k)}
                if diffs:
                    differing.append({"style": name, "differences": diffs})
            entry[kind] = {"missing": sorted(set(ref) - set(mine)), "only_here": sorted(set(mine) - set(ref)),
                           "differing": differing}
        entry["in_sync"] = all(not (entry[k]["missing"] or entry[k]["differing"]) for k in kinds)
        report.append(entry)
    return {"style_source": src["name"], "documents": report,
            "all_in_sync": all(e["in_sync"] for e in report)}


# ===================================================================== phase 6
# Importing Word documents

_FONT_NAMES: list[str] | None = None


async def _font_lookup() -> dict[str, list[str]]:
    """InDesign's installed fonts as {family: [styles]} (cached per server run)."""
    global _FONT_NAMES
    if _FONT_NAMES is None:
        _FONT_NAMES = await bridge.call("fontNames", {})
    fams: dict[str, list[str]] = {}
    for n in _FONT_NAMES:
        fam, _, style = n.partition("\t")
        fams.setdefault(fam, []).append(style)
    return fams


def _match_font(word_name: str, fams: dict[str, list[str]]) -> dict:
    """Word names fonts by family, sometimes with the weight folded in
    ("Gibson Light"); InDesign splits family and style ("Gibson", "Light")."""
    if word_name in fams:
        return {"available": True, "indesign_font": word_name, "styles": fams[word_name]}
    words = word_name.split(" ")
    for cut in range(len(words) - 1, 0, -1):
        fam, style = " ".join(words[:cut]), " ".join(words[cut:])
        if fam in fams:
            hit = next((s for s in fams[fam] if s.strip().lower() == style.lower()), None)
            if hit is not None:
                return {"available": True, "indesign_font": fam, "font_style": hit}
            return {"available": False, "note": f"family '{fam}' is installed, but not the style '{style}'",
                    "styles": fams[fam]}
    return {"available": False}


@mcp.tool()
async def indesign_inspect_word(path: str) -> dict:
    """Read a Word .docx before importing it, to plan the InDesign design: page
    size, margins and columns per section; headers and footers with their fields
    ({PAGE}, {STYLEREF "Heading 1"}, {TITLE}); each paragraph style in use with
    its count, based-on chain, its own and effective formatting (fonts, sizes,
    spacing, alignment, direction) and a sample; character styles; direct
    formatting (bold, italic, superscript, right-to-left runs); tables, images,
    Hebrew paragraphs; and every font used, checked against the fonts InDesign
    has (Word's "Gibson Light" is InDesign's Gibson + Light). Read-only; the file
    is never opened in Word or changed."""
    from . import wordimport

    try:
        report = wordimport.inspect_docx(path)
    except (ValueError, KeyError) as exc:
        raise ToolError(str(exc)) from exc
    fams = await _font_lookup()
    report["fonts"] = {name: {"uses": n, **_match_font(name, fams)} for name, n in report["fonts"].items()}
    report["fonts_missing"] = [n for n, v in report["fonts"].items() if not v["available"]]
    return report


@mcp.tool()
async def indesign_define_table_styles(
    cell_styles: list[dict] | None = None,
    table_style: dict | None = None,
    document: str | None = None,
) -> dict:
    """Create or update cell styles and a table style (lengths in document units,
    stroke weights in points).
    cell_styles: [{name, paragraph_style ("Group/Name"), insets {top, bottom,
      left, right}, vertical_justification ("top"|"center"|"bottom"), fill
      (swatch), fill_tint, strokes {top|bottom|left|right: {weight, color, tint}
      or 0 for none}}]. Two cells share an edge: a rule between columns needs the
      same stroke on both cells' facing edges, or the second cell's 0 wins.
    table_style: {name, space_before, space_after, body_cell_style, border: 0 for
      no outer border, rows: 0 / columns: 0 for no inner row/column strokes}."""
    return await bridge.call(
        "defineTableStyles", {**_doc(document), "cell_styles": cell_styles or [], "table_style": table_style},
        undo_name="Claude: define table styles",
    )


@mcp.tool()
async def indesign_import_word(
    path: str,
    paragraph_map: dict[str, str],
    page: int | None = None,
    frame_id: int | None = None,
    character_map: dict[str, str] | None = None,
    formatting: dict | None = None,
    hebrew_style: str | None = None,
    table_style: str | None = None,
    cell_styles: list[str | None] | None = None,
    table_width: Literal["frame", "keep"] = "frame",
    remove_empty_paragraphs: bool = False,
    remove_word_styles: bool = True,
    clear_overrides: bool = True,
    typographers_quotes: bool = False,
    import_images: bool = False,
    autoflow: bool = False,
    autoflow_parent: str | None = None,
    document: str | None = None,
) -> dict:
    """Place a Word (.docx/.doc/.rtf) file and put it onto the document's own
    styles. Define the styles (and table/cell styles, parents) first; run
    indesign_inspect_word to see what the file uses.

    Where: a new margin-sized frame on `page` (default 1), or an empty text
    frame `frame_id`. autoflow adds pages (with autoflow_parent) until it fits.
    paragraph_map: {Word style name: "Group/Style"}. Names match loosely (case,
      Unicode form, InDesign's clash renames such as "Title 2"). Unmapped Word
      styles stay as imported and are listed in the result.
    character_map: {Word character style: "Style" or "[None]"}.
    formatting: run formatting that departs from its Word paragraph style becomes
      character styles before overrides are cleared: {"bold": "Bold", "italic":
      "Italic", "bold_italic": ..., "superscript": ..., "subscript": ...,
      "fonts": {"Segoe UI Symbol": "Symbol"}, "grep": {"\\x{26A0}": "Symbol"}}.
      "fonts" goes by the font InDesign actually used for the run; "grep" styles
      any pattern, whatever font it came in (a safety net for symbols). Anything
      not listed is lost when overrides are cleared (clear_overrides false keeps
      all local formatting).
    hebrew_style: character style for Hebrew inside left-to-right paragraphs.
      Word's separate Hebrew ("complex script") font doesn't survive an import,
      so without this inline Hebrew is set in the paragraph's Latin font.
      No-break spaces are left outside the run (many Hebrew fonts lack them).
    table_style / cell_styles: applied to every table; cell_styles go by column
      (the last repeats). table_width "frame" scales tables to the column width.
      In cells, an unmapped Word style takes the cell style's paragraph style.
    remove_empty_paragraphs: drop blank paragraphs Word used for spacing.
    remove_word_styles: delete the mapped Word styles afterwards (and Word styles
      the import brought in only as unused parents).
    typographers_quotes: off by default, because it turns Hebrew gershayim typed
      as " into ”.
    Two undo steps: the placing, then the style mapping. Check the result with
    indesign_audit_rtl, indesign_audit_fonts, indesign_find_overrides and
    indesign_compare_with_source (which reads table cells too)."""
    from . import wordimport

    placed = await bridge.call(
        "wordPlace",
        {**_doc(document), "path": path, "page": page, "frame_id": frame_id,
         "typographers_quotes": typographers_quotes, "import_images": import_images},
        undo_name="Claude: place Word document",
    )
    available = list(dict.fromkeys(placed["new_paragraph_styles"] + list(placed["styles_in_use"])))
    pmap, p_missing = wordimport.resolve_names(paragraph_map, available)
    cmap, c_missing = wordimport.resolve_names(character_map or {}, placed["new_character_styles"])
    imported_unused = [n for n in placed["new_paragraph_styles"] + placed["new_character_styles"]
                       if n not in pmap and n not in cmap and n not in placed["styles_in_use"]]
    mapped = await bridge.call(
        "wordMap",
        {**_doc(document), "story_id": placed["story_id"], "paragraph_map": pmap, "character_map": cmap,
         "formatting": formatting or {}, "hebrew_style": hebrew_style, "table_style": table_style,
         "cell_styles": cell_styles, "table_width": table_width if (table_style or cell_styles) else "keep",
         "remove_empty_paragraphs": remove_empty_paragraphs, "remove_word_styles": remove_word_styles,
         "clear_overrides": clear_overrides, "imported_unused": imported_unused},
        undo_name="Claude: map Word styles",
    )
    result = {
        "story_id": placed["story_id"], "frame_id": placed["frame_id"], "page": placed["page"],
        "paragraphs": mapped["paragraphs"], "tables": placed["tables"],
        "paragraphs_restyled": mapped["paragraphs_restyled"],
        "character_styles_applied": mapped["character_styles_applied"],
        "hebrew_runs": mapped["hebrew_runs"], "tables_styled": mapped["tables_styled"],
        "empty_paragraphs_removed": mapped["empty_paragraphs_removed"],
        "word_styles_removed": mapped["word_styles_removed"],
        "still_unmapped": mapped["unmapped"],
        "map_keys_not_found": p_missing + c_missing,
        "notes": mapped["notes"],
    }
    if autoflow:
        flowed = await bridge.call(
            "autoflow", {**_doc(document), "story_id": placed["story_id"], "max_pages": 1000, "parent": autoflow_parent},
            undo_name="Claude: autoflow",
        )
        result["autoflow"] = {k: flowed[k] for k in ("pages_added", "last_page", "overset") if k in flowed}
        result["overset"] = flowed.get("overset")
    else:
        result["overset"] = mapped["overset"]
    if result["map_keys_not_found"]:
        result["notes"].append("Some map keys matched no imported style (perhaps unused in the file): "
                               + ", ".join(result["map_keys_not_found"]))
    if result["still_unmapped"]:
        result["notes"].append("Paragraphs in unmapped Word styles kept their Word style and formatting; map "
                               "them and re-import, or restyle them with indesign_apply_paragraph_style.")
    return result


# ===================================================================== phase 7
# Tables of contents


@mcp.tool()
async def indesign_toc(
    action: Literal["list", "define", "create", "update"],
    toc_style: str | None = None,
    title: str | None = None,
    title_style: str | None = None,
    entries: list[dict] | None = None,
    numbered_paragraphs: Literal["full", "numbers_only", "exclude"] | None = None,
    include_hidden_layers: bool | None = None,
    include_book_documents: bool | None = None,
    pdf_bookmarks: bool | None = None,
    run_in: bool | None = None,
    page: int | None = None,
    area: str | None = None,
    bounds: list[float] | None = None,
    frame_id: int | None = None,
    columns: int | None = None,
    gutter: float | None = None,
    book: str | None = None,
    autoflow: bool = False,
    autoflow_parent: str | None = None,
    document: str | None = None,
) -> dict:
    """Tables of contents built with InDesign's own TOC styles, so they stay live:
    Layout > Update Table of Contents (or action "update") refreshes them.
    - list: the TOC styles (with their entries) and the TOCs placed in the document.
    - define: create or change TOC style `toc_style`. title ("" for none) and
      title_style; entries: [{style: heading paragraph style ("Group/Name"),
      format_style: style for the entry (default: the heading's own), level
      (1-based), page_number: "after" | "before" | "none", separator (default
      "^t", a tab: give format styles a right-aligned tab stop, with a leader if
      wanted), page_number_style / separator_style (character styles), sort
      (alphabetical within the level)}]. Giving entries replaces the whole list.
      Also numbered_paragraphs, include_hidden_layers, include_book_documents,
      pdf_bookmarks (default on), run_in. For a Hebrew TOC, give the format styles
      right-to-left direction.
    - create: generate the TOC into a new frame on `page` (area "margins" by
      default, "column:N", "page", or bounds [top, left, bottom, right] in spread
      coordinates), or in place of an empty placeholder text frame `frame_id`
      (keeping its columns, insets, object style and layer). columns / gutter set
      the frame's columns. autoflow adds pages (with autoflow_parent) if it runs
      long. If a TOC of that style already exists it is updated where it is.
    - update: regenerate in place the TOC of `toc_style`, or every TOC in the
      document if none is given (run after edits, reflow or repagination).
    book: a .indb name or path, to build one TOC from every document in the book
      (the document must be in it). A style set to include book documents finds
      its open book by itself on update.
    Results give the entry count against the number of headings found, the
    TOC's text, and whether it is overset. Each call is one undo step."""
    args = {**_doc(document), "toc_style": toc_style, "book": book}
    if action == "list":
        return await bridge.call("tocList", _doc(document))
    if not toc_style and action in ("define", "create"):
        raise ToolError("Give toc_style (the TOC style's name)")
    if action == "define":
        return await bridge.call(
            "tocStyleDefine",
            {**_doc(document), "name": toc_style, "title": title, "title_style": title_style, "entries": entries,
             "numbered_paragraphs": numbered_paragraphs, "include_hidden_layers": include_hidden_layers,
             "include_book_documents": include_book_documents, "pdf_bookmarks": pdf_bookmarks, "run_in": run_in},
            undo_name="Claude: define TOC style",
        )
    if action == "update":
        return await bridge.call("tocUpdate", args, undo_name="Claude: update TOC")
    result = await bridge.call(
        "tocCreate",
        {**args, "page": page, "area": area, "bounds": bounds, "frame_id": frame_id, "columns": columns, "gutter": gutter},
        undo_name="Claude: create TOC",
    )
    if autoflow and result.get("overset"):
        flowed = await bridge.call(
            "autoflow", {**_doc(document), "story_id": result["story_id"], "max_pages": 50, "parent": autoflow_parent},
            undo_name="Claude: autoflow TOC",
        )
        result["autoflow"] = {k: flowed[k] for k in ("pages_added", "last_page", "overset") if k in flowed}
        result["overset"] = flowed.get("overset")
    return result


@mcp.tool()
async def indesign_fix_mark_order(
    story_ids: list[int] | None = None,
    include_tables: bool = True,
    dry_run: bool = True,
    limit: int = 20,
    document: str | None = None,
) -> dict:
    """Put Hebrew marks in the order Koren fonts (and others) need for correct
    layout: letter, shin/sin dot, dagesh (or rafe), nikkud, meteg, trop. Only the
    order of marks on each letter changes; letters, nikkud and trop are untouched,
    so a proof against the source still matches. Covers body text and table cells
    (include_tables). dry_run (default) only reports. Ask before running for real
    on someone's document. A run of marks whose characters carry different
    formatting (e.g. coloured trop) is left alone and reported in mixed_formatting.
    One undo step per 200 paragraphs."""
    from . import audits

    entries, offset, chunk = [], 0, 40
    while True:
        data = await bridge.call("markTexts", {**_doc(document), "story_ids": story_ids or [],
                                               "include_tables": include_tables,
                                               "story_offset": offset, "story_limit": chunk})
        entries.extend(data["entries"])
        offset += chunk
        if offset >= data["stories_total"]:
            break
    fixes, examples, letters, in_tables = [], [], 0, 0
    for sid, t, c, p, text in entries:
        f = audits.mark_order_fixes(text)
        if not f:
            continue
        fixes.append([sid, t, c, p, [list(x) for x in f]])
        letters += len(f)
        in_tables += len(f) if t >= 0 else 0
        for off, old, new in f:
            if len(examples) < limit:
                examples.append({"story_id": sid, "paragraph": p, **({"table": t, "cell": c} if t >= 0 else {}),
                                 "cluster": text[off - 1] + old,
                                 "before": " ".join(f"U+{ord(ch):04X}" for ch in text[off - 1] + old),
                                 "after": " ".join(f"U+{ord(ch):04X}" for ch in text[off - 1] + new),
                                 "context": text[max(0, off - 12):off + len(old) + 12]})
    result = {"paragraphs_checked": len(entries), "paragraphs_out_of_order": len(fixes),
              "letters_out_of_order": letters, "letters_in_tables": in_tables, "dry_run": dry_run,
              "examples": examples}
    if dry_run or not fixes:
        return result
    done = {"letters_fixed": 0, "mismatched": [], "mixed_formatting": []}
    for k in range(0, len(fixes), 200):
        r = await bridge.call("markFix", {**_doc(document), "fixes": fixes[k:k + 200]},
                              undo_name="Claude: fix Hebrew mark order")
        done["letters_fixed"] += r["letters_fixed"]
        done["mismatched"] += r["mismatched"]
        done["mixed_formatting"] += r["mixed_formatting"]
    result.update(done)
    return result


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
