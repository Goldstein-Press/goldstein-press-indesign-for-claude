// Phase 2: raw data for audits. The analysis runs in Python (audits.py).

function __auditStories(d, args) {
    if (args.story_ids && args.story_ids.length) {
        var out = [];
        for (var i = 0; i < args.story_ids.length; i++) out.push(__story(d, args.story_ids[i]));
        return { list: out, total: out.length };
    }
    var all = d.stories.everyItem().getElements();
    var offset = args.story_offset || 0, limit = args.story_limit || 50;
    return { list: all.slice(offset, offset + limit), total: all.length };
}

__TOOLS.paragraphData = function (args) {
    var d = __doc(args);
    var sel = __auditStories(d, args);
    var stories = [];
    for (var i = 0; i < sel.list.length; i++) {
        var s = sel.list[i];
        if (!s.paragraphs.length) { stories.push({ id: s.id, paragraphs: [] }); continue; }
        var e = s.paragraphs.everyItem();
        var text = __arr(e.contents), dir = __arr(e.paragraphDirection), comp = __arr(e.composer),
            lang = __arr(e.appliedLanguage), style = __arr(e.appliedParagraphStyle);
        var paras = [];
        for (var p = 0; p < text.length; p++) {
            paras.push([String(text[p]), String(dir[p]), String(comp[p]), __name(lang[p]), __name(style[p])]);
        }
        stories.push({ id: s.id, overset: s.overflows, paragraphs: paras });
    }
    return { stories_total: sel.total, stories: stories };
};

__TOOLS.fontRunData = function (args) {
    var d = __doc(args);
    var sel = __auditStories(d, args);
    var stories = [];
    for (var i = 0; i < sel.list.length; i++) {
        var s = sel.list[i];
        if (!s.textStyleRanges.length) { stories.push({ id: s.id, runs: [] }); continue; }
        var e = s.textStyleRanges.everyItem();
        var text = __arr(e.contents), idx = __arr(e.index), font = __arr(e.appliedFont);
        var runs = [];
        for (var r = 0; r < text.length; r++) {
            var f = font[r], name = null, loc = null, status = null;
            try { name = typeof f == "string" ? f : f.name; } catch (x) {}
            try { status = String(f.status); } catch (x) {}
            try { loc = f.location; } catch (x) {}
            runs.push([idx[r], String(text[r]), name, loc, status]);
        }
        stories.push({ id: s.id, runs: runs });
    }
    var fonts = [];
    var fl = d.fonts.everyItem().getElements();
    for (var k = 0; k < fl.length; k++) {
        var loc2 = null;
        try { loc2 = fl[k].location; } catch (x) {}
        fonts.push({ name: fl[k].name, status: String(fl[k].status), location: loc2 });
    }
    return { stories_total: sel.total, stories: stories, fonts: fonts };
};

// Pages for a list of [story_id, kind, index] where kind is "p" (paragraph)
// or "c" (character index in the story). Overset text has no page.
__TOOLS.locate = function (args) {
    var d = __doc(args);
    var out = [];
    for (var i = 0; i < args.items.length; i++) {
        var it = args.items[i], page = null, pageName = null;
        try {
            var s = d.stories.itemByID(Number(it[0]));
            var t = it[1] == "p" ? s.paragraphs[it[2]] : s.characters[it[2]];
            var frames = t.parentTextFrames;
            if (frames.length && frames[0].parentPage) {
                page = frames[0].parentPage.documentOffset + 1;
                pageName = frames[0].parentPage.name;
            }
        } catch (e) {}
        out.push([page, pageName]);
    }
    return out;
};
