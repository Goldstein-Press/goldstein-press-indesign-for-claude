---
name: goldstein-press-indesign-mcp
description: Work in Adobe InDesign through the Goldstein Press InDesign MCP server (tools named indesign_*) — creating, editing, proofing, restyling and laying out documents, especially Goldstein Press publications that mix English (left to right) with Hebrew (right to left, often with nikud or te'amim). Use whenever the user asks to do anything in InDesign or with an .indd/.idml file, to check or fix Hebrew direction, composer, language or fonts in a layout, to apply or build paragraph and character styles, to proof text in a layout against a source, or to export page previews or PDFs — even if they don't mention the MCP.
---

# Goldstein Press InDesign MCP

This plugin's MCP server drives InDesign on the user's own Windows PC through COM. It needs Windows, InDesign and Python 3.11+ (the `py` launcher). The first start after installing or updating takes about a minute while it sets itself up. If no `indesign_*` tools are loaded, say so: the usual causes are a session that predates the install (start a new one), no `py` launcher, or a first start that timed out (reconnect the server, or start a new session).

## Addressing things

- **Documents** by name (`mixed-sample.indd`); omit to use the active document.
- **Pages** by 1-based *position* in the document, not the printed page number. Results include `page_name` (the printed number) where it matters: quote that one to the user.
- **Stories** by id, from `indesign_document_info` or `indesign_page_items`. The main text of a book is usually the story with the most characters.
- **Paragraphs** by 0-based index within a story. Indexes shift after inserts and splits, so re-read before a second edit further down.

## Working pattern

1. **Orient.** `indesign_status`, then `indesign_document_info` (styles, stories, fonts and their status). For a large book, page through stories with `story_offset` and read text with `start`/`count`. Don't pull a whole book into context.
2. **Audit before editing**, whenever the task touches Hebrew or styles: `indesign_audit_rtl`, `indesign_audit_fonts` and `indesign_find_overrides`. Report errors first, then warnings. Info items are prompts to look at the preview, not defects.
3. **Edit through styles**, not local formatting. Check what exists with `indesign_list_styles`, create or adjust with `indesign_define_style`, then apply. Use `indesign_clear_overrides` to bring stray formatting back in line, but only after the user agrees: overrides are sometimes deliberate.
4. **Look at the result.** After any layout or text change, call `indesign_preview_page`: 100 ppi for layout, 200–300 ppi to inspect nikud, te'amim or tight typography. Bidi problems (punctuation on the wrong side, misordered words) only show in the preview.
5. **Save only when asked**, or at the end of an agreed task. Every edit is already one named undo step in InDesign ("Claude: …"), so the user can step back through Claude's changes with Ctrl+Z.

## Hebrew rules (don't break these)

- **Never normalise Hebrew text** (no NFC/NFD, no "cleaning" of marks). Pass it through exactly as given or as read. The server preserves code points; normalisation reorders marks.
- **Mark order.** After each letter, marks must come in this order, or Koren fonts (and likely others) lay them out wrongly:
  1. letter
  2. shin/sin dot
  3. dagesh (or rafe)
  4. nikkud
  5. meteg
  6. trop.

  For example, שָּׁ֑ is ש + shin dot + dagesh + qamats + etnahta. This is **not** Unicode's canonical order: NFC puts the nikkud before the dagesh and the shin dot. That's another reason never to normalise.
  - Write any Hebrew you supply (replacements, insertions, scripts) in this order.
  - `indesign_audit_rtl` flags letters out of order as `mark_order` warnings, with examples. It skips table cells.
  - **`indesign_fix_mark_order`** checks body text *and* table cells and puts the marks in order. It's a dry run by default, so run it that way first, report the counts, and ask the user before running it with `dry_run: false`.
    - Only the order of marks changes, so `indesign_compare_with_source` against the original still matches exactly.
    - A letter whose marks carry different formatting (e.g. coloured trop) is skipped and listed in `mixed_formatting`.
  - Text from Word is usually out of order. After a Word import, run the dry run. A 220-page Chumash commentary had over 2,000 letters out of order, most of them in pasuk tables.
- A Hebrew paragraph needs **all three**: direction `rtl`, composer `world-ready`, language `Hebrew`. An English paragraph containing Hebrew words still needs a World-Ready composer. `indesign_audit_rtl` checks all of this.
- When inserting paragraphs, **pass `paragraph_style`**. Otherwise new paragraphs inherit a neighbour's style *and direction*, so English inserted after Hebrew is set right to left.
- Searching Hebrew: `indesign_apply_character_style` matches exactly by default, so an unpointed query misses pointed text. Use `ignore_diacritics: true` to match both.
- **Fonts:** not every Hebrew font has te'amim, and Latin fonts often have no Hebrew. `indesign_audit_fonts` reads the font files and lists every character the applied font can't draw, with its page.
- For mixed-direction trouble inside one paragraph, the fixes are, in order of preference: the right paragraph style; a character style with `character_direction`; or, as a last resort, an invisible direction mark (U+200F RLM after Latin text in a Hebrew paragraph, U+200E LRM for the reverse), inserted via `indesign_replace_paragraph`.

## Proofing

- **Against a source:** use `indesign_compare_with_source` with the user's source (`source_path` for a .docx, .txt or .md file, or `source_text`). Don't eyeball long texts yourself. Choose the mode to suit the job:
  - `exact`: letters, nikud and te'amim
  - `ignore_teamim`: when the source has no cantillation
  - `letters`: when the source is unpointed.

  Marks typed in a different order count as equal. Quote, dash and maqaf variants are ignored unless `ignore_typographic: false`.
- **Big jobs:** compare a chapter at a time (`start`/`count`) against the matching part of the source. A whole book in one call is slow, and the report is hard to read.
- **Reporting:** group results by type: changed, missing from layout, extra in layout, paragraph breaks. Quote layout and source wording, the printed page and the source line. For pointed words, pass on the letter-by-letter explanation (for example "letter 2 (פ): source has tsere; layout has segol").
- **Then look:** for any mark-level difference, or when the user asks to check nikud or te'amim, call `indesign_preview_region` (target `text` or `paragraph`, 400–600 ppi) and look at the crop before giving a verdict. Collisions and misplaced marks are only visible there.
- **Finding things:** `indesign_find_text` gives every occurrence with paragraph, page and context. Use `ignore_diacritics` to catch pointed and unpointed forms, and `grep` for patterns such as verse references.
- **Sacred text:** don't silently "fix" spelling in Tanach, liturgy or rabbinic quotations. Flag it and let the user decide. Only edit after they agree, with `indesign_replace_paragraph`.
- **Know your limits:** mark-level accuracy (which vowel, which ta'am) is where Claude is weakest without a source. Treat yourself as a second reader for pointed text, and say so when the stakes are high. With a source, the comparison tool is exact.
- If they're installed, apply Goldstein Press house style through the `goldstein-press-styleguide` skill (divine names, honorifics), transliteration through `goldstein-press-transliterator`, and translation choices through `goldstein-press-translator`.

## Editing tools at a glance

| Need | Tool |
| --- | --- |
| Replace one paragraph, keeping its style | `indesign_replace_paragraph` (newlines split it into several paragraphs with the same style) |
| Add paragraphs | `indesign_insert_paragraphs` with `paragraph_style` |
| Replace a whole story | `indesign_set_story_text`. This **loses local formatting and character styles**, so prefer paragraph edits on styled text |
| Word file into a designed document | `indesign_inspect_word`, then `indesign_import_word` (see below), then `indesign_fix_mark_order` |
| Table of contents | `indesign_toc` (see "Tables of contents" below) |
| New document | `indesign_create_document` (mm; `right_to_left: true` for a Hebrew-bound book, which sets RTL binding and Hebrew defaults on [Basic Paragraph]) |
| Anything else | `indesign_execute_script` (see below) |

## Layout

- **Orient first.** `indesign_document_info` lists parents, layers and numbering sections. `indesign_parents` shows each parent's margins (as inside/outside), columns and items. `indesign_page_items` shows a page's items.
- **Margins follow the binding.** Use `inside`/`outside` and the tools handle Hebrew books. In a right-to-left book, page 1 is a left-hand page and the spine is on its right. Never reason about left/right margins by hand.
- **Placing frames.** Use `area` ("margins", "page", "bleed", "column:N") rather than calculating coordinates. In RTL books `column:1` is the rightmost column. Explicit bounds are `[top, left, bottom, right]` in document units (usually mm).
- **Running heads and folios belong on parents.** Put them there with `indesign_create_frame(parent="A-Parent", parent_side="left"|"right", ...)`, never on individual pages.
  - **Page number tokens:** `{page}` is the folio; `{next_page}` and `{previous_page}` give continuation lines; `{section}` is the section marker.
  - **Running heads:** `{header:Style Name}` shows the current heading in that style (for example the parsha name).
- **Hebrew page numbers:** `indesign_pages(action="section", from_page=1, start=1, style="hebrew_biblical")`, or `"hebrew"`. Use a separate section with `roman` for front matter.
- **Overset text:** `indesign_autoflow` adds pages with threaded frames until it fits. Tell the user how many pages it added; pages after the story move along.
- **Threading:** `indesign_thread_frames` links frames in reading order. A frame that already holds text gets that text appended with no separator, so thread empty frames.
- **Check each change.** After any layout change, preview the affected spread (`indesign_preview_page(spread=True)`) and look at it: margins at the spine, page order, running heads, nothing overset.
- **Ask before destroying.** Deleting pages or items can destroy content. Name exactly what will go and get the user's OK first, even though one Ctrl+Z undoes it.

## Importing and recreating Word documents

Use the Word tools rather than placing the file by hand.

1. **`indesign_inspect_word(path)`**: read this first. It gives:
   - page size, margins and columns per section
   - headers and footers with their fields (`{PAGE}`, `{STYLEREF "Heading 1"}`)
   - each paragraph style in use, with its count, based-on chain, effective formatting and a sample
   - character styles and direct formatting, tables, and Hebrew paragraphs
   - every font, checked against InDesign's (Word's "Gibson Light" is InDesign's Gibson + Light), with `fonts_missing`.
2. **Design before importing.**
   - Make a document (`indesign_create_document`) and a style system: one Base style, everything else based on it, in groups (`indesign_define_style`).
   - Make table and cell styles with `indesign_define_table_styles`. Two cells share an edge, so a rule between columns needs the stroke on both facing edges.
   - Make parents with running heads and folios (`indesign_parents`, then `indesign_create_frame` with `{header:Group/Style}` and `{page}`).
   - Font quirks: some style names are odd (Gibson's regular weight is `"Regular "` with a trailing space), and fonts with a single style may need the full name (`"MFT KorenTanakh\tBold"`).
   - For a substitute font, tell the user which and why.
3. **`indesign_import_word`** places the file into a margin frame on `page` (or an empty `frame_id`) and maps it onto the design:
   - `paragraph_map`: Word name → "Group/Style". Names match loosely: case, Unicode form, and clash renames such as "Title 2".
   - `character_map`, with `"[None]"` for styles such as Hyperlink.
   - `formatting`, for run formatting worth keeping as character styles: `bold`, `italic`, `superscript`, `fonts`, plus `grep` as a safety net for symbols, e.g. `{"\\x{26A0}": "Symbol"}`.
   - `hebrew_style`: always give this when the file has Hebrew inside English text, because Word's Hebrew font doesn't survive an import.
   - `table_style` / `cell_styles` (applied by column), `remove_empty_paragraphs`, `autoflow` with `autoflow_parent`.
   - Typographer's quotes stay off, so Hebrew gershayim typed as " aren't curled.
   - Read `still_unmapped`, `map_keys_not_found` and `notes` in the result, and act on them.
4. **Restructure.** Move front matter into its own frames: `characters.itemByRange(a, b).move(LocationOptions.AT_END, frame.parentStory)` via `indesign_execute_script`, moving from the end backwards. Apply an Opener parent to each chapter's first page.
5. **Generate a live contents** with `indesign_toc` (see below).
6. **Verify:**
   - Run `indesign_audit_rtl`, `indesign_audit_fonts` and `indesign_find_overrides`; all should be clean.
   - Run `indesign_compare_with_source` against the .docx. It reads table cells in place, so pesukim are proofed too.
   - Look at spreads. Region previews take bounds in **spread** coordinates, so a recto page starts at x = page width.

## Tables of contents

Always use `indesign_toc`. It builds on InDesign's own TOC styles, so the result stays live and the user can update it from the Layout menu. Never type out or paste a contents by hand.

1. **Look first.** `action="list"` shows the TOC styles and any TOCs already placed. Update an existing TOC rather than making a second one.
2. **Design the entry styles.** Make the format styles in a group such as "Contents".
   - Give them a right-aligned tab stop at the column width, with a "." leader if wanted, because the default separator is a tab (`^t`).
   - For Hebrew TOCs, make the format styles right to left.
3. **Define:** `action="define"`, giving `toc_style`, `title` ("" for none), `title_style`, and `entries` `[{style: "Headings/Parsha", format_style: "Contents/TOC Parsha", level: 1}, ...]`. Optional per entry: `page_number` "after" / "before" / "none", `separator`, `page_number_style`, `sort`. Giving entries replaces the whole list. Use "Group/Style" names: the tool handles InDesign's "Group:Style" form.
4. **Create:** `action="create"`, placing it either:
   - on `page` (margins, `area="column:N"`, or `bounds`, with `columns`), or
   - into an empty placeholder frame with `frame_id`. The placeholder's columns, insets, object style and layer are kept.

   `autoflow=True` adds pages if the TOC runs long. Adding pages moves the body's page numbers, so run `update` afterwards.
5. **Check the result.** `entries` should equal `headings_found`; read `note` if they differ. Also check `overset`, and preview the page.
6. **After edits, reflow or repagination:** run `action="update"`, with `toc_style` or without to update every TOC.
7. **Books:** pass `book` to build one TOC across every chapter, after `indesign_book(action="repaginate")`. A style set to include book documents finds its book again by itself on update.

## Books (.indb)

Large publications are usually an InDesign book: one document per chapter or parsha.

- **Orient.** `indesign_book(action="open", book="<path>.indb")` lists the documents in order, with page ranges, which are open, and which is the style source. Refer to documents by name or position.
- **Book-wide checks.** Use `indesign_book_find` and `indesign_book_audit` rather than opening chapters one by one. They open closed chapters without a window and close them again unsaved.
  - Report book-wide totals first, then the chapters with problems.
  - Drill into one chapter with the single-document tools (`document="<chapter>.indd"`). That chapter must be open: use `indesign_open_document`.
- **Style drift.** Run `indesign_book_style_report` to see which chapters' styles differ from the style source, what differs, and which styles are missing or exist only in one chapter.
- **Sync with care.** `indesign_book(action="sync")` is **not undoable** and saves into every chapter. Show the user the drift report and get their explicit OK before syncing. Default sync covers paragraph styles, character styles and swatches; parents and the rest are opt-in.
- **Pagination.** After adding, removing or reordering chapters, or changing page counts, run `indesign_book(action="repaginate")` and check the page ranges continue.
- **PDF export.** `indesign_book(action="export_pdf")` exports the whole book, or chosen chapters, to one PDF.
- **Proofing a book.** Proofing against a source still works chapter by chapter: open the chapter, then use `indesign_compare_with_source` with that chapter's part of the source.

## The script escape hatch

`indesign_execute_script` runs ExtendScript inside InDesign as one undo step.

- **The language is ES3**: no `let`, no arrow functions, no `JSON`, no `Array.map`.
- `code` is a function body. `return` plain data. `args` holds what you pass in.
- Helpers: `__doc(args)` (document, honouring `args.document`), `__story(doc, id)`, `__page(doc, n)`.
- **Gotchas:**
  - `paragraphs.itemByRange()` gives one merged text object, so index paragraphs one by one.
  - `everyItem().prop` gives fast arrays.
  - `findText()` on a range returns nested arrays.
- **Reset find preferences.** Always reset `app.findTextPreferences = NothingEnum.NOTHING` before and after a search.
- **Saving fails while InDesign has a dialog open.** The error reads "open transactions in process on the database". Use the `__save(doc, file)` helper, which waits for the dialog and then says so plainly. If a save tool reports a dialog is open, ask the user to close it.

Use it for one-off jobs. If the user keeps needing the same script, suggest adding a proper tool to the server.

## Not built yet

Not covered by tools yet: editing tables beyond styling them, footnote settings, anchored objects, text wrap, object styles, and indexes.

For those, use `indesign_execute_script` and check the preview. If the user needs one regularly, suggest adding a proper tool.
