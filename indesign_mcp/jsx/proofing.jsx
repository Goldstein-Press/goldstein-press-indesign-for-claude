// Phase 3: proofing. Search, story text with offsets, and region geometry.

function __flatten(a) {
    var out = [];
    (function walk(x) {
        for (var i = 0; i < x.length; i++) { if (x[i] instanceof Array) walk(x[i]); else out.push(x[i]); }
    })(a);
    return out;
}

// Index of the paragraph containing character `ci`, given sorted paragraph starts.
function __paraOf(starts, ci) {
    var lo = 0, hi = starts.length - 1;
    while (lo < hi) {
        var mid = (lo + hi + 1) >> 1;
        if (starts[mid] <= ci) lo = mid; else hi = mid - 1;
    }
    return lo;
}

function __pageOf(text) {
    try {
        var f = text.parentTextFrames;
        if (f.length && f[0].parentPage) return [f[0].parentPage.documentOffset + 1, f[0].parentPage.name];
    } catch (e) {}
    return [null, null];
}

function __setFind(args) {
    app.findTextPreferences = NothingEnum.NOTHING;
    app.findGrepPreferences = NothingEnum.NOTHING;
    var o = app.findChangeTextOptions;
    o.caseSensitive = args.case_sensitive !== false;
    o.wholeWord = !!args.whole_word;
    o.ignoreDiacritics = !!args.ignore_diacritics;
    o.includeFootnotes = true;
    o.includeMasterPages = !!args.include_master_pages;
    var g = app.findChangeGrepOptions;
    g.includeFootnotes = true;
    g.includeMasterPages = !!args.include_master_pages;
}

function __clearFind() {
    app.findTextPreferences = NothingEnum.NOTHING;
    app.findGrepPreferences = NothingEnum.NOTHING;
}

__TOOLS.findText = function (args) {
    var d = __doc(args);
    var scope = args.story_id !== undefined && args.story_id !== null ? __story(d, args.story_id) : d;
    __setFind(args);
    var hits;
    try {
        if (args.grep) {
            app.findGrepPreferences.findWhat = args.grep;
            hits = scope.findGrep();
        } else {
            app.findTextPreferences.findWhat = __toID(args.text);
            hits = scope.findText();
        }
    } finally { __clearFind(); }
    hits = __flatten(hits);

    var limit = args.limit || 100, ctxLen = args.context || 30;
    var starts = {}, out = [];
    for (var i = 0; i < hits.length && out.length < limit; i++) {
        var h = hits[i], s = h.parentStory;
        if (!starts[s.id]) starts[s.id] = __arr(s.paragraphs.everyItem().index);
        var ci = h.index, len = h.characters.length;
        var all = s.characters.length;
        var a = Math.max(0, ci - ctxLen), b = Math.min(all - 1, ci + len + ctxLen - 1);
        var context = "";
        try { context = String(s.characters.itemByRange(a, b).contents); } catch (e) {}
        var pg = __pageOf(h);
        out.push({
            story_id: s.id,
            paragraph: __paraOf(starts[s.id], ci),
            index: ci,
            text: __fromID(String(h.contents)),
            context: __fromID(context),
            page: pg[0],
            page_name: pg[1]
        });
    }
    return { total: hits.length, shown: out.length, matches: out };
};

// Story text from paragraph `start` for `count` paragraphs (all by default),
// with each paragraph's story character index, for comparison and locating.
__TOOLS.storyWithOffsets = function (args) {
    var d = __doc(args);
    var s = __story(d, args.story_id);
    var total = s.paragraphs.length;
    if (!total) return { story_id: s.id, paragraphs_total: 0, paragraphs: [] };
    var start = Math.max(0, args.start || 0);
    var end = args.count ? Math.min(total, start + args.count) : total;
    var e = s.paragraphs.everyItem();
    var text = __arr(e.contents), idx = __arr(e.index);
    // Tables sit in the story as one anchor character (U+0016). Unless told not
    // to, read their cells in place, row by row, each cell paragraph tagged with
    // the anchor's position (entries: [story index, text, paragraph, in_table]).
    var anchors = {};
    if (args.include_tables !== false) {
        for (var t = 0; t < s.tables.length; t++) anchors[s.tables[t].storyOffset.index] = s.tables[t];
    }
    var out = [];
    for (var i = start; i < end; i++) {
        var tx = String(text[i]);
        if (tx.indexOf("\u0016") < 0 || args.include_tables === false) { out.push([idx[i], tx, i, 0]); continue; }
        var pieces = tx.split("\u0016"), at = idx[i];
        for (var k = 0; k < pieces.length; k++) {
            if (pieces[k].replace(/[\r\n]/g, "").length) out.push([at, pieces[k], i, 0]);
            at += pieces[k].length;
            if (k < pieces.length - 1) {
                var tb = anchors[at];
                if (tb) {
                    var cells = tb.cells;
                    for (var c = 0; c < cells.length; c++) {
                        var cps = cells[c].paragraphs;
                        for (var q = 0; q < cps.length; q++) out.push([at, String(cps[q].contents), i, 1]);
                    }
                }
                at += 1;
            }
        }
    }
    return { story_id: s.id, paragraphs_total: total, start: start, tables: s.tables.length, paragraphs: out };
};

// Bounding box [top, left, bottom, right] (page coordinates, document units)
// of a text object on its first page.
function __textBox(t) {
    var lines = t.lines;
    var page = null, top = 1e9, bottom = -1e9, left = 1e9, right = -1e9;
    for (var i = 0; i < lines.length; i++) {
        var ln = lines[i];
        var f = ln.parentTextFrames;
        if (!f.length || !f[0].parentPage) continue;
        var p = f[0].parentPage;
        if (page === null) page = p;
        if (p.id != page.id) break; // only the first page
        top = Math.min(top, ln.baseline - ln.ascent);
        bottom = Math.max(bottom, ln.baseline + ln.descent);
        // Horizontal extent of the part of `t` on this line.
        var chars = t.characters, first = Math.max(ln.index, t.index), last = Math.min(ln.index + ln.characters.length, t.index + t.characters.length) - 1;
        var a = t.parentStory.characters[first], b = t.parentStory.characters[last];
        var xs = [a.horizontalOffset, a.endHorizontalOffset, b.horizontalOffset, b.endHorizontalOffset];
        for (var k = 0; k < xs.length; k++) { left = Math.min(left, xs[k]); right = Math.max(right, xs[k]); }
    }
    if (page === null) throw Error("That text is overset: it isn't on any page");
    var spans = lines.length > 1 && lines[lines.length - 1].parentTextFrames.length &&
        lines[lines.length - 1].parentTextFrames[0].parentPage && lines[lines.length - 1].parentTextFrames[0].parentPage.id != page.id;
    return { page: page, bounds: [top, left, bottom, right], continues_on_next_page: !!spans };
}

__TOOLS.regionBounds = function (args) {
    var d = __doc(args);
    var r;
    if (args.target == "paragraph") {
        var s = __story(d, args.story_id);
        var n = Number(args.paragraph);
        if (!(n >= 0 && n < s.paragraphs.length)) throw Error("Paragraph " + n + " is out of range");
        r = __textBox(s.paragraphs[n]);
        if (args.full_width) {
            // Widen to the frame so the whole measure (and alignment) is visible.
            var fb = s.paragraphs[n].parentTextFrames[0].geometricBounds;
            r.bounds[1] = Math.min(r.bounds[1], fb[1]);
            r.bounds[3] = Math.max(r.bounds[3], fb[3]);
        }
    } else if (args.target == "text") {
        var scope = args.story_id !== undefined && args.story_id !== null ? __story(d, args.story_id) : d;
        __setFind(args);
        var hits;
        try {
            app.findTextPreferences.findWhat = __toID(args.text);
            hits = __flatten(scope.findText());
        } finally { __clearFind(); }
        var occ = args.occurrence || 1;
        if (hits.length < occ) throw Error("Found " + hits.length + " match(es) for that text; occurrence " + occ + " doesn't exist");
        r = __textBox(hits[occ - 1]);
        r.matches = hits.length;
    } else if (args.target == "item") {
        var it = d.pageItems.itemByID(Number(args.item_id));
        if (!it.isValid) throw Error("No page item with id " + args.item_id);
        if (!it.parentPage) throw Error("That item is on the pasteboard, not a page");
        r = { page: it.parentPage, bounds: it.visibleBounds, continues_on_next_page: false };
    } else if (args.target == "bounds") {
        r = { page: __page(d, args.page), bounds: args.bounds, continues_on_next_page: false };
    } else {
        throw Error("target must be paragraph, text, item or bounds");
    }
    return {
        page: r.page.documentOffset + 1,
        page_name: r.page.name,
        page_bounds: r.page.bounds,
        bounds: r.bounds,
        units: __unitsName(d),
        continues_on_next_page: r.continues_on_next_page,
        matches: r.matches || null
    };
};

// ---- Hebrew mark order: read every paragraph with Hebrew marks (body and table cells)
// entries: [story_id, table (-1 for body), cell (-1), paragraph, text]
__TOOLS.markTexts = function (args) {
    var d = __doc(args), out = [], re = /[\u0591-\u05C7]/;
    var all = d.stories, ids = [];
    if (args.story_ids && args.story_ids.length) ids = args.story_ids;
    else for (var i = 0; i < all.length; i++) ids.push(all[i].id);
    var start = args.story_offset || 0, end = Math.min(ids.length, start + (args.story_limit || ids.length));
    for (var si = start; si < end; si++) {
        var s = __story(d, ids[si]);
        if (!s.paragraphs.length) continue;
        var texts = __arr(s.paragraphs.everyItem().contents);
        for (var p = 0; p < texts.length; p++) if (re.test(texts[p])) out.push([s.id, -1, -1, p, texts[p]]);
        if (args.include_tables === false) continue;
        for (var t = 0; t < s.tables.length; t++) {
            var cells = s.tables[t].cells;
            for (var c = 0; c < cells.length; c++) {
                var cp = cells[c].paragraphs;
                if (!cp.length) continue;
                var ct = __arr(cp.everyItem().contents);
                for (var q = 0; q < ct.length; q++) if (re.test(ct[q])) out.push([s.id, t, c, q, ct[q]]);
            }
        }
    }
    return { stories_total: ids.length, entries: out };
};

// fixes: [story_id, table, cell, paragraph, [[offset, old, new], ...]]
// Only rewrites a mark run when all its characters share the same formatting.
__TOOLS.markFix = function (args) {
    var d = __doc(args), done = 0, mismatch = [], mixed = [];
    function sig(ch) {
        var f = "";
        try { f = ch.appliedFont.name; } catch (e) {}
        var col = ""; try { col = ch.fillColor.name; } catch (e) {}
        return [ch.appliedCharacterStyle.name, f, ch.pointSize, col, ch.fillTint, ch.position].join("|");
    }
    for (var i = 0; i < args.fixes.length; i++) {
        var fx = args.fixes[i], s = __story(d, fx[0]);
        var para = fx[1] < 0 ? s.paragraphs[fx[3]] : s.tables[fx[1]].cells[fx[2]].paragraphs[fx[3]];
        var ch = para.characters;
        for (var k = fx[4].length - 1; k >= 0; k--) {
            var off = fx[4][k][0], oldS = fx[4][k][1], newS = fx[4][k][2];
            var r = ch.itemByRange(off, off + oldS.length - 1);
            var cur = r.contents;
            if (cur instanceof Array) cur = cur.join("");
            if (cur != oldS) { mismatch.push([fx[0], fx[1], fx[2], fx[3], off]); continue; }
            var s0 = sig(ch[off]), same = true;
            for (var m = 1; m < oldS.length; m++) if (sig(ch[off + m]) != s0) { same = false; break; }
            if (!same) { mixed.push([fx[0], fx[1], fx[2], fx[3], off]); continue; }
            r.contents = newS;
            done++;
        }
    }
    return { letters_fixed: done, mismatched: mismatch, mixed_formatting: mixed };
};
