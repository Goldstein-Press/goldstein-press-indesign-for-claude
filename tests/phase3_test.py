"""Phase 3 test: find, compare with source, zoomed crops.

Runs the phase 1-2 tests first (which rebuild samples/mixed-sample.indd).

Run:  .venv\\Scripts\\python.exe -m tests.phase3_test
"""

import asyncio
import json
import tempfile
import zipfile
from pathlib import Path

from PIL import Image as PILImage

from indesign_mcp import server
from tests import phase2_test, test_proofing
from tests.smoke_test import DOC_NAME, HEADING, check

UNPOINTED = "\u05D1\u05E8\u05D0\u05E9\u05D9\u05EA"  # בראשית


def image_path(result):
    return Path(result[0].rsplit(": ", 1)[1].split(" – ")[0])


async def main():
    await phase2_test.main()
    test_proofing.main()
    print("\n--- phase 3 ---")
    sid = await phase2_test.story_id()

    # ---- find
    f = await server.indesign_find_text("Rashi", document=DOC_NAME)
    check("find: three matches for Rashi", f["total"] == 3, f)
    check("find: matches carry paragraph and page",
          all(m["page"] == 1 and m["paragraph"] is not None for m in f["matches"]), f["matches"])
    check("find: paragraph indexes right", [m["paragraph"] for m in f["matches"]] == [3, 4, 9],
          [m["paragraph"] for m in f["matches"]])
    f = await server.indesign_find_text(UNPOINTED, document=DOC_NAME)
    check("find: exact unpointed misses pointed text", f["total"] == 0, f["total"])
    f = await server.indesign_find_text(UNPOINTED, ignore_diacritics=True, document=DOC_NAME)
    check("find: ignore_diacritics finds pointed forms", f["total"] >= 3, f["total"])
    f = await server.indesign_find_text(grep=r"\d+", document=DOC_NAME)
    check("find: GREP for numbers", {m["text"] for m in f["matches"]} >= {"1", "12"}, [m["text"] for m in f["matches"]])

    # ---- compare
    story = await server.indesign_get_story_text(sid, count=500, document=DOC_NAME)
    paras = [p["text"] for p in story["paragraphs"]]
    same = await server.indesign_compare_with_source(sid, source_text="\n".join(paras), document=DOC_NAME)
    check("compare: layout against its own text is clean", same["differences_total"] == 0, same)

    edited = list(paras)
    edited[0] = HEADING.replace("\u05B6", "\u05B5", 1)                     # segol -> tsere in the heading
    edited[5] = edited[5].replace("left-to-right ", "")                    # layout has an extra word
    edited[4] = edited[4].replace("asks why", "asks precisely why")       # layout is missing a word
    edited[1:3] = [edited[1] + " " + edited[2]]                           # source joins two paragraphs
    diff = await server.indesign_compare_with_source(sid, source_text="\n".join(edited), document=DOC_NAME)
    print(json.dumps(diff["counts"]), "similarity", diff["similarity"])
    for d in diff["differences"]:
        print("  ", json.dumps(d, ensure_ascii=False))
    c = diff["counts"]
    check("compare: one changed word", c["changed"] == 1, c)
    check("compare: one missing word", c["missing_from_layout"] == 1, c)
    check("compare: one extra word", c["extra_in_layout"] == 1, c)
    check("compare: one paragraph-break difference", c["paragraph_breaks"] == 1, c)
    nikud = next((d for d in diff["differences"] if d["type"] == "changed"), {})
    check("compare: nikud change explained", nikud.get("details") and "segol" in nikud["details"][0]
          and "tsere" in nikud["details"][0], nikud)
    check("compare: differences carry pages", all(d.get("page") == 1 for d in diff["differences"]),
          [d.get("page") for d in diff["differences"]])
    letters = await server.indesign_compare_with_source(sid, source_text="\n".join(edited), mode="letters",
                                                        compare_paragraph_breaks=False, document=DOC_NAME)
    check("compare: letters mode drops the nikud change", letters["counts"]["changed"] == 0, letters["counts"])

    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "source.docx"
        xml = "".join(f"<w:p><w:r><w:t xml:space=\"preserve\">{t}</w:t></w:r></w:p>"
                      for t in paras)
        body = ("<w:document xmlns:w=\"http://schemas.openxmlformats.org/wordprocessingml/2006/main\"><w:body>"
                + xml + "</w:body></w:document>")
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("word/document.xml", body.encode("utf-8"))
        viadocx = await server.indesign_compare_with_source(sid, source_path=str(p), document=DOC_NAME)
        check("compare: .docx source", viadocx["differences_total"] == 0, viadocx)

    try:
        await server.indesign_compare_with_source(sid, source_path=r"C:\nope\missing.txt", document=DOC_NAME)
        check("compare: missing source file is a clear error", False)
    except Exception as exc:  # noqa: BLE001
        check("compare: missing source file is a clear error", "not found" in str(exc), str(exc))

    # ---- crops
    crop = await server.indesign_preview_region("paragraph", story_id=sid, paragraph=0, document=DOC_NAME)
    print(crop[0])
    img = image_path(crop)
    with PILImage.open(img) as im:
        w, h = im.size
    check("crop: heading paragraph is a wide, short strip", img.exists() and w > 2 * h and w <= 1600, (w, h))

    crop = await server.indesign_preview_region("text", text="Rashi", occurrence=3, resolution=600, document=DOC_NAME)
    print(crop[0])
    with PILImage.open(image_path(crop)) as im:
        tw, th = im.size
    check("crop: single word is small and zoomed", "occurrence 3 of 3" in crop[0] and tw < 800 and th < 400, (tw, th))
    teamim_crop = await server.indesign_preview_region("paragraph", story_id=sid, paragraph=10, resolution=600,
                                                       document=DOC_NAME)
    print(teamim_crop[0])

    items = await server.indesign_page_items(1, document=DOC_NAME)
    crop = await server.indesign_preview_region("item", item_id=items["items"][0]["id"], resolution=72, document=DOC_NAME)
    check("crop: page item", image_path(crop).exists(), crop[0])
    crop = await server.indesign_preview_region("bounds", page=1, bounds=[18, 18, 60, 134], resolution=150,
                                                document=DOC_NAME)
    check("crop: explicit bounds", image_path(crop).exists(), crop[0])
    try:
        await server.indesign_preview_region("text", text="Rashi", occurrence=9, document=DOC_NAME)
        check("crop: bad occurrence is a clear error", False)
    except Exception as exc:  # noqa: BLE001
        check("crop: bad occurrence is a clear error", "occurrence 9" in str(exc), str(exc))

    print(f"\n{check.failures} failure(s) in total")
    return check.failures


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
