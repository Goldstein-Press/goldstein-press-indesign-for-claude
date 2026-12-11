"""End-to-end smoke test against a running InDesign.

Builds samples/mixed-sample.indd (A5, right-to-left binding) with pointed
Hebrew, English, and mixed-direction paragraphs, then checks that text
round-trips code point for code point, edits keep paragraph styles, and
preview and PDF export work.

Run:  .venv\\Scripts\\python.exe -m tests.smoke_test
"""

import asyncio
import tempfile
import time
import json
import unicodedata
from pathlib import Path

from indesign_mcp import server

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"
DOC_NAME = "mixed-sample.indd"

HEADING = "סֵפֶר בְּרֵאשִׁית"
VERSE = "בְּרֵאשִׁית בָּרָא אֱלֹהִים אֵת הַשָּׁמַיִם וְאֵת הָאָרֶץ׃"
HEBREW_MIXED = "ראו את פירוש רש״י (Rashi) על פסוק 1, עמוד 12."
ENGLISH_MIXED = "Rashi’s first comment on בְּרֵאשִׁית asks why the Torah begins with creation (Genesis 1:1)."
ENGLISH = "This sample mixes left-to-right English and right-to-left Hebrew, with and without nikud."
INSERTED = "A paragraph inserted after the heading."
# Marks deliberately in non-canonical order (dagesh before sheva, shin dot
# before hiriq), as many keyboards produce them. NFC would reorder these.
REPLACED = "בְּרֵאשִׁית וְהָאָרֶץ"

STYLES_JSX = r"""
var d = __doc(args);
function style(name, props) {
    var s = d.paragraphStyles.itemByName(name);
    if (!s.isValid) s = d.paragraphStyles.add({ name: name });
    s.properties = props;
    return s.name;
}
var rtl = ParagraphDirectionOptions.RIGHT_TO_LEFT_DIRECTION;
var ltr = ParagraphDirectionOptions.LEFT_TO_RIGHT_DIRECTION;
var wr = "Adobe World-Ready Paragraph Composer";
var he = app.languagesWithVendors.itemByName("Hebrew");
var en = app.languagesWithVendors.itemByName("English: UK");
return [
    style("Hebrew Body", { paragraphDirection: rtl, composer: wr, appliedLanguage: he,
        appliedFont: "David", fontStyle: "Regular", pointSize: 14, leading: 20, spaceAfter: 3 }),
    style("Hebrew Heading", { paragraphDirection: rtl, composer: wr, appliedLanguage: he,
        appliedFont: "FrankRuehl", fontStyle: "Regular", pointSize: 24, leading: 30,
        justification: Justification.CENTER_ALIGN, spaceAfter: 6 }),
    style("English Body", { paragraphDirection: ltr, composer: wr, appliedLanguage: en,
        appliedFont: "Times New Roman", fontStyle: "Regular", pointSize: 11, leading: 15, spaceAfter: 3 })
];
"""

APPLY_JSX = r"""
var d = __doc(args), s = __story(d, args.story_id);
for (var i = 0; i < args.styles.length; i++)
    s.paragraphs[i].appliedParagraphStyle = d.paragraphStyles.itemByName(args.styles[i]);
return s.paragraphs.length;
"""


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label + (f" -- {detail}" if detail and not cond else ""))
    if not cond:
        check.failures += 1


check.failures = 0


def codepoints(s):
    return " ".join(f"{ord(c):04X}" for c in s)


async def main():
    SAMPLES.mkdir(exist_ok=True)
    doc_path = SAMPLES / DOC_NAME

    # Close a leftover copy from an earlier run (without saving).
    await server.indesign_execute_script(
        "var d = app.documents.itemByName(args.n); if (d.isValid) d.close(SaveOptions.NO); return null;",
        args={"n": DOC_NAME},
    )

    created = await server.indesign_create_document(
        width_mm=148, height_mm=210, pages=2, right_to_left=True,
        margins_mm={"top": 18, "bottom": 20, "inside": 18, "outside": 14}, save_path=str(doc_path),
    )
    print("created", json.dumps(created, ensure_ascii=False))
    story = created["main_story_id"]
    check("create returns main story", isinstance(story, int))

    styles = await server.indesign_execute_script(STYLES_JSX, undo_name="Claude: test styles", args={"document": DOC_NAME})
    check("styles created", styles == ["Hebrew Body", "Hebrew Heading", "English Body"], styles)

    paras = [HEADING, VERSE, HEBREW_MIXED, ENGLISH_MIXED, ENGLISH]
    await server.indesign_set_story_text(story, "\n".join(paras), paragraph_style="Hebrew Body", document=DOC_NAME)
    await server.indesign_execute_script(
        APPLY_JSX, undo_name="Claude: test apply styles",
        args={"document": DOC_NAME, "story_id": story,
              "styles": ["Hebrew Heading", "Hebrew Body", "Hebrew Body", "English Body", "English Body"]},
    )

    got = await server.indesign_get_story_text(story, document=DOC_NAME)
    texts = [p["text"] for p in got["paragraphs"]]
    for want, have in zip(paras, texts):
        check(f"round-trip exact: {want[:20]!r}", want == have, f"\n want {codepoints(want)}\n have {codepoints(have)}")
    check("paragraph count", got["paragraphs_total"] == 5, got["paragraphs_total"])
    check("test text is non-canonical (NFC would change it)", unicodedata.normalize("NFC", REPLACED) != REPLACED)
    check("heading direction RTL", got["paragraphs"][0]["direction"] == "RIGHT_TO_LEFT_DIRECTION", got["paragraphs"][0])
    check("English direction LTR", got["paragraphs"][4]["direction"] == "LEFT_TO_RIGHT_DIRECTION", got["paragraphs"][4])
    check("Hebrew language", got["paragraphs"][1]["language"] == "Hebrew", got["paragraphs"][1]["language"])

    await server.indesign_insert_paragraphs(
        story, 0, INSERTED, position="after", paragraph_style="English Body", document=DOC_NAME)
    await server.indesign_replace_paragraph(story, 2, REPLACED, document=DOC_NAME)
    got = await server.indesign_get_story_text(story, document=DOC_NAME)
    p = got["paragraphs"]
    check("insert after heading", p[1]["text"] == INSERTED, p[1])
    check("inserted paragraph styled LTR", p[1]["style"] == "English Body" and p[1]["direction"] == "LEFT_TO_RIGHT_DIRECTION", p[1])
    check("heading keeps its style", p[0]["style"] == "Hebrew Heading", p[0])
    check("non-canonical marks survive exactly", p[2]["text"] == REPLACED, codepoints(p[2]["text"]))
    check("replace keeps paragraph style", p[2]["style"] == "Hebrew Body", p[2]["style"])
    check("following paragraph untouched", p[3]["text"] == HEBREW_MIXED, p[3]["text"])
    check("six paragraphs now", got["paragraphs_total"] == 6, got["paragraphs_total"])

    info = await server.indesign_document_info(document=DOC_NAME)
    check("binding RTL", info["page_binding"] == "RIGHT_TO_LEFT", info["page_binding"])
    check("styles listed", "Hebrew Body" in info["paragraph_styles"], info["paragraph_styles"])
    missing = [f["name"] for f in info["fonts"] if f["status"] != "INSTALLED"]
    check("no missing fonts", not missing, missing)

    items = await server.indesign_page_items(1, document=DOC_NAME)
    check("page 1 has threaded frame", any(i.get("story_id") == story for i in items["items"]), items)

    preview = await server.indesign_preview_page(1, resolution=150, document=DOC_NAME)
    print(preview[0])
    check("preview written", Path(preview[0].rsplit(": ", 1)[1]).exists())

    pdf = await server.indesign_export_pdf(str(Path(tempfile.gettempdir()) / "indesign-mcp" / f"smoke-{int(time.time())}.pdf"), pages="+1", document=DOC_NAME)
    check("pdf written", Path(pdf["path"]).exists(), pdf)

    saved = await server.indesign_save_document(document=DOC_NAME)
    check("saved", Path(saved["path"]).exists(), saved)

    # Errors come back as readable messages.
    try:
        await server.indesign_get_story_text(999999, document=DOC_NAME)
        check("bad story id raises", False)
    except Exception as exc:  # noqa: BLE001
        check("bad story id raises", "No story with id" in str(exc), str(exc))

    print(f"\n{check.failures} failure(s)")
    return check.failures


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
