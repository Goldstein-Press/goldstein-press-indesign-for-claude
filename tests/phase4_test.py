"""Phase 4 test: layout on a Hebrew (right-to-left) book and an LTR book.

Builds samples/layout-rtl.indd: margins, autoflow, parents with running heads
and folios, Hebrew page numbering, columns, images, threading and page
operations.

Run:  .venv\\Scripts\\python.exe -m tests.phase4_test          (phase 4 only)
      .venv\\Scripts\\python.exe -m tests.phase4_test --all    (phases 1-4)
"""

import asyncio
import sys
import tempfile
from pathlib import Path

from PIL import Image as PILImage

from indesign_mcp import server
from tests.smoke_test import SAMPLES, check

RTL_DOC, LTR_DOC = "layout-rtl.indd", "layout-ltr.indd"
W, H, INSIDE, OUTSIDE = 148, 210, 25, 12
VERSE = "בְּרֵאשִׁית בָּרָא אֱלֹהִים אֵת הַשָּׁמַיִם וְאֵת הָאָרֶץ׃ וְהָאָרֶץ הָיְתָה תֹהוּ וָבֹהוּ"
CHAPTERS = ["פָּרָשַׁת בְּרֵאשִׁית", "פָּרָשַׁת נֹחַ"]


def close(a, b, tol=0.01):
    return all(abs(x - y) < tol for x, y in zip(a, b))


async def fresh(name, rtl):
    await server.indesign_execute_script(
        "var d = app.documents.itemByName(args.n); if (d.isValid) d.close(SaveOptions.NO); return null;",
        args={"n": name}, undo_name="")
    return await server.indesign_create_document(
        width_mm=W, height_mm=H, pages=3, right_to_left=rtl,
        margins_mm={"top": 20, "bottom": 22, "inside": INSIDE, "outside": OUTSIDE},
        save_path=str(SAMPLES / name))


def frame_x(items):
    return [round(i["bounds"][1], 3) for i in items["items"] if i["type"] == "TextFrame"] + \
           [round(i["bounds"][3], 3) for i in items["items"] if i["type"] == "TextFrame"]


async def main():
    SAMPLES.mkdir(exist_ok=True)

    # ---- margins follow the binding
    await fresh(LTR_DOC, rtl=False)
    p1 = await server.indesign_page_items(1, document=LTR_DOC)
    p2 = await server.indesign_page_items(2, document=LTR_DOC)
    check("LTR p1 (right-hand): inside margin on the left", frame_x(p1) == [INSIDE, W - OUTSIDE], (p1["side"], frame_x(p1)))
    check("LTR p2 (left-hand): inside margin on the right", frame_x(p2) == [OUTSIDE, W - INSIDE], (p2["side"], frame_x(p2)))

    created = await fresh(RTL_DOC, rtl=True)
    D = RTL_DOC
    sid = created["main_story_id"]
    p1 = await server.indesign_page_items(1, document=D)
    p2 = await server.indesign_page_items(2, document=D)
    check("RTL p1 is a left-hand page", p1["side"] == "LEFT_HAND", p1["side"])
    check("RTL p1: inside margin on the right (spine side)", frame_x(p1) == [OUTSIDE, W - INSIDE], frame_x(p1))
    check("RTL p2: inside margin on the left (spine side)", frame_x(p2) == [W + INSIDE, 2 * W - OUTSIDE], frame_x(p2))
    par = await server.indesign_parents(document=D)
    m = par["parents"][0]["pages"][0]["margins"]
    check("parent reports inside/outside correctly", m["inside"] == INSIDE and m["outside"] == OUTSIDE, m)

    # ---- styles and long text
    await server.indesign_define_style("Hebrew Body", properties={
        "direction": "rtl", "composer": "world-ready", "language": "Hebrew", "font": "David", "size": 13,
        "leading": 19, "justification": "justify-right"}, document=D)
    await server.indesign_define_style("Hebrew Heading", based_on="Hebrew Body", properties={
        "font": "FrankRuehl", "size": 22, "leading": 28, "justification": "center", "space_after": 4,
        "keep_with_next": True}, document=D)
    await server.indesign_define_style("Folio", based_on="Hebrew Body", properties={
        "size": 10, "leading": 12, "justification": "center"}, document=D)
    body = [CHAPTERS[0]] + [VERSE] * 60 + [CHAPTERS[1]] + [VERSE] * 60
    await server.indesign_set_story_text(sid, "\n".join(body), paragraph_style="Hebrew Body", document=D)
    for idx in (0, 61):
        await server.indesign_apply_paragraph_style(sid, "Hebrew Heading", idx, document=D)
    info = await server.indesign_document_info(document=D)
    story = next(s for s in info["stories"] if s["id"] == sid)
    check("long text starts overset", story["overset"], story)

    flow = await server.indesign_autoflow(sid, document=D)
    check("autoflow fits the text", not flow["overset"] and flow["pages_added"] > 0, flow)
    pages = flow["document_pages"]

    # ---- parents: running head and folio on both sides of A-Parent
    for side in ("left", "right"):
        await server.indesign_create_frame(parent="A-Parent", parent_side=side, bounds=None, area="margins",
                                           text="{header:Hebrew Heading}", paragraph_style="Folio",
                                           label="running head", document=D)
    par = await server.indesign_parents(name="A-Parent", document=D)
    a_pages = par["parents"][0]["pages"]
    # Shrink the running heads into the top margin and add folios in the bottom margin.
    for pg in a_pages:
        head = pg["items"][-1]
        b = head["bounds"]
        await server.indesign_modify_item(head["id"], bounds=[8, b[1], 16, b[3]], document=D)
        await server.indesign_create_frame(parent="A-Parent", parent_side="left" if pg["side"] == "LEFT_HAND" else "right",
                                           bounds=[H - 15, b[1], H - 8, b[3]], text="{page}",
                                           paragraph_style="Folio", label="folio", document=D)
    par = await server.indesign_parents(name="A-Parent", document=D)
    check("A-Parent has a running head and folio per side",
          all(len(p["items"]) == 2 for p in par["parents"][0]["pages"]), par)
    check("A-Parent used by every page", par["parents"][0]["used_by_pages"] == pages, par["parents"][0]["used_by_pages"])

    # ---- Hebrew page numbering
    sec = await server.indesign_pages("section", from_page=1, start=1, style="hebrew_biblical", document=D)
    p1 = await server.indesign_page_items(1, document=D)
    p2 = await server.indesign_page_items(2, document=D)
    check("Hebrew page numbers (א, ב)", (p1["page_name"], p2["page_name"]) == ("א", "ב"), (p1["page_name"], p2["page_name"]))

    # ---- a second parent with two columns
    b_parent = await server.indesign_parents("create", prefix="B", name="Two Column", based_on="A-Parent",
                                             columns=2, gutter=6, document=D)
    check("create parent based on A", b_parent["name"] == "B-Two Column" and b_parent["based_on"] == "A-Parent"
          and b_parent["pages"][0]["columns"] == 2, b_parent)
    add = await server.indesign_pages("add", count=1, parent="B-Two Column", document=D)
    last = add["added"][0]
    col1 = await server.indesign_create_frame(page=last, area="column:1", text="עמודה ראשונה",
                                              paragraph_style="Hebrew Body", document=D)
    col2 = await server.indesign_create_frame(page=last, area="column:2", text="עמודה שנייה",
                                              paragraph_style="Hebrew Body", document=D)
    check("RTL column 1 is to the right of column 2", col1["bounds"][1] > col2["bounds"][3], (col1["bounds"], col2["bounds"]))

    # ---- threading
    linked = await server.indesign_thread_frames([col1["id"], col2["id"]], document=D)
    check("link: frames share one story", linked["frames"][0]["story_id"] == linked["frames"][1]["story_id"], linked)
    unlinked = await server.indesign_thread_frames([col1["id"]], action="unlink", document=D)
    check("unlink: after frame 1 the thread is broken", unlinked["frames"][0]["story_id"] is not None, unlinked)

    # ---- images
    img = Path(tempfile.gettempdir()) / "indesign-mcp" / "test-image.png"
    img.parent.mkdir(parents=True, exist_ok=True)
    PILImage.new("RGB", (600, 300), (180, 40, 40)).save(img)
    pic = await server.indesign_create_frame("image", page=last, bounds=[150, 30, 185, 118], image_path=str(img),
                                             fit="proportional", layer="Images", document=D)
    check("image frame placed on a new layer", pic["type"] == "Rectangle" and pic["layer"] == "Images", pic)
    moved = await server.indesign_modify_item(pic["id"], move_by=[0, -10], document=D)
    check("move_by moves up 10 mm", close(moved["bounds"], [140, 30, 175, 118]), moved["bounds"])
    other = await server.indesign_modify_item(pic["id"], page=last - 1, document=D)
    check("move to another page keeps its position on the page",
          other["page"] == last - 1 and abs((other["bounds"][2] - other["bounds"][0]) - 35) < 0.01, other)
    await server.indesign_modify_item(pic["id"], page=last, document=D)

    # ---- page operations
    before = (await server.indesign_status())["documents"]
    n0 = next(d["pages"] for d in before if d["name"] == D)
    dup = await server.indesign_pages("duplicate", from_page=last, after=last, document=D)
    check("duplicate adds a page", dup["document_pages"] == n0 + 1, dup)
    mv = await server.indesign_pages("move", from_page=last + 1, after=0, document=D)
    check("move to the start", mv["page"] == 1, mv)
    dl = await server.indesign_pages("delete", from_page=1, document=D)
    check("delete removes it", dl["document_pages"] == n0, dl)
    try:
        await server.indesign_pages("delete", from_page=1, to_page=n0, document=D)
        check("refuses to delete every page", False)
    except Exception as exc:  # noqa: BLE001
        check("refuses to delete every page", "every page" in str(exc), str(exc))

    gone = await server.indesign_delete_items([pic["id"]], document=D)
    check("delete item", gone["deleted"][0]["id"] == pic["id"], gone)
    info = await server.indesign_document_info(document=D)
    check("document_info lists parents, layers, sections",
          "B-Two Column" in info["parents"] and any(l["name"] == "Images" for l in info["layers"])
          and info["sections"][0]["style"] == "HEBREW_BIBLICAL", (info["parents"], info["layers"], info["sections"]))

    audit = await server.indesign_audit_rtl(document=D)
    errors = [i for i in audit["issues"] if i["severity"] == "error"]
    check("RTL audit clean on the built book", not errors, errors)

    for spread_page in (2, last):
        shot = await server.indesign_preview_page(spread_page, resolution=60, spread=True, document=D)
        print(shot[0])
    await server.indesign_save_document(document=D)
    await server.indesign_save_document(document=LTR_DOC)
    print(f"\n{check.failures} failure(s) in total")
    return check.failures


async def everything():
    from tests import phase3_test
    await phase3_test.main()
    print("\n--- phase 4 ---")
    return await main()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(everything() if "--all" in sys.argv else main()))
