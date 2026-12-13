# Goldstein Press InDesign for Claude

A Claude plugin that lets Claude work in Adobe InDesign on your Windows PC. It bundles an MCP server with a skill that teaches Claude how to use it. Claude can read and edit text, build and apply styles, lay out pages and books, import Word files, generate tables of contents, proof against a source, and check its work through page previews. It's specifically built for publications that mix English with pointed Hebrew (nikkud and te'amim), but has wider applications.

## Install

The repository is private, so you need a GitHub account with access to the Goldstein-Press organisation, signed in on your PC (for example with `gh auth login`).

You also need:
- **Windows**, with **Adobe InDesign** installed.
- **Python 3.11 or later**, from [python.org](https://www.python.org/downloads/windows/), with the `py` launcher (included by default).
- **Claude Code**: the Code tab in the Claude desktop app, or the `claude` command.

In Claude Code, run:

```
/plugin marketplace add Goldstein-Press/goldstein-press-indesign-for-claude
/plugin install goldstein-press-indesign@goldstein-press
```

Then start a new session. The first start sets up a private Python environment for the server, which takes about a minute, and the same happens after each update. If the InDesign tools don't appear the first time, run `/mcp` and reconnect `indesign`, or start a new session.

**Updates:** run `/plugin marketplace update goldstein-press`, or turn on auto-update for the marketplace in `/plugin`. Claude installs a new version only when its version number changes.

**Claude Chat and Cowork:** on a Team or Enterprise plan, an admin can add this repository as an organisation plugin marketplace (synced from GitHub), and members install it from there.

## How it works

- Python talks to InDesign through COM (`InDesign.Application`) and runs ExtendScript with `DoScript`.
- Text crosses the boundary as escaped JSON, so Hebrew, nikud and te'amim arrive exactly as sent. Nothing is Unicode-normalised, because normalisation reorders Hebrew marks.
- **Hebrew mark order.** After each letter, marks must come in this order for correct layout with Koren fonts (and likely others): letter, shin/sin dot, dagesh (or rafe), nikkud, meteg, trop.
  - This is not Unicode's canonical (NFC) order, which puts nikkud before the dagesh and shin dot.
  - `indesign_audit_rtl` reports letters out of order as `mark_order` warnings, in body text only. The rule is `audits.mark_order_problems`.
  - `indesign_fix_mark_order` checks body text and table cells, and reorders the marks with `audits.reorder_marks`.
    - It's a dry run by default.
    - Only the marks move, so a proof against the source still matches.
    - Letters whose marks carry mixed formatting are skipped and reported.
  - The server instructions tell Claude to write Hebrew in this order.
- Every edit is **one named undo step** in InDesign ("Claude: replace paragraph", and so on), so Ctrl+Z reverses a whole call.
- Dialogs are suppressed while a script runs, so missing-font or missing-link warnings can't freeze it.

## Tools (phase 1)

| Tool | What it does |
| --- | --- |
| `indesign_status` | Version and open documents |
| `indesign_open_document`, `indesign_save_document` | Open and save |
| `indesign_create_document` | New document in mm; optional RTL binding, Hebrew defaults and threaded text frames |
| `indesign_document_info` | Pages, binding, stories, styles and font status (paged for large books) |
| `indesign_page_items` | Frames and graphics on a page, with bounds and story ids |
| `indesign_get_story_text` | Paragraphs with style, direction and language (paged) |
| `indesign_set_story_text` | Replace a whole story |
| `indesign_replace_paragraph` | Replace one paragraph, keeping its style |
| `indesign_insert_paragraphs` | Insert before or after a paragraph, optionally with a style |
| `indesign_preview_page` | PNG of a page or spread, returned as an image |
| `indesign_export_pdf` | PDF export with a preset and page range |
| `indesign_execute_script` | Raw ExtendScript escape hatch, as one undo step |

## Tools (phase 2: styles and audits)

| Tool | What it does |
| --- | --- |
| `indesign_list_styles` | Paragraph or character styles with direction, composer, language, font and spacing; optional usage counts |
| `indesign_define_style` | Create or update a style with friendly keys (`direction`, `composer`, `language`, `justification`…), `based_on` and groups |
| `indesign_apply_paragraph_style` | Apply to a paragraph range, optionally clearing overrides |
| `indesign_apply_character_style` | Apply to every match of some text; `ignore_diacritics` matches pointed and unpointed Hebrew |
| `indesign_find_overrides` | Paragraphs whose formatting departs from their style, and which properties differ |
| `indesign_clear_overrides` | Bring paragraphs back to their style |
| `indesign_audit_rtl` | Direction, composer and language checked against each paragraph's actual script, plus overset text and bidi edge cases |
| `indesign_audit_fonts` | Every character checked against the applied font's character map (via fontTools), with pages |

The audits run their rules in Python ([indesign_mcp/audits.py](indesign_mcp/audits.py)). InDesign only supplies the raw data, a batch of stories at a time, so whole books can be audited.

## Tools (phase 3: proofing)

| Tool | What it does |
| --- | --- |
| `indesign_find_text` | Text or GREP search in a story or document; each match has paragraph, page and context; `ignore_diacritics` for Hebrew |
| `indesign_compare_with_source` | Word-by-word comparison of a story (or paragraph range) with a source (inline, .txt, .md or .docx). Modes: `exact`, `ignore_teamim`, `letters`. Explains mark-level differences letter by letter |
| `indesign_preview_region` | High-resolution crop of a paragraph, a matched word, a page item or explicit bounds (default 400 ppi, max 1600 px wide) |

The comparison engine is [indesign_mcp/proofing.py](indesign_mcp/proofing.py). It never changes either text. Marks are put in canonical order, and optionally stripped, only to build comparison keys, so the same marks typed in a different order count as equal.

## Tools (phase 4: layout)

| Tool | What it does |
| --- | --- |
| `indesign_create_frame` | Text, image or rectangle frame on a page or a **parent** page, placed by area (`margins`, `page`, `bleed`, `column:N`) or bounds. Text can include `{page}`, `{next_page}`, `{previous_page}`, `{section}` and `{header:Style}` (running head) |
| `indesign_modify_item` | Resize, move, move to another page, columns, gutter, inset, vertical justification, replace or refit an image, layer, colours, stacking order |
| `indesign_delete_items` | Delete items (one undo step) |
| `indesign_thread_frames` | Link frames in reading order, or break threads |
| `indesign_autoflow` | Add pages with threaded frames until overset text fits |
| `indesign_pages` | Add, delete, move, duplicate pages; apply parents; numbering sections, including Hebrew numbering (`hebrew`, `hebrew_biblical`) |
| `indesign_parents` | List parents (margins, columns, items, usage) or create one based on another |
| `indesign_set_margins` | Margins and columns on a parent or a page range |

**Margins and binding.** InDesign stores facing-page margins as `left`/`right`, but their meaning depends on the binding: `left` is the inside margin in a left-to-right book, `right` is the inside margin in a right-to-left one. The tools take and report `inside`/`outside` and convert ([layout.jsx](indesign_mcp/jsx/layout.jsx), `__insideOutside`). Before 0.4.0, `indesign_create_document` got this wrong for Hebrew-bound books.

**Primary text frames.** If InDesign's defaults create primary text frames, `indesign_create_document` removes them from the new document before adding its own threaded frames.

## Tools (phase 5: books)

| Tool | What it does |
| --- | --- |
| `indesign_book` | Open, create, list, add or remove documents, reorder, set the style source, sync, repaginate, export the book (or chosen documents) to PDF, save, close |
| `indesign_book_find` | Text or GREP search across every document in the book, with per-document counts |
| `indesign_book_audit` | RTL, font and override audits across every document, with book-wide totals |
| `indesign_book_style_report` | Style drift: each document's paragraph and character styles compared with the style source (missing, extra, differing settings) |

The book-wide tools open closed documents without a window and close them again unsaved, one at a time, so memory stays flat on long books. **Book sync is not undoable**, and it saves into each document. Run the style report first.

## Tools (phase 6: Word import)

| Tool | What it does |
| --- | --- |
| `indesign_inspect_word` | Reads a .docx without Word. Reports page set-up per section; headers and footers with their fields; paragraph styles in use, with counts, based-on chains, effective formatting and samples; character styles and direct formatting; tables, images and Hebrew; and every font, checked against InDesign's |
| `indesign_define_table_styles` | Creates or updates cell styles (paragraph style, insets, fill, edge strokes) and a table style |
| `indesign_import_word` | Places a Word file and maps it onto the document's own styles, then clears overrides and removes the Word styles. Formatting worth keeping (bold, italic, superscript, symbol fonts, GREP patterns) becomes character styles first; Hebrew inside English text gets a Hebrew character style. Also applies table and cell styles, removes blank spacer paragraphs and can autoflow |

Lessons from the first real import, a 220-page Chumash commentary, now built into the tool:
- **Word's Hebrew font doesn't come across.** Word's separate complex-script font is lost on import, so inline Hebrew lands in a Latin font with no Hebrew letters. Use `hebrew_style`.
- **Smart quotes are off.** InDesign's typographer's quotes turn Hebrew gershayim typed as `"` into `”`.
- **Style names match loosely.** InDesign can store letters like ḥ in a different Unicode form from Word's name, and it renames clashing styles to names like "Title 2".
- **Removing a character style leaves its look behind.** Its formatting stays as a local override, so the tool clears character overrides afterwards.

`indesign_compare_with_source` now reads tables in place, cell by cell, the way a .docx lists them. Pesukim set in tables are proofed too; `include_tables: false` compares running text only.

## Tools (phase 7: tables of contents)

| Tool | What it does |
| --- | --- |
| `indesign_toc` | Tables of contents made with InDesign's own TOC styles, so they stay live (**Layout › Update Table of Contents** still works). `list` shows the TOC styles and the TOCs placed in the document. `define` creates or changes a TOC style: title, heading styles and the format style for each entry, levels, page-number position, separator and sorting. `create` generates the TOC into a new frame on a page or in place of an empty placeholder frame (keeping its columns), with autoflow if it runs long. `update` regenerates one TOC or every TOC in place. `book` builds one TOC across every document in a .indb |

What the tool takes care of:
- **Grouped styles.** InDesign names a grouped style "Group:Style" in a TOC entry and can't look such entries up by name. The tool takes the usual "Group/Style".
- **The one-entry rule.** A TOC style can never have zero entries, so the tool adds new entries before it removes old ones.
- **Updating.** A TOC story doesn't record which TOC style made it, so "update everything" regenerates each style and removes any TOC that appears where there was none. TOCs the tool creates are labelled with their style.
- **Checking.** Results compare the number of entries with the number of headings found, and say whether the TOC is overset.

**Saving while a dialog is open.** InDesign refuses to save while one of its dialogs is open, and reports "open transactions in process on the database". Saves now wait up to three seconds for the dialog to close, then say what's wrong. `indesign_create_document` also closes its new document if the save fails, so no "Untitled" document is left behind.

Pages are addressed by 1-based position in the document, not by the printed page number. Paragraphs are 0-based within a story.

## Development setup

To work on the server itself, clone the repository and run, in its folder:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

To try your working copy as a plugin, add the folder as a local marketplace: `/plugin marketplace add C:/path/to/this/folder`, then install as above. Otherwise, register the server directly, without the skill:

```powershell
claude mcp add-json --scope user indesign '{"type":"stdio","command":"C:/path/to/this/folder/.venv/Scripts/indesign-mcp.exe","args":[]}'
```

Start a new Claude Code session afterwards: running sessions don't pick up new servers.

### How the plugin is put together

| File | Purpose |
| --- | --- |
| `.claude-plugin/plugin.json` | Plugin name and **version** |
| `.claude-plugin/marketplace.json` | Makes this repository its own marketplace (`goldstein-press`) |
| `.mcp.json` | Starts the server: `py -3 launch.py` |
| `launch.py` | On first run, and whenever the code changes, builds a private environment (in `~/.cache/goldstein-press-indesign`, or the plugin data folder) and installs the server into it, then runs it |
| `hooks/hooks.json` | Builds that environment at session start, so the first MCP start doesn't time out |
| `skills/goldstein-press-indesign-mcp/` | The skill |

### Releasing an update

1. Make the change and run the tests.
2. Bump the version everywhere at once:
   ```powershell
   .\.venv\Scripts\python.exe -m tools.bump_version 0.7.1
   ```
   This updates `pyproject.toml`, `plugin.json` and `marketplace.json`. Users get an update only when the version changes.
3. Commit and push. Users get it on their next marketplace update.

**Which InDesign?** `InDesign.Application` currently opens **InDesign 2026**. To use 2027, add `"env": {"INDESIGN_PROGID": "InDesign.Application.2027"}` to the server entry.

## Using a development checkout in Claude Chat (desktop app)

The server drives InDesign on the local PC, so it can't run as a claude.ai web connector. A development checkout can be installed in the Claude desktop app's Chat as a **Desktop Extension**.

1. Build the extension:
   ```
   .venv\Scripts\python.exe -m mcpb.build
   ```
   This writes `goldstein-press-indesign.mcpb`.
2. In Claude, go to **Settings → Extensions → Advanced settings → Install Extension…**, pick the file, and confirm. You can also double-click the file.
   - The project folder setting defaults to this folder.
3. In a new chat, "Goldstein Press InDesign" appears in the tools menu.

The extension is a thin wrapper: it runs this project's own `.venv`, so code changes take effect after restarting Claude. Rebuild and reinstall only when tools are added or renamed, so the listing stays current.

The skill installs separately: zip `skills/goldstein-press-indesign-mcp` with its folder at the root of the zip, then upload it under **Settings → Capabilities → Skills**.

## Testing

With InDesign installed (the test starts it if needed):

```powershell
.\.venv\Scripts\python.exe -m tests.phase7_test --all
```

This runs everything, in about 35 seconds and 193 checks:
- the phase 1 smoke test
- the phase 2 checks
- the comparison unit tests (`tests.test_proofing`, which need no InDesign)
- the phase 3 checks
- the phase 4 layout checks, which build `samples/layout-rtl.indd` and `samples/layout-ltr.indd`
- the phase 5 book checks, which build a three-chapter Hebrew book in `samples/book/`
- the phase 6 Word import checks, which write `samples/word-import.docx` by hand and import it
- the phase 7 TOC checks, which build `samples/toc-test.indd` and a two-chapter Hebrew book in `samples/toc-book/`.

Leave off `--all` to run only phase 7. Don't run two test runs at once, because they share sample files. Phase 2 seeds known problems: Hebrew set left to right, English set right to left, the wrong composer, trailing Latin punctuation, and a Latin-only font on Hebrew. It then checks that each audit finds them and reports nothing in the clean paragraphs.

The test builds `samples/mixed-sample.indd` (A5, right-to-left binding) with pointed Hebrew, English, and paragraphs that mix the two directions. It checks:

- exact code-point round-trips, including marks in non-canonical order
- that edits keep paragraph styles
- RTL and LTR direction, language and font status
- previews, PDF export and error reporting.

## Known limits

- **Windows only**, because it depends on COM. A Mac version would use AppleScript's `do script` instead.
- `indesign_set_story_text` discards local formatting. Prefer the paragraph-level tools on styled text.
- Without a `paragraph_style`, inserted paragraphs inherit a neighbour's style, **including its direction**. Give a style when inserting English beside Hebrew or the reverse.

## Status and gaps

Done: core, styles and audits, proofing, layout, books (phases 1–5), Word import (phase 6) and tables of contents (phase 7).

Not yet covered by dedicated tools: table editing beyond styles, footnote settings, anchored objects, text wrap, object styles, and indexes. Use `indesign_execute_script` for these until there's demand for a proper tool.
