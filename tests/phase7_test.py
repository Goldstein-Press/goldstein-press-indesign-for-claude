"""Phase 7 test: tables of contents.

Part 1 builds samples/toc-test.indd (left to right, grouped heading styles, a
Hebrew word in a heading) and checks defining TOC styles, creating TOCs on a
page and into a placeholder frame, autoflow, updating after edits and new
pages, and that an update never leaves a stray TOC behind.
Part 2 builds a two-chapter Hebrew book in samples/toc-book/ and makes one
right-to-left TOC across both chapters.

Run:  .venv\\Scripts\\python.exe -m tests.phase7_test          (phase 7 only)
      .venv\\Scripts\\python.exe -m tests.phase7_test --all    (phases 1-7)
"""

import asyncio
import sys

from indesign_mcp import server
from tests.smoke_test import SAMPLES, check

INDD = SAMPLES / "toc-test.indd"
NAME = INDD.name
BOOK_DIR = SAMPLES / "toc-book"
BOOK = BOOK_DIR / "toc-book.indb"
CHAPTERS = [("toc-ch1.indd", "פָּרָשַׁת שְׁמוֹת"), ("toc-ch2.indd", "פָּרָשַׁת וָאֵרָא")]
HEB = "אֶת־הָאֱלֹהִים"
FILLER = "Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor incididunt ut labore. " * 12


async def close_test_files():
    await server.indesign_execute_script(r"""
        for (var i = app.books.length - 1; i >= 0; i--) if (app.books[i].name == "toc-book.indb") app.books[i].close(SaveOptions.NO);
        for (var j = app.documents.length - 1; j >= 0; j--) {
            var n = app.documents[j].name;
            if (n == "toc-test.indd" || /^toc-ch\d\.indd$/.test(n)) app.documents[j].close(SaveOptions.NO);
        }
        return null;""", undo_name="")


async def toc_story_count(doc):
    lst = await server.indesign_toc("list", document=doc)
    return len(lst["tocs"]), lst


async def part1():
    INDD.unlink(missing_ok=True)
    made = await server.indesign_create_document(width_mm=150, height_mm=210, pages=1, save_path=str(INDD),
                                                 margins_mm={"top": 20, "bottom": 20, "inside": 20, "outside": 15})
    body = made["main_story_id"]
    defs = [
        ("Body", "Text", None, {"font": "Newsreader", "font_style": "Regular", "size": 11, "leading": 14}),
        ("Part", "Headings", "Text/Body", {"size": 20, "leading": 24}),
        ("Section", "Headings", "Text/Body", {"size": 14, "leading": 18}),
        ("TOC Title", "Contents", "Text/Body", {"size": 18, "leading": 24}),
        ("TOC Part", "Contents", "Text/Body", {"font_style": "SemiBold"}),
        ("TOC Section", "Contents", "Text/Body", {"left_indent": 5}),
    ]
    for n, group, based, props in defs:
        await server.indesign_define_style(n, properties=props, based_on=based, group=group, document=NAME)
    # Right-aligned tab for the page numbers, and Part headings start on a new page.
    await server.indesign_execute_script(r"""
        var d = __doc(args), w = d.pages[0].marginPreferences;
        var width = d.documentPreferences.pageWidth - w.left - w.right;
        var names = ["Contents/TOC Part", "Contents/TOC Section"];
        for (var i = 0; i < names.length; i++) {
            var s = __findStyle(d, "paragraph", names[i]);
            s.tabStops.everyItem().remove();
            s.tabStops.add({alignment: TabStopAlignment.RIGHT_ALIGN, position: width, leader: "."});
        }
        __findStyle(d, "paragraph", "Headings/Part").startParagraph = StartParagraph.NEXT_PAGE;
        return null;""", undo_name="test: tabs", args={"document": NAME})

    paras = []
    for p, part in enumerate(["The Beginning", "The Middle"]):
        paras.append(("Headings/Part", f"Part {p + 1}: {part}"))
        for s in range(2):
            title = f"Section {p + 1}.{s + 1}" + (f" on {HEB}" if (p, s) == (0, 1) else "")
            paras.append(("Headings/Section", title))
            paras.append(("Text/Body", FILLER))
    await server.indesign_set_story_text(body, "\n".join(t for _, t in paras), paragraph_style="Text/Body", document=NAME)
    for i, (style, _) in enumerate(paras):
        if style != "Text/Body":
            await server.indesign_apply_paragraph_style(body, style, i, document=NAME)
    # Page 1 is kept for the contents: start the body on page 2.
    await server.indesign_execute_script(r"""
        var d = __doc(args), s = __story(d, args.sid);
        s.paragraphs[0].startParagraph = StartParagraph.NEXT_PAGE;
        s.insertionPoints[0].contents = "\r";
        s.paragraphs[0].appliedParagraphStyle = __findStyle(d, "paragraph", "Text/Body");
        return null;""", undo_name="test: body on page 2", args={"document": NAME, "sid": body})
    await server.indesign_autoflow(body, document=NAME)

    # ---- define
    t = await server.indesign_toc("define", toc_style="Contents", title="Contents", title_style="Contents/TOC Title",
                                  entries=[{"style": "Headings/Part", "format_style": "Contents/TOC Part"}],
                                  document=NAME)
    check("TOC style defined with a grouped heading style", [e["style"] for e in t["entries"]] == ["Headings/Part"]
          and t["entries"][0]["format_style"] == "Contents/TOC Part" and t["title_style"] == "Contents/TOC Title", t)
    t = await server.indesign_toc("define", toc_style="Contents", document=NAME, entries=[
        {"style": "Headings/Section", "format_style": "Contents/TOC Section", "level": 2},
        {"style": "Headings/Part", "format_style": "Contents/TOC Part", "level": 1}])
    check("entry list replaced (old entry kept through the one-entry rule)",
          sorted(e["style"] for e in t["entries"]) == ["Headings/Part", "Headings/Section"]
          and {e["style"]: e["level"] for e in t["entries"]}["Headings/Section"] == 2
          and all(e["separator"] == "^t" and e["page_number"] == "after" for e in t["entries"]), t["entries"])
    t = await server.indesign_toc("define", toc_style="Contents", document=NAME,
                                  entries=[{"style": "Headings/Part", "format_style": "Contents/TOC Part"},
                                           {"style": "Headings/Section", "format_style": "Contents/TOC Section", "level": 2}])
    check("redefining with the same entries keeps them", len(t["entries"]) == 2, t["entries"])
    try:
        await server.indesign_toc("define", toc_style="Contents", entries=[{"style": "Headings/Nope"}], document=NAME)
        check("unknown heading style refused", False)
    except Exception as exc:
        check("unknown heading style refused", "Headings/Nope" in str(exc), str(exc))
    lst = await server.indesign_toc("list", document=NAME)
    check("style unchanged after the refused define", len(next(s for s in lst["toc_styles"] if s["name"] == "Contents")["entries"]) == 2)

    # ---- create on page 1
    c = await server.indesign_toc("create", toc_style="Contents", page=1, document=NAME)
    print("TOC text:\n" + c["text"])
    lines = c["text"].split("\n")
    check("TOC made with every heading", c["entries"] == 6 and c["headings_found"] == 6 and "note" not in c, c)
    check("title first, then Part 1 on page 2", lines[0] == "Contents" and lines[1] == "Part 1: The Beginning\t2", lines[:2])
    check("Hebrew in a heading passes through unchanged", f"Section 1.2 on {HEB}\t" in c["text"], lines)
    check("TOC on page 1, not overset", c["page"] == 1 and not c["overset"], c)
    fr = await server.indesign_execute_script(r"""
        var d = __doc(args), f = __item(d, args.fid), m = __marginBox(d, d.pages[0]), b = f.geometricBounds;
        var ok = true; for (var i = 0; i < 4; i++) if (Math.abs(b[i] - m[i]) > 0.01) ok = false;
        return {in_margins: ok, story_type: String(f.parentStory.storyType)};""",
        undo_name="", args={"document": NAME, "fid": c["frames"][0]})
    check("frame fills the margins and is a live TOC story", fr["in_margins"] and fr["story_type"] == "TOC_STORY", fr)
    again = await server.indesign_toc("create", toc_style="Contents", page=1, document=NAME)
    n, _ = await toc_story_count(NAME)
    check("creating again updates the existing TOC", again.get("replaced_existing") and n == 1, (again.get("replaced_existing"), n))

    # ---- a second style into a placeholder frame, overset, with autoflow
    await server.indesign_toc("define", toc_style="Parts", title="", document=NAME,
                              entries=[{"style": "Headings/Part", "format_style": "Contents/TOC Part", "page_number": "none",
                                        "separator": ""}])
    ph = await server.indesign_create_frame(page=1, kind="text", bounds=[150, 20, 165, 135], document=NAME)
    await server.indesign_modify_item(ph["id"], columns=2, document=NAME)
    p = await server.indesign_toc("create", toc_style="Parts", frame_id=ph["id"], document=NAME)
    info = await server.indesign_execute_script(r"""
        var d = __doc(args), f = __item(d, args.fid), gone = !d.pageItems.itemByID(args.ph).isValid;
        return {cols: f.textFramePreferences.textColumnCount, bounds: f.geometricBounds, placeholder_gone: gone};""",
        undo_name="", args={"document": NAME, "fid": p["frames"][0], "ph": ph["id"]})
    check("placeholder replaced, its columns kept", info["placeholder_gone"] and info["cols"] == 2
          and abs(info["bounds"][0] - 150) < 0.01, info)
    check("untitled, no page numbers", p["text"] == "Part 1: The Beginning\nPart 2: The Middle", p["text"])

    # A TOC too long for its frame, autoflowed onto new pages at the end.
    await server.indesign_toc("define", toc_style="Tiny", title="Tiny contents", document=NAME,
                              entries=[{"style": "Headings/Section", "format_style": "Contents/TOC Section"}])
    small = await server.indesign_execute_script(r"""
        var d = __doc(args), pg = d.pages[-1], m = __marginBox(d, pg);
        return pg.textFrames.add({geometricBounds: [m[0], m[1], m[0] + 10, m[3]]}).id;""",
        undo_name="test: small frame", args={"document": NAME})
    tiny = await server.indesign_toc("create", toc_style="Tiny", frame_id=small, autoflow=True, document=NAME)
    check("long TOC autoflowed onto new pages", tiny.get("autoflow", {}).get("pages_added", 0) >= 1 and not tiny["overset"],
          tiny.get("autoflow"))

    # ---- edits, then update everything
    await server.indesign_execute_script(r"""
        var d = __doc(args), s = __story(d, args.sid);
        for (var i = 0; i < s.paragraphs.length; i++)
            if (s.paragraphs[i].contents.indexOf("Part 2: The Middle") == 0) { s.paragraphs[i].words[-1].contents = "End"; break; }
        d.pages.add(LocationOptions.AFTER, d.pages[0]);   // an extra page before the body
        return null;""", undo_name="test: edit", args={"document": NAME, "sid": body})
    n_before, _ = await toc_story_count(NAME)
    await server.indesign_toc("define", toc_style="Orphan", title="", document=NAME,
                              entries=[{"style": "Headings/Part"}])
    u = await server.indesign_toc("update", document=NAME)
    n_after, lst = await toc_story_count(NAME)
    got = {x["toc_style"]: x for x in u["updated"]}
    check("update refreshed the three placed TOCs", sorted(got) == ["Contents", "Parts", "Tiny"], sorted(got))
    check("update skipped the style with no TOC and left nothing behind",
          [s["toc_style"] for s in u["skipped"]] == ["Orphan"] and n_after == n_before == 3, (u["skipped"], n_before, n_after))
    check("renamed heading and new page numbers in the TOC", "Part 2: The End\t" in got["Contents"]["text"]
          and "Part 1: The Beginning\t3" in got["Contents"]["text"], got["Contents"]["text"][:200])
    check("list knows each TOC's style", sorted(t["toc_style"] for t in lst["tocs"]) == ["Contents", "Parts", "Tiny"], lst["tocs"])
    try:
        await server.indesign_toc("update", toc_style="Orphan", document=NAME)
        check("updating a style with no TOC is refused", False)
    except Exception as exc:
        check("updating a style with no TOC is refused", "use action 'create'" in str(exc), str(exc))
    n_last, _ = await toc_story_count(NAME)
    check("…and leaves no stray TOC", n_last == 3, n_last)
    await server.indesign_save_document(document=NAME)


async def part2():
    BOOK_DIR.mkdir(exist_ok=True)
    for f in list(BOOK_DIR.glob("toc-ch*.indd")) + [BOOK]:
        f.unlink(missing_ok=True)
    style = {"direction": "rtl", "composer": "world-ready", "language": "Hebrew", "font": "David", "size": 13,
             "leading": 19, "justification": "justify-right"}
    verse = "בְּרֵאשִׁית בָּרָא אֱלֹהִים אֵת הַשָּׁמַיִם וְאֵת הָאָרֶץ׃ "
    for name, heading in CHAPTERS:
        made = await server.indesign_create_document(width_mm=148, height_mm=210, pages=1, right_to_left=True,
                                                     save_path=str(BOOK_DIR / name))
        await server.indesign_define_style("Hebrew Body", properties=style, document=name)
        await server.indesign_define_style("Hebrew Heading", based_on="Hebrew Body",
                                           properties={"font": "FrankRuehl", "size": 22, "justification": "center"}, document=name)
        await server.indesign_define_style("TOC Hebrew", based_on="Hebrew Body", properties={"justification": "right"},
                                           document=name)
        sid = made["main_story_id"]
        await server.indesign_set_story_text(sid, "\n".join([heading] + [verse * 6] * 30), paragraph_style="Hebrew Body",
                                             document=name)
        await server.indesign_apply_paragraph_style(sid, "Hebrew Heading", 0, document=name)
        await server.indesign_autoflow(sid, document=name)
        await server.indesign_save_document(document=name)
    await server.indesign_book("create", path=str(BOOK))
    await server.indesign_book("add", book=str(BOOK), documents=[str(BOOK_DIR / n) for n, _ in CHAPTERS])
    await server.indesign_book("repaginate", book=str(BOOK))
    info = await server.indesign_book("info", book=str(BOOK))
    ch2_start = info["documents"][1]["page_range"].split("-")[0]

    first = CHAPTERS[0][0]
    await server.indesign_toc("define", toc_style="Book", title="תוכן", title_style="Hebrew Heading", document=first,
                              entries=[{"style": "Hebrew Heading", "format_style": "TOC Hebrew"}])
    try:
        await server.indesign_toc("create", toc_style="Book", page=1, book=str(SAMPLES / "nope.indb"), document=first)
        check("unknown book refused", False)
    except Exception as exc:
        check("unknown book refused", "book" in str(exc).lower(), str(exc))
    c = await server.indesign_toc("create", toc_style="Book", page=1, area="page", book=str(BOOK), document=first)
    print("book TOC text:\n" + c["text"])
    lines = c["text"].split("\n")
    check("book TOC lists both chapters", c["entries"] == 2, c)
    check("Hebrew headings exact, with book page numbers",
          lines[1] == CHAPTERS[0][1] + "\t1" and lines[2] == CHAPTERS[1][1] + "\t" + ch2_start, (lines, ch2_start))
    d = await server.indesign_execute_script(
        "var s = __story(__doc(args), args.sid); return String(s.paragraphs[1].paragraphDirection);",
        undo_name="", args={"document": first, "sid": c["story_id"]})
    check("TOC entries right to left", d == "RIGHT_TO_LEFT_DIRECTION", d)

    # Rename chapter 2's heading; update without naming the book.
    ch2 = CHAPTERS[1][0]
    await server.indesign_execute_script(
        "var d = __doc(args); d.stories[0].paragraphs[0].contents = args.h + '\\r'; return null;",
        undo_name="test: rename", args={"document": ch2, "h": "פָּרָשַׁת בֹּא"})
    await server.indesign_save_document(document=ch2)
    u = await server.indesign_toc("update", toc_style="Book", document=first)
    check("book TOC updated, finding its book itself", "פָּרָשַׁת בֹּא\t" in u["updated"][0]["text"], u["updated"][0]["text"])
    await server.indesign_save_document(document=first)
    await server.indesign_book("save", book=str(BOOK))


async def main():
    await close_test_files()
    await part1()
    await part2()
    await close_test_files()
    print(f"\n{check.failures} failure(s) in total")
    return check.failures


async def everything():
    from tests import phase6_test
    await phase6_test.everything()
    print("\n--- phase 7 ---")
    return await main()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(everything() if "--all" in sys.argv else main()))
