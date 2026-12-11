"""Phase 6 test: Word import.

Writes samples/word-import.docx by hand (no Word needed), with the cases that
broke the first real import: a style name with a decomposed ḥ, bold, italic,
superscript and a ⚠ in Segoe UI Symbol, inline Hebrew next to a no-break space,
a straight quote in תשפ"ז, a two-column pasuk table with te'amim, blank spacer
paragraphs, an unmapped style and an unused parent style. Then inspects it,
imports it onto a designed style set, and checks the result.

Run:  .venv\\Scripts\\python.exe -m tests.phase6_test          (phase 6 only)
      .venv\\Scripts\\python.exe -m tests.phase6_test --all    (phases 1-6)
"""

import asyncio
import sys
import zipfile

from indesign_mcp import server
from tests.smoke_test import SAMPLES, check

DOCX = SAMPLES / "word-import.docx"
INDD = SAMPLES / "word-import.indd"
NAME = INDD.name
PASUK = "וַתִּירֶ֤אןָ הַֽמְיַלְּדֹת֙ אֶת־הָ֣אֱלֹהִ֔ים"
TANAH = "Tanaḥ - Hebrew"          # decomposed on purpose; the map uses precomposed ḥ

W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def _run(text, rpr=""):
    space = ' xml:space="preserve"' if text != text.strip() else ""
    return f"<w:r>{'<w:rPr>' + rpr + '</w:rPr>' if rpr else ''}<w:t{space}>{text}</w:t></w:r>"


def _p(style, *runs, bidi=False):
    ppr = (f'<w:pStyle w:val="{style}"/>' if style else "") + ("<w:bidi/>" if bidi else "")
    return f"<w:p>{'<w:pPr>' + ppr + '</w:pPr>' if ppr else ''}{''.join(runs)}</w:p>"


def build_docx():
    styles = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles {W_NS}>
 <w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/>
  <w:rPr><w:rFonts w:ascii="Newsreader" w:hAnsi="Newsreader" w:cs="Koren Siddur"/><w:sz w:val="24"/></w:rPr></w:style>
 <w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/>
  <w:rPr><w:rFonts w:ascii="Gibson Light" w:hAnsi="Gibson Light"/><w:b/><w:sz w:val="48"/></w:rPr></w:style>
 <w:style w:type="paragraph" w:customStyle="1" w:styleId="UnusedParent"><w:name w:val="Unused Parent"/><w:basedOn w:val="Normal"/>
  <w:rPr><w:i/></w:rPr></w:style>
 <w:style w:type="paragraph" w:customStyle="1" w:styleId="Teaser"><w:name w:val="Teaser"/><w:basedOn w:val="UnusedParent"/>
  <w:rPr><w:rFonts w:ascii="Nonexistent Font Pro" w:hAnsi="Nonexistent Font Pro"/><w:i w:val="0"/></w:rPr></w:style>
 <w:style w:type="paragraph" w:customStyle="1" w:styleId="OddStyle"><w:name w:val="Odd Style"/><w:basedOn w:val="Normal"/></w:style>
 <w:style w:type="paragraph" w:customStyle="1" w:styleId="TanahHebrew"><w:name w:val="{TANAH}"/><w:basedOn w:val="Normal"/>
  <w:pPr><w:bidi/></w:pPr><w:rPr><w:rFonts w:ascii="MFT KorenTanakh" w:hAnsi="MFT KorenTanakh" w:cs="MFT KorenTanakh"/><w:sz w:val="28"/></w:rPr></w:style>
 <w:style w:type="paragraph" w:customStyle="1" w:styleId="TanahEnglish"><w:name w:val="Tanah translated - English"/><w:basedOn w:val="Normal"/></w:style>
 <w:style w:type="character" w:customStyle="1" w:styleId="FamilyEdition"><w:name w:val="Family Edition"/>
  <w:rPr><w:rFonts w:ascii="Gibson" w:hAnsi="Gibson"/><w:sz w:val="40"/></w:rPr></w:style>
 <w:style w:type="character" w:styleId="Hyperlink"><w:name w:val="Hyperlink"/><w:rPr><w:color w:val="467886"/><w:u w:val="single"/></w:rPr></w:style>
</w:styles>"""
    body = "".join([
        _p("Heading1", _run("Shemōs "), _run("(Family Edition)", '<w:rStyle w:val="FamilyEdition"/>')),
        _p(None),   # spacer
        _p("Teaser", _run("A short teaser before the pasuk.")),
        "<w:tbl><w:tblPr><w:tblW w:w=\"0\" w:type=\"auto\"/></w:tblPr><w:tblGrid><w:gridCol w:w=\"3600\"/><w:gridCol w:w=\"3600\"/></w:tblGrid><w:tr>"
        f"<w:tc>{_p('TanahHebrew', _run(PASUK, '<w:rtl/>'), bidi=True)}</w:tc>"
        f"<w:tc>{_p('TanahEnglish', _run('And the midwives feared G-d.'))}</w:tc></w:tr></w:tbl>",
        _p(None, _run("The Tōro says "), _run("אֶת־הָאֱלֹהִים", "<w:rtl/>"), _run(", and this is "),
           _run("bold", "<w:b/>"), _run(" and "), _run("italic", "<w:i/>"), _run(" in the 19"),
           _run("th", '<w:vertAlign w:val="superscript"/>'), _run(" century "),
           # Word writes a symbol font for every script, as in real documents
           _run("⚠", '<w:rFonts w:ascii="Segoe UI Symbol" w:hAnsi="Segoe UI Symbol" w:eastAsia="Segoe UI Symbol" w:cs="Segoe UI Symbol"/>'),
           _run(" and again ⚠"), _run(".")),
        _p(None),   # spacer
        _p(None, _run("December 2026 | "), _run('כסלו תשפ"ז', "<w:rtl/>"), _run(" | Goldstein Press | "),
           _run("גאלדשטיין דרוקעריי", "<w:rtl/>"), _run(" | "), _run("link", '<w:rStyle w:val="Hyperlink"/>')),
        _p("OddStyle", _run("A paragraph in a style nobody mapped.")),
        '<w:sectPr><w:pgSz w:w="10080" w:h="14400"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="709" w:footer="709" w:gutter="0"/></w:sectPr>',
    ])
    document = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document {W_NS}><w:body>{body}</w:body></w:document>'
    ct = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
 <Default Extension="xml" ContentType="application/xml"/>
 <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
 <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>"""
    rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
 <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""
    doc_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
 <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>"""
    DOCX.unlink(missing_ok=True)
    with zipfile.ZipFile(DOCX, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", document)
        z.writestr("word/styles.xml", styles)
        z.writestr("word/_rels/document.xml.rels", doc_rels)


def mark_order_checks():
    import unicodedata
    from indesign_mcp.audits import mark_order_problems as mop
    koren = "\u05E9\u05C1\u05BC\u05B8\u05BD\u0591"   # shin, shin dot, dagesh, qamats, meteg, etnahta
    check("mark order: Koren order passes", mop(koren)[0] == 0, mop(koren))
    check("mark order: NFC (Unicode) order is flagged", mop(unicodedata.normalize("NFC", koren))[0] == 1)
    check("mark order: vowel before dagesh flagged", mop("\u05D1\u05B0\u05BC")[1][0]["problem"] == "nikkud before dagesh")
    check("mark order: trop before meteg flagged", mop("\u05D0\u05B8\u0591\u05BD")[1][0]["problem"] == "trop before meteg")
    check("mark order: test pasuk is in Koren order", mop(PASUK)[0] == 0, mop(PASUK))


async def mark_order_fix_checks():
    import unicodedata
    from indesign_mcp.audits import reorder_marks
    body = unicodedata.normalize("NFC", PASUK)          # Unicode order, as Word often gives
    cell = unicodedata.normalize("NFC", "שָּׁ֑מַיִם")
    made = await server.indesign_execute_script(r'''
        var d = __doc(args), pg = d.pages.add();
        var f = pg.textFrames.add({geometricBounds: [30, 200, 120, 330]});
        f.parentStory.contents = args.body + "\r";
        var tb = f.parentStory.insertionPoints[-1].tables.add({bodyRowCount: 1, columnCount: 1});
        tb.cells[0].contents = args.cell;
        f.parentStory.insertionPoints[-1].contents = "\r" + args.body;
        // colour the etnahta-like trop on the last paragraph's first marked letter cluster
        var last = f.parentStory.paragraphs[-1], ch = last.characters;
        for (var i = 0; i < ch.length; i++) if (ch[i].contents == "\u05BC") { ch[i].fillColor = d.colors.itemByName("Rule"); break; }
        return {story: f.parentStory.id};''', undo_name="test: mark order text", args={"document": NAME, "body": body, "cell": cell})
    sid = made["story"]
    dry = await server.indesign_fix_mark_order(story_ids=[sid], document=NAME)
    check("fix mark order: dry run finds body and table letters",
          dry["letters_out_of_order"] >= 5 and dry["letters_in_tables"] == 1 and "letters_fixed" not in dry, dry)
    res = await server.indesign_fix_mark_order(story_ids=[sid], dry_run=False, document=NAME)
    check("fix mark order: fixed all but the mixed-formatting letter",
          res["letters_fixed"] == res["letters_out_of_order"] - 1 and len(res["mixed_formatting"]) == 1 and not res["mismatched"], res)
    t = await server.indesign_execute_script(r'''
        var s = __story(__doc(args), args.sid);
        return {p0: s.paragraphs[0].contents, cell: s.tables[0].cells[0].texts[0].contents};''', undo_name="", args={"document": NAME, "sid": sid})
    check("fix mark order: body text now in Koren order, nothing else changed", t["p0"].rstrip("\r") == reorder_marks(body)
          and sorted(t["p0"].rstrip("\r")) == sorted(body), t["p0"])
    check("fix mark order: table cell fixed", t["cell"] == reorder_marks(cell), t["cell"])
    again = await server.indesign_fix_mark_order(story_ids=[sid], document=NAME)
    check("fix mark order: only the coloured letter is left", again["letters_out_of_order"] == 1, again)


async def main():
    mark_order_checks()
    await server.indesign_execute_script(
        "var d = app.documents.itemByName(args.n); if (d.isValid) d.close(SaveOptions.NO); return null;",
        undo_name="", args={"n": NAME})
    build_docx()

    # ---- inspect
    info = await server.indesign_inspect_word(str(DOCX))
    names = {s["name"]: s["paragraphs"] for s in info["paragraph_styles"]}
    check("inspect: tables and styles", info["tables"] == 1 and names.get("heading 1") == 1 and names.get(TANAH) == 1, names)
    check("inspect: page size in mm", info["sections"][0]["page_mm"] == [177.8, 254.0], info["sections"])
    check("inspect: Word's 'Gibson Light' is InDesign's Gibson + Light",
          info["fonts"]["Gibson Light"].get("font_style", "").strip() == "Light", info["fonts"].get("Gibson Light"))
    check("inspect: missing font reported", "Nonexistent Font Pro" in info["fonts_missing"], info["fonts_missing"])
    check("inspect: right-to-left runs counted", info["direct_formatting"].get("rtl_runs", 0) >= 3, info["direct_formatting"])

    # ---- the design to import onto
    INDD.unlink(missing_ok=True)
    await server.indesign_create_document(width_mm=177.8, height_mm=254, pages=1, text_frames=False,
                                          margins_mm={"top": 20, "bottom": 20, "inside": 22, "outside": 18},
                                          save_path=str(INDD))
    G = "Gibson"
    defs = [
        ("Base", "paragraph", "Base", None, {"font": "Newsreader", "font_style": "Regular", "size": 12, "leading": 15,
                                             "composer": "world-ready", "language": "English: UK"}),
        ("Body", "paragraph", "Text", "Base/Base", {"justification": "justify"}),
        ("Teaser", "paragraph", "Text", "Base/Base", {"font": G, "font_style": "Book", "size": 10}),
        ("Heading", "paragraph", "Text", "Base/Base", {"font": "Newsreader", "font_style": "SemiBold", "size": 30, "leading": 34}),
        ("Pasuk Hebrew", "paragraph", "Pasuk", "Base/Base", {"font": "MFT KorenTanakh\tBold", "size": 14, "leading": 21,
                                                             "direction": "rtl", "language": "Hebrew", "justification": "right"}),
        ("Pasuk English", "paragraph", "Pasuk", "Base/Base", {"font": "Optima nova LT Pro", "font_style": "Medium", "size": 9.5, "leading": 13}),
        ("Hebrew", "character", None, None, {"font": "Koren Siddur", "font_style": "Bold", "language": "Hebrew", "character_direction": "rtl"}),
        ("Bold", "character", None, None, {"font_style": "SemiBold"}),
        ("Italic", "character", None, None, {"font_style": "Italic"}),
        ("Superscript", "character", None, None, {"raw": {}}),
        ("Symbol", "character", None, None, {"font": "Segoe UI Symbol", "font_style": "Regular"}),
        ("Edition", "character", None, None, {"font": G, "font_style": "Regular ", "size": 20}),
    ]
    for n, kind, group, based, props in defs:
        await server.indesign_define_style(n, kind=kind, properties=props, based_on=based, group=group, document=NAME)
    await server.indesign_execute_script("__doc(args).characterStyles.itemByName('Superscript').position = Position.SUPERSCRIPT; "
                                         "__doc(args).colors.add({name: 'Rule', model: ColorModel.PROCESS, space: ColorSpace.CMYK, colorValue: [0,0,0,30]}); return null;",
                                         undo_name="test: extras", args={"document": NAME})
    rule = {"weight": 0.5, "color": "Rule"}
    ts = await server.indesign_define_table_styles(
        cell_styles=[{"name": "Hebrew Cell", "paragraph_style": "Pasuk/Pasuk Hebrew", "insets": {"top": 0.5, "bottom": 0.5, "left": 0, "right": 3.5},
                      "strokes": {"top": 0, "bottom": 0, "left": 0, "right": rule}},
                     {"name": "English Cell", "paragraph_style": "Pasuk/Pasuk English", "insets": {"top": 0.5, "bottom": 0.5, "left": 3.5, "right": 0},
                      "strokes": {"top": 0, "bottom": 0, "left": rule, "right": 0}}],
        table_style={"name": "Pasuk", "space_before": 2.5, "space_after": 3.5, "border": 0}, document=NAME)
    check("table and cell styles defined", ts["table_style"] == "Pasuk" and len(ts["cell_styles"]) == 2, ts)

    # ---- import
    res = await server.indesign_import_word(
        str(DOCX), page=1, document=NAME,
        paragraph_map={"Normal": "Text/Body", "Heading 1": "Text/Heading", "Teaser": "Text/Teaser",
                       "Tanaḥ - Hebrew": "Pasuk/Pasuk Hebrew", "Tanah translated - English": "Pasuk/Pasuk English",
                       "Not In This File": "Text/Body"},
        character_map={"Family Edition": "Edition", "Hyperlink": "[None]"},
        formatting={"bold": "Bold", "italic": "Italic", "superscript": "Superscript", "fonts": {"Segoe UI Symbol": "Symbol"},
                    "grep": {"\\x{26A0}": "Symbol"}},
        hebrew_style="Hebrew", table_style="Pasuk", cell_styles=["Hebrew Cell", "English Cell"],
        remove_empty_paragraphs=True)
    print("import result:", {k: res[k] for k in res if k not in ("notes",)})
    sid = res["story_id"]
    check("decomposed ḥ style name matched the precomposed key", "Tanaḥ - Hebrew" not in res["still_unmapped"]
          and "Tanaḥ - Hebrew" not in res["still_unmapped"], res["still_unmapped"])
    check("only the unmapped style is left", list(res["still_unmapped"]) == ["Odd Style"], res["still_unmapped"])
    check("unknown map key reported", res["map_keys_not_found"] == ["Not In This File"], res["map_keys_not_found"])
    ca = res["character_styles_applied"]
    check("run formatting became character styles",
          ca.get("Bold") == 1 and ca.get("Italic") == 1 and ca.get("Superscript") == 1 and ca.get("Edition") == 1, ca)
    # the GREP safety net catches both ⚠, including the one typed in the body font
    check("symbols styled", ca.get("Symbol", 0) >= 2, ca)
    check("Hebrew runs styled (not the pasuk cell)", res["hebrew_runs"] == 4, res["hebrew_runs"])
    check("spacer paragraphs removed", res["empty_paragraphs_removed"] == 2, res["empty_paragraphs_removed"])
    removed = set(res["word_styles_removed"])
    check("Word styles removed, including the unused parent", {"Teaser", "Unused Parent"} <= removed and "Odd Style" not in removed, sorted(removed))

    styles = await server.indesign_list_styles(document=NAME)
    roots = [s["name"] for s in styles["styles"] if "/" not in s["name"] and not s["name"].startswith("[")]
    check("no Word paragraph styles left but the unmapped one", sorted(roots) == ["Odd Style"], roots)

    t = await server.indesign_execute_script(r'''
        var d = __doc(args), s = __story(d, args.sid), tb = s.tables[0], f = s.textContainers[0];
        var tp = f.textFramePreferences, gb = f.geometricBounds;
        return {width: Math.round(tb.width * 10) / 10, frame: Math.round((gb[3] - gb[1] - tp.insetSpacing[1] - tp.insetSpacing[3]) * 10) / 10,
                style: tb.appliedTableStyle.name, c0: tb.cells[0].appliedCellStyle.name, c1: tb.cells[1].appliedCellStyle.name,
                p0: tb.cells[0].paragraphs[0].appliedParagraphStyle.name, p0dir: String(tb.cells[0].paragraphs[0].paragraphDirection),
                rule: tb.cells[0].rightEdgeStrokeWeight};''', undo_name="", args={"document": NAME, "sid": sid})
    check("table styled and scaled to the frame", t["style"] == "Pasuk" and t["c0"] == "Hebrew Cell" and t["c1"] == "English Cell"
          and abs(t["width"] - t["frame"]) < 0.2, t)
    check("pasuk cell is right to left in Pasuk Hebrew", t["p0"] == "Pasuk Hebrew" and t["p0dir"] == "RIGHT_TO_LEFT_DIRECTION", t)
    check("column rule kept", t["rule"] == 0.5, t["rule"])

    q = await server.indesign_find_text(text='תשפ"ז', story_id=sid, document=NAME)
    check("straight quote in Hebrew date kept", q["total"] == 1, q["total"])

    o = await server.indesign_find_overrides(story_id=sid, document=NAME)
    check("no local overrides", o["overridden"] == 0, o["items"][:2])
    f = await server.indesign_audit_fonts(document=NAME)
    check("no missing glyphs (no-break space kept out of the Hebrew font)", f["missing_glyphs_total"] == 0, f["missing_glyphs"][:3])
    a = await server.indesign_audit_rtl(document=NAME)
    check("RTL audit clean", not a["issues_by_rule"], a["issues_by_rule"])

    cmp_ = await server.indesign_compare_with_source(sid, source_path=str(DOCX), document=NAME)
    check("text matches the Word file exactly, table cells included",
          cmp_["differences_total"] == 0 if "differences_total" in cmp_ else not cmp_["differences"], cmp_.get("differences", [])[:3])
    print("tables read by compare:", cmp_.get("tables_read"))
    nt = await server.indesign_compare_with_source(sid, source_path=str(DOCX), include_tables=False, document=NAME)
    check("without tables the pasuk shows as missing", len(nt["differences"]) > 0, len(nt["differences"]))

    await mark_order_fix_checks()
    await server.indesign_save_document(document=NAME)
    print(f"\n{check.failures} failure(s) in total")
    return check.failures


async def everything():
    from tests import phase5_test
    await phase5_test.everything()
    print("\n--- phase 6 ---")
    return await main()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(everything() if "--all" in sys.argv else main()))
