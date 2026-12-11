"""Unit tests for the comparison engine (no InDesign needed).

Run:  .venv\\Scripts\\python.exe -m tests.test_proofing
"""

import tempfile
import zipfile
from pathlib import Path

from indesign_mcp import proofing
from tests.smoke_test import check

QAMATS, PATAH, SHEVA, DAGESH, HIRIQ, SHIN_DOT, TIPCHA = "ָ", "ַ", "ְ", "ּ", "ִ", "ׁ", "֖"
BET, RESH, ALEF, SHIN, YOD, TAV = "ב", "ר", "א", "ש", "י", "ת"
BARA = BET + QAMATS + DAGESH + RESH + QAMATS + ALEF          # בָּרָא
BARA_PATAH = BET + QAMATS + DAGESH + RESH + PATAH + ALEF     # second vowel changed
BEREISHIS = BET + SHEVA + DAGESH + RESH + "ֵ" + ALEF + SHIN + HIRIQ + SHIN_DOT + YOD + TAV
BEREISHIS_REORDERED = BET + DAGESH + SHEVA + RESH + "ֵ" + ALEF + SHIN + SHIN_DOT + HIRIQ + YOD + TAV
BEREISHIS_TIPCHA = BET + SHEVA + DAGESH + RESH + "ֵ" + ALEF + SHIN + HIRIQ + SHIN_DOT + TIPCHA + YOD + TAV


def run(layout: str, source: str, **kw):
    opts = dict(mode=kw.pop("mode", "exact"), ignore_typographic=kw.pop("ignore_typographic", True),
                ignore_punctuation=kw.pop("ignore_punctuation", False),
                paragraph_breaks=kw.pop("paragraph_breaks", True))
    lay = proofing.tokenize([(i * 1000, t) for i, t in enumerate(layout.split("\n"))], **opts)
    src = proofing.tokenize([(None, t) for t in source.split("\n")], **opts)
    return proofing.compare(lay, src)


def main():
    r = run(f"{BEREISHIS} {BARA}\nEnglish line.", f"{BEREISHIS} {BARA}\nEnglish line.")
    check("identical texts: no differences", r["differences_total"] == 0 and r["similarity"] == 1.0, r)

    r = run(f"{BEREISHIS} {BARA_PATAH}", f"{BEREISHIS} {BARA}")
    d = r["differences"][0] if r["differences"] else {}
    check("one vowel changed is found", r["counts"]["changed"] == 1, r)
    check("vowel change explained letter by letter",
          d.get("details") and "letter 2" in d["details"][0] and "qamats" in d["details"][0] and "patah" in d["details"][0],
          d.get("details"))

    r = run(BEREISHIS_REORDERED, BEREISHIS)
    check("same marks in another order count as equal", r["differences_total"] == 0, r)

    r = run(BEREISHIS_TIPCHA, BEREISHIS)
    check("exact mode sees a missing ta'am", r["differences_total"] == 1, r)
    r = run(BEREISHIS_TIPCHA, BEREISHIS, mode="ignore_teamim")
    check("ignore_teamim ignores it", r["differences_total"] == 0, r)
    r = run(BARA_PATAH, BARA, mode="ignore_teamim")
    check("ignore_teamim still sees nikud", r["differences_total"] == 1, r)
    r = run(BARA_PATAH, BET + RESH + ALEF, mode="letters")
    check("letters mode ignores all marks", r["differences_total"] == 0, r)

    r = run("one two four", "one two three four")
    check("missing word reported", r["counts"]["missing_from_layout"] == 1 and r["differences"][0]["source"] == "three"
          and r["differences"][0]["index"] is not None, r)
    r = run("one two extra three", "one two three")
    check("extra word reported", r["counts"]["extra_in_layout"] == 1 and r["differences"][0]["layout"] == "extra", r)

    r = run("one two\nthree", "one two three")
    check("extra paragraph break reported", r["counts"]["paragraph_breaks"] == 1
          and r["differences"][0]["type"] == "paragraph_break_extra", r)
    r = run("one two\nthree", "one two three", paragraph_breaks=False)
    check("paragraph breaks can be ignored", r["differences_total"] == 0, r)
    r = run("one\n\n\ntwo", "one\ntwo")
    check("blank paragraphs don't count", r["differences_total"] == 0, r)

    r = run("Rashi’s “comment” – here", "Rashi's \"comment\" - here")
    check("typographic variants ignored by default", r["differences_total"] == 0, r)
    r = run("Rashi’s", "Rashi's", ignore_typographic=False)
    check("typographic variants can be compared", r["differences_total"] == 1, r)
    r = run("רש״י", 'רש"י')
    check("gershayim equals straight double quote by default", r["differences_total"] == 0, r)
    r = run("word, word.", "word word", ignore_punctuation=True)
    check("punctuation can be ignored", r["differences_total"] == 0, r)
    r = run("a­b‏c", "abc")
    check("soft hyphens and direction marks are invisible to comparison", r["differences_total"] == 0, r)

    # .docx reading
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "source.docx"
        body = ("<w:document xmlns:w=\"http://schemas.openxmlformats.org/wordprocessingml/2006/main\"><w:body>"
                f"<w:p><w:r><w:t>{BEREISHIS} </w:t></w:r><w:r><w:t>{BARA}</w:t></w:r></w:p>"
                "<w:p><w:r><w:t>English</w:t><w:br/><w:t>line</w:t></w:r></w:p></w:body></w:document>")
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("word/document.xml", body.encode("utf-8"))
        paras = proofing.read_source(None, str(p))
        check("docx paragraphs and line breaks read", paras == [f"{BEREISHIS} {BARA}", "English", "line"], paras)

    print(f"\n{check.failures} failure(s)")
    return check.failures


if __name__ == "__main__":
    raise SystemExit(main())
