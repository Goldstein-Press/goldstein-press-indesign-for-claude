"""Phase 5 test: a three-chapter Hebrew book.

Builds samples/book/ (three RTL chapters and test-book.indb), then checks book
management, pagination, book-wide find and audits, the style-drift report and
sync, and book PDF export. Chapter 3 is closed during the cross-document
checks, to prove closed documents are opened and closed again.

Run:  .venv\\Scripts\\python.exe -m tests.phase5_test          (phase 5 only)
      .venv\\Scripts\\python.exe -m tests.phase5_test --all    (phases 1-5)
"""

import asyncio
import sys
import tempfile
import time
from pathlib import Path

from indesign_mcp import server
from tests.smoke_test import SAMPLES, check

BOOK_DIR = SAMPLES / "book"
BOOK = BOOK_DIR / "test-book.indb"
CHAPTERS = [("ch1-bereishis.indd", "פָּרָשַׁת בְּרֵאשִׁית"),
            ("ch2-noach.indd", "פָּרָשַׁת נֹחַ"),
            ("ch3-lech-lecha.indd", "פָּרָשַׁת לֶךְ־לְךָ")]
VERSE = "בְּרֵאשִׁית בָּרָא אֱלֹהִים אֵת הַשָּׁמַיִם וְאֵת הָאָרֶץ׃ וְהָאָרֶץ הָיְתָה תֹהוּ וָבֹהוּ"
STYLE = {"direction": "rtl", "composer": "world-ready", "language": "Hebrew", "font": "David", "size": 13,
         "leading": 19, "justification": "justify-right"}


async def close_all_test_files():
    await server.indesign_execute_script(r"""
        for (var i = app.books.length - 1; i >= 0; i--) if (app.books[i].name == "test-book.indb") app.books[i].close(SaveOptions.NO);
        for (var j = app.documents.length - 1; j >= 0; j--) {
            var n = app.documents[j].name;
            if (/^ch\d-/.test(n)) app.documents[j].close(SaveOptions.NO);
        }
        return null;""", undo_name="")


async def build_chapter(name, heading, pages_of_text):
    path = BOOK_DIR / name
    made = await server.indesign_create_document(width_mm=148, height_mm=210, pages=1, right_to_left=True,
                                                 save_path=str(path))
    sid = made["main_story_id"]
    await server.indesign_define_style("Hebrew Body", properties=STYLE, document=name)
    await server.indesign_define_style("Hebrew Heading", based_on="Hebrew Body",
                                       properties={"font": "FrankRuehl", "size": 22, "justification": "center"},
                                       document=name)
    await server.indesign_set_story_text(sid, "\n".join([heading] + [VERSE] * pages_of_text * 20),
                                         paragraph_style="Hebrew Body", document=name)
    await server.indesign_apply_paragraph_style(sid, "Hebrew Heading", 0, document=name)
    await server.indesign_autoflow(sid, document=name)
    await server.indesign_save_document(document=name)
    return sid


async def main():
    await close_all_test_files()
    # Remove only this test's own files: OneDrive can hold a lock on the folder itself.
    BOOK_DIR.mkdir(parents=True, exist_ok=True)
    for f in [BOOK] + [BOOK_DIR / n for n, _ in CHAPTERS]:
        f.unlink(missing_ok=True)

    sids = {}
    for i, (name, heading) in enumerate(CHAPTERS):
        sids[name] = await build_chapter(name, heading, pages_of_text=i + 2)

    # Seed problems in chapter 3: a Hebrew paragraph set LTR, and style drift in chapter 2.
    await server.indesign_insert_paragraphs(sids["ch3-lech-lecha.indd"], 0, "וַיֹּאמֶר יְהוָה אֶל־אַבְרָם לֶךְ־לְךָ",
                                            paragraph_style="[Basic Paragraph]", document="ch3-lech-lecha.indd")
    await server.indesign_execute_script(
        "var s = __story(__doc(args), args.sid); s.paragraphs[1].paragraphDirection = "
        "ParagraphDirectionOptions.LEFT_TO_RIGHT_DIRECTION; s.paragraphs[1].appliedLanguage = "
        "app.languagesWithVendors.itemByName('English: UK'); return null;",
        undo_name="test: seed", args={"document": "ch3-lech-lecha.indd", "sid": sids["ch3-lech-lecha.indd"]})
    await server.indesign_define_style("Hebrew Body", properties={"size": 14}, document="ch2-noach.indd")
    await server.indesign_define_style("Chapter Note", kind="character", properties={"font_style": "Bold"},
                                       document="ch2-noach.indd")
    for name, _ in CHAPTERS:
        await server.indesign_save_document(document=name)

    # ---- book management
    created = await server.indesign_book("create", path=str(BOOK))
    check("create book", created["name"] == "test-book.indb" and not created["documents"], created)
    # Add out of order, then fix the order.
    order = [CHAPTERS[1][0], CHAPTERS[0][0], CHAPTERS[2][0]]
    info = await server.indesign_book("add", book="test-book.indb", documents=[str(BOOK_DIR / n) for n in order])
    check("add three documents", [d["name"] for d in info["documents"]] == order, info["documents"])
    info = await server.indesign_book("move", document_ref="ch1-bereishis.indd", position=1)
    check("move chapter 1 to the front", [d["name"] for d in info["documents"]] == [c[0] for c in CHAPTERS],
          [d["name"] for d in info["documents"]])
    info = await server.indesign_book("style_source", document_ref=1)
    check("chapter 1 is the style source", info["documents"][0]["style_source"], info["documents"][0])
    info = await server.indesign_book("repaginate")
    ranges = [d["page_range"] for d in info["documents"]]
    print("page ranges", ranges)
    firsts = [int(r.split("-")[0]) for r in ranges]
    lasts = [int(r.split("-")[-1]) for r in ranges]
    check("pages continue across chapters", firsts[0] == 1 and firsts[1] == lasts[0] + 1 and firsts[2] == lasts[1] + 1,
          ranges)
    await server.indesign_book("save")

    # Close chapter 3 so the cross-document tools must open (and close) it themselves.
    await server.indesign_execute_script("app.documents.itemByName('ch3-lech-lecha.indd').close(SaveOptions.YES); return null;",
                                         undo_name="")

    # ---- book-wide find
    f = await server.indesign_book_find("ויאמר", ignore_diacritics=True)  # ויאמר
    check("book find reaches the closed chapter", f["total"] == 1 and f["matches"][0]["document"] == "ch3-lech-lecha.indd",
          f["by_document"])
    f = await server.indesign_book_find("פרשת", ignore_diacritics=True)  # פרשת
    check("book find counts per document", [d["matches"] for d in f["by_document"]] == [1, 1, 1], f["by_document"])
    status = await server.indesign_status()
    check("closed chapter closed again afterwards", "ch3-lech-lecha.indd" not in [d["name"] for d in status["documents"]],
          [d["name"] for d in status["documents"]])

    # ---- book-wide audit
    audit = await server.indesign_book_audit()
    print("audit totals", audit["totals"])
    ch3 = next(d for d in audit["documents"] if d["document"] == "ch3-lech-lecha.indd")
    check("audit finds the LTR Hebrew paragraph in chapter 3", ch3["rtl"]["by_rule"].get("direction") == 1, ch3["rtl"])
    others = [d for d in audit["documents"] if d["document"] != "ch3-lech-lecha.indd"]
    check("other chapters clean", all(not d["rtl"]["by_rule"] for d in others), [d["rtl"]["by_rule"] for d in others])
    # The seeded paragraph uses [Basic Paragraph], whose default font has no Hebrew,
    # and pushes chapter 3 into overset: the audit should catch both, there only.
    check("missing glyphs found only in chapter 3",
          ch3["fonts"]["missing_glyphs_total"] > 0 and all(d["fonts"]["missing_glyphs_total"] == 0 for d in others),
          [(d["document"], d["fonts"]["missing_glyphs_total"]) for d in audit["documents"]])
    check("overset found only in chapter 3", ch3["rtl"]["by_rule"].get("overset") == 1 and audit["totals"].get("overset") == 1,
          audit["totals"])
    check("no missing fonts", audit["totals"]["missing_fonts"] == 0, audit["totals"])

    # ---- style drift
    rep = await server.indesign_book_style_report()
    ch2 = next(d for d in rep["documents"] if d["document"] == "ch2-noach.indd")
    size_diff = next((s for s in ch2["paragraph"]["differing"] if s["style"] == "Hebrew Body"), None)
    check("drift: Hebrew Body size differs in chapter 2",
          size_diff and size_diff["differences"]["size"] == {"source": 13, "document": 14}, ch2["paragraph"])
    check("drift: chapter-only character style listed", "Chapter Note" in ch2["character"]["only_here"], ch2["character"])
    check("book reported out of sync", not rep["all_in_sync"], rep["all_in_sync"])

    await server.indesign_book("sync", sync={"paragraph_styles": True, "character_styles": True})
    rep = await server.indesign_book_style_report()
    check("after sync: styles match the source", rep["all_in_sync"], rep)

    # ---- PDF
    pdf = Path(tempfile.gettempdir()) / "indesign-mcp" / f"book-{int(time.time())}.pdf"
    out = await server.indesign_book("export_pdf", path=str(pdf))
    check("book exported to one PDF", Path(out["pdf"]).exists() and Path(out["pdf"]).stat().st_size > 10000, out.get("pdf"))

    await server.indesign_book("save")
    listing = await server.indesign_book("list")
    check("list shows the book", any(b["name"] == "test-book.indb" for b in listing["books"]), listing)
    print(f"\n{check.failures} failure(s) in total")
    return check.failures


async def everything():
    from tests import phase4_test
    await phase4_test.everything()
    print("\n--- phase 5 ---")
    return await main()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(everything() if "--all" in sys.argv else main()))
