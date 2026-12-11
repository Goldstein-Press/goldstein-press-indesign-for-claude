"""Phase 2 test: styles, overrides, RTL audit and font-coverage audit.

Rebuilds samples/mixed-sample.indd with the phase 1 smoke test, then seeds
known problems and checks each audit finds them (and nothing in the clean
paragraphs).

Run:  .venv\\Scripts\\python.exe -m tests.phase2_test
"""

import asyncio
import json

from indesign_mcp import audits, server
from tests import smoke_test
from tests.smoke_test import DOC_NAME, check

D = {"document": DOC_NAME}

# Seeded problems (appended after the six clean paragraphs, indexes 6-10).
HEBREW_SET_LTR = "שלום עליכם ומבורכים הבאים"            # direction error
ENGLISH_SET_RTL = "This English sentence is set right to left."  # direction error
HEBREW_WRONG_COMPOSER = "טקסט עברי עם מסדר שגוי"          # composer error
TRAILING_LATIN = "ראו את הפירוש של Rashi."                  # bidi info
TEAMIM = "\u05D1\u05B0\u05BC\u05E8\u05B5\u05D0\u05E9\u05B4\u05C1\u0596\u05D9\u05EA"  # with tipcha (U+0596)


async def story_id():
    info = await server.indesign_document_info(document=DOC_NAME)
    return max(info["stories"], key=lambda s: s["characters"])["id"]


async def main():
    failures = await smoke_test.main()
    print("\n--- phase 2 ---")
    sid = await story_id()

    # ---- styles
    styles = await server.indesign_list_styles(document=DOC_NAME)
    hb = next((s for s in styles["styles"] if s["name"] == "Hebrew Body"), None)
    check("list_styles describes Hebrew Body",
          hb and hb["direction"] == "RIGHT_TO_LEFT_DIRECTION" and "World-Ready" in hb["composer"]
          and hb["language"] == "Hebrew", hb)

    verse = await server.indesign_define_style(
        "Hebrew Verse", based_on="Hebrew Body", group="Tanach",
        properties={"size": 16, "leading": 24, "justification": "justify-right", "space_after": 6},
        document=DOC_NAME)
    check("define grouped paragraph style", verse["created"] and verse["style"]["based_on"] == "Hebrew Body"
          and verse["style"]["size"] == 16, verse)
    again = await server.indesign_define_style("Tanach/Hebrew Verse", properties={"size": 17}, document=DOC_NAME)
    check("redefine updates existing style", not again["created"] and again["style"]["size"] == 17, again)

    term = await server.indesign_define_style(
        "Hebrew Term", kind="character", properties={"font": "David", "font_style": "Bold"}, document=DOC_NAME)
    check("define character style", term["created"] and term["style"]["font_style"] == "Bold", term)

    try:
        await server.indesign_define_style("Bad", properties={"direction": "sideways"}, document=DOC_NAME)
        check("bad property value rejected", False)
    except Exception as exc:  # noqa: BLE001
        check("bad property value rejected", "direction must be" in str(exc), str(exc))

    await server.indesign_apply_paragraph_style(sid, "Tanach/Hebrew Verse", 2, document=DOC_NAME)
    text = await server.indesign_get_story_text(sid, start=2, count=1, document=DOC_NAME)
    check("apply grouped paragraph style", text["paragraphs"][0]["style"] == "Hebrew Verse", text["paragraphs"][0])

    unpointed = "\u05D1\u05E8\u05D0\u05E9\u05D9\u05EA"  # בראשית without nikud
    r = await server.indesign_apply_character_style(sid, "Hebrew Term", unpointed, start=4, document=DOC_NAME)
    check("exact match: unpointed query misses pointed text", r["applied"] == 0, r)
    r = await server.indesign_apply_character_style(
        sid, "Hebrew Term", unpointed, start=4, ignore_diacritics=True, document=DOC_NAME)
    check("ignore_diacritics matches pointed text", r["applied"] == 1, r)

    # ---- overrides
    await server.indesign_execute_script(
        "var s = __story(__doc(args), args.sid); s.paragraphs[3].words[0].pointSize = 20; return null;",
        undo_name="test: make override", args={**D, "sid": sid})
    ov = await server.indesign_find_overrides(story_id=sid, document=DOC_NAME)
    p3 = next((i for i in ov["items"] if i["index"] == 3), None)
    check("override found with property", p3 and "pointSize" in p3["differences"], ov)
    p4 = next((i for i in ov["items"] if i["index"] == 4), None)
    check("character-style formatting is not an override", not p4 or not p4["differences"], p4)
    await server.indesign_clear_overrides(sid, 3, document=DOC_NAME)
    ov = await server.indesign_find_overrides(story_id=sid, document=DOC_NAME)
    check("clear_overrides removes it", not any(i["index"] == 3 for i in ov["items"]), ov)

    # ---- seed RTL problems
    await server.indesign_insert_paragraphs(sid, 5, HEBREW_SET_LTR, paragraph_style="English Body", document=DOC_NAME)
    await server.indesign_insert_paragraphs(sid, 6, ENGLISH_SET_RTL, paragraph_style="Hebrew Body", document=DOC_NAME)
    await server.indesign_insert_paragraphs(sid, 7, HEBREW_WRONG_COMPOSER, paragraph_style="Hebrew Body", document=DOC_NAME)
    await server.indesign_execute_script(
        "var s = __story(__doc(args), args.sid); s.paragraphs[8].composer = 'Adobe Paragraph Composer'; return null;",
        undo_name="test: wrong composer", args={**D, "sid": sid})
    await server.indesign_insert_paragraphs(sid, 8, TRAILING_LATIN + "\n" + TEAMIM, paragraph_style="Hebrew Body", document=DOC_NAME)

    audit = await server.indesign_audit_rtl(document=DOC_NAME)
    print(json.dumps(audit["issues_by_rule"]), audit["stats"])

    def has(rule, para):
        return any(i["rule"] == rule and i["paragraph"] == para for i in audit["issues"])

    check("direction: Hebrew set LTR", has("direction", 6))
    check("direction: English set RTL", has("direction", 7))
    check("composer: Hebrew without World-Ready", has("composer", 8))
    check("language: Hebrew paragraph tagged English", has("language", 6))
    check("bidi: trailing Latin + punctuation", has("bidi_trailing_punctuation", 9))
    clean = [i for i in audit["issues"] if i.get("paragraph") is not None and i["paragraph"] <= 5 and i["severity"] != "info"]
    check("no errors or warnings in the clean paragraphs", not clean, clean)
    check("issues carry page numbers", all(i.get("page") == 1 for i in audit["issues"] if i.get("paragraph") is not None),
          [i.get("page") for i in audit["issues"]])

    # ---- fonts: put a Latin-only font on a Hebrew word so there are real gaps
    await server.indesign_define_style(
        "Latin Only Test", kind="character", properties={"font": "Franklin Gothic Book", "font_style": "Regular"},
        document=DOC_NAME)
    shalom = "שלום"  # שלום, first word of paragraph 6
    r = await server.indesign_apply_character_style(sid, "Latin Only Test", shalom, start=6, document=DOC_NAME)
    check("character style applied to Hebrew word", r["applied"] == 1, r)
    fonts = await server.indesign_audit_fonts(document=DOC_NAME)
    print(json.dumps({k: v for k, v in fonts.items() if k != "missing_glyphs"}, ensure_ascii=False))
    for g in fonts["missing_glyphs"]:
        print("  missing", g["font"], g["codepoint"], g["unicode_name"], "x", g["count"], "page", g.get("page"))
    david = audits.font_cmap(r"C:\WINDOWS\Fonts\david.ttf", "David\tRegular")
    expect_tipcha_missing = 0x0596 not in david
    reported = any(g["codepoint"] == "U+0596" and g["font"].startswith("David") for g in fonts["missing_glyphs"])
    check("tipcha coverage reported correctly for David", reported == expect_tipcha_missing,
          f"david has tipcha: {not expect_tipcha_missing}, reported missing: {reported}")
    franklin = {g["codepoint"] for g in fonts["missing_glyphs"] if g["font"].startswith("Franklin Gothic Book")}
    check("Latin font on Hebrew reports each missing letter",
          franklin == {"U+05E9", "U+05DC", "U+05D5", "U+05DD"}, franklin)
    check("glyph gaps carry page numbers", all(g.get("page") == 1 for g in fonts["missing_glyphs"]),
          [g.get("page") for g in fonts["missing_glyphs"]])
    check("no false gaps in nikud", not any(g["codepoint"] in ("U+05B0", "U+05BC", "U+05B4", "U+05C1")
                                            for g in fonts["missing_glyphs"]), fonts["missing_glyphs"])

    preview = await server.indesign_preview_page(1, resolution=150, document=DOC_NAME)
    print(preview[0])
    await server.indesign_save_document(document=DOC_NAME)

    print(f"\n{check.failures} failure(s) in total")
    return check.failures


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
