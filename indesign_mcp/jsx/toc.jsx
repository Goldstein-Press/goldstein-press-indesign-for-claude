// Phase 7: tables of contents, using InDesign's own TOC styles, so a TOC
// stays live (Layout > Update Table of Contents works on it as usual).

var __PAGENUM = { after: "AFTER_ENTRY", before: "BEFORE_ENTRY", none: "NONE" };
var __NUMPARA = { full: "INCLUDE_FULL_PARAGRAPH", numbers_only: "INCLUDE_NUMBERS_ONLY", exclude: "EXCLUDE_NUMBERS" };

// TOC entries name grouped styles "Group:Style"; the rest of the server uses "Group/Style".
function __tocName(style) {
    var parts = [style.name], p = style.parent;
    while (p && p.constructor && p.constructor.name == "ParagraphStyleGroup") { parts.unshift(p.name); p = p.parent; }
    return parts.join(":");
}

function __tocStyle(doc, name, create) {
    var ts = doc.tocStyles.itemByName(name);
    if (ts.isValid) return ts;
    if (create) return doc.tocStyles.add({ name: name });
    var names = doc.tocStyles.everyItem().name;
    throw Error("No TOC style named '" + name + "' (have: " + names.join(", ") + ")");
}

// itemByName doesn't find entries whose name has a group ("Group:Style").
function __tocEntry(ts, name) {
    for (var i = 0; i < ts.tocStyleEntries.length; i++)
        if (ts.tocStyleEntries[i].name == name) return ts.tocStyleEntries[i];
    return null;
}

function __styleOrNull(v) {
    try { return v && v.isValid && v.name ? v : null; } catch (e) { return null; }
}

function __styleLabel(s) {
    s = __styleOrNull(s);
    if (!s) return null;
    try { return __tocName(s).replace(/:/g, "/"); } catch (e) { return s.name; }
}

function __describeTocStyle(ts) {
    var entries = [];
    for (var i = 0; i < ts.tocStyleEntries.length; i++) {
        var e = ts.tocStyleEntries[i];
        var pos = __enumName(e.pageNumberPosition);
        for (var k in __PAGENUM) if (__PAGENUM[k] == pos) pos = k;
        entries.push({ style: e.name.replace(/:/g, "/"), format_style: __styleLabel(e.formatStyle), level: e.level,
                       page_number: pos, separator: e.separator, page_number_style: __styleLabel(e.pageNumberStyle),
                       separator_style: __styleLabel(e.separatorStyle), sort: e.sortAlphabet });
    }
    var np = __enumName(ts.numberedParagraphs);
    for (var k2 in __NUMPARA) if (__NUMPARA[k2] == np) np = k2;
    return { name: ts.name, title: ts.title, title_style: __styleLabel(ts.titleStyle), entries: entries,
             include_hidden_layers: ts.includeHidden, include_book_documents: ts.includeBookDocuments,
             pdf_bookmarks: ts.createBookmarks, run_in: ts.runIn, numbered_paragraphs: np };
}

function __tocStories(doc) {
    var out = [];
    for (var i = 0; i < doc.stories.length; i++) {
        var s = doc.stories[i];
        if (s.storyType != StoryTypes.TOC_STORY) continue;
        var frames = [], pages = [];
        for (var j = 0; j < s.textContainers.length; j++) {
            var f = s.textContainers[j];
            frames.push(f.id);
            try { if (f.parentPage) pages.push(f.parentPage.documentOffset + 1); } catch (e) {}
        }
        var first = s.paragraphs.length ? __fromID(s.paragraphs[0].contents).replace(/\n$/, "") : "";
        out.push({ story_id: s.id, frames: frames, pages: pages, paragraphs: s.paragraphs.length,
                   first_line: first, toc_style: s.label ? s.label.replace(/^toc:/, "") : null, overset: s.overflows });
    }
    return out;
}

function __tocIds(doc) {
    var ids = {};
    for (var i = 0; i < doc.stories.length; i++)
        if (doc.stories[i].storyType == StoryTypes.TOC_STORY) ids[doc.stories[i].id] = true;
    return ids;
}

// Paragraphs in the source documents that the TOC style picks up (this document only).
function __countSources(doc, ts) {
    var n = 0;
    for (var i = 0; i < ts.tocStyleEntries.length; i++) {
        var st = __findStyle(doc, "paragraph", ts.tocStyleEntries[i].name.replace(/:/g, "/"));
        if (!st) continue;
        app.findGrepPreferences = NothingEnum.NOTHING;
        app.findGrepPreferences.appliedParagraphStyle = st;
        app.findGrepPreferences.findWhat = "^.";
        try {
            var hits = doc.findGrep();
            for (var h = 0; h < hits.length; h++)
                if (hits[h].parentStory.storyType != StoryTypes.TOC_STORY) n++;
        } finally { app.findGrepPreferences = NothingEnum.NOTHING; }
    }
    return n;
}

__TOOLS.tocStyleDefine = function (args) {
    var d = __doc(args);
    var ts = __tocStyle(d, args.name, true);
    if (args.title !== undefined && args.title !== null) ts.title = __toID(args.title);
    if (args.title_style) ts.titleStyle = __requireStyle(d, "paragraph", args.title_style);
    if (args.include_hidden_layers !== undefined && args.include_hidden_layers !== null) ts.includeHidden = args.include_hidden_layers;
    if (args.include_book_documents !== undefined && args.include_book_documents !== null) ts.includeBookDocuments = args.include_book_documents;
    if (args.pdf_bookmarks !== undefined && args.pdf_bookmarks !== null) ts.createBookmarks = args.pdf_bookmarks;
    if (args.run_in !== undefined && args.run_in !== null) ts.runIn = args.run_in;
    if (args.numbered_paragraphs) {
        var np = __NUMPARA[args.numbered_paragraphs];
        if (!np) throw Error("numbered_paragraphs must be full, numbers_only or exclude");
        ts.numberedParagraphs = NumberedParagraphsOptions[np];
    }
    if (args.entries) {
        if (!args.entries.length) throw Error("A TOC style needs at least one entry");
        var wanted = {}, order = [];
        for (var i = 0; i < args.entries.length; i++) {
            var spec = args.entries[i];
            var src = __requireStyle(d, "paragraph", spec.style);
            var key = __tocName(src);
            wanted[key] = spec; order.push(key);
        }
        // Add the new entries before removing old ones: InDesign won't let a
        // TOC style drop to zero entries.
        for (var j = 0; j < order.length; j++) {
            if (!__tocEntry(ts, order[j])) ts.tocStyleEntries.add({ name: order[j] });
        }
        for (var r = ts.tocStyleEntries.length - 1; r >= 0; r--) {
            if (!wanted.hasOwnProperty(ts.tocStyleEntries[r].name)) ts.tocStyleEntries[r].remove();
        }
        for (var m = 0; m < order.length; m++) {
            var sp = wanted[order[m]], e = __tocEntry(ts, order[m]);
            // With no format_style the entry is set in the heading's own style.
            e.formatStyle = __requireStyle(d, "paragraph", sp.format_style || sp.style);
            e.level = sp.level || 1;
            var pn = __PAGENUM[sp.page_number || "after"];
            if (!pn) throw Error("page_number must be after, before or none");
            e.pageNumberPosition = PageNumberPosition[pn];
            e.separator = sp.separator === undefined || sp.separator === null ? "^t" : sp.separator;
            if (sp.page_number_style !== undefined) e.pageNumberStyle = sp.page_number_style ? __requireStyle(d, "character", sp.page_number_style) : d.characterStyles[0];
            if (sp.separator_style !== undefined) e.separatorStyle = sp.separator_style ? __requireStyle(d, "character", sp.separator_style) : d.characterStyles[0];
            if (sp.sort !== undefined) e.sortAlphabet = !!sp.sort;
        }
    }
    if (!ts.tocStyleEntries.length) throw Error("TOC style '" + ts.name + "' has no entries yet: give entries");
    return __describeTocStyle(ts);
};

__TOOLS.tocList = function (args) {
    var d = __doc(args), styles = [];
    for (var i = 0; i < d.tocStyles.length; i++) styles.push(__describeTocStyle(d.tocStyles[i]));
    return { toc_styles: styles, tocs: __tocStories(d) };
};

function __bookHolding(d) {
    for (var i = 0; i < app.books.length; i++) {
        var b = app.books[i];
        for (var j = 0; j < b.bookContents.length; j++) {
            try { if (b.bookContents[j].fullName.fsName.toLowerCase() == d.fullName.fsName.toLowerCase()) return b; } catch (e) {}
        }
    }
    return null;
}

// The book to build from: args.book, or (for a style already set to include
// book documents) the open book that holds this document.
function __tocBook(args, ts) {
    var d = __doc(args);
    if (!args.book) {
        if (!ts.includeBookDocuments) return undefined;
        var held = __bookHolding(d);
        if (!held) throw Error("TOC style '" + ts.name + "' includes book documents, but no open book holds " + d.name + ": give book");
        return held;
    }
    var b = __book({ book: args.book });
    var inBook = false;
    for (var i = 0; i < b.bookContents.length; i++) {
        try { if (b.bookContents[i].fullName.fsName.toLowerCase() == d.fullName.fsName.toLowerCase()) inBook = true; } catch (e) {}
    }
    if (!inBook) throw Error("'" + d.name + "' is not in the book '" + b.name + "'");
    ts.includeBookDocuments = true;
    return b;
}

__TOOLS.tocCreate = function (args) {
    var d = __doc(args), ts = __tocStyle(d, args.toc_style, false);
    if (!ts.tocStyleEntries.length) throw Error("TOC style '" + ts.name + "' has no entries");
    var b = __tocBook(args, ts);
    var before = __tocIds(d);
    var placeholder = null, page, bounds;
    if (args.frame_id) {
        placeholder = __item(d, args.frame_id);
        if (!(placeholder instanceof TextFrame)) throw Error("Item " + args.frame_id + " is not a text frame");
        if (placeholder.parentStory.contents.length || placeholder.previousTextFrame || placeholder.nextTextFrame)
            throw Error("Frame " + args.frame_id + " has text or is threaded: give an empty, unthreaded frame");
        page = placeholder.parentPage;
        bounds = placeholder.geometricBounds;
    } else {
        page = __page(d, args.page || 1);
        bounds = __area(d, page, args);
    }
    var stories = d.createTOC(ts, true, b, [bounds[1], bounds[0]]);
    if (!stories || !stories.length) throw Error("InDesign made no TOC");
    var s = stories[0];
    if (before[s.id]) {
        return { story_id: s.id, replaced_existing: true, note: "A TOC of this style already existed; it was updated where it is. "
                 + "Use action 'update', or delete it first to place a new one.", toc: __tocResult(d, s, ts, b) };
    }
    var f = s.textContainers[0];
    f.move(page);
    var tp = f.textFramePreferences;
    if (placeholder) {
        try { f.appliedObjectStyle = placeholder.appliedObjectStyle; } catch (e) {}
        var pp = placeholder.textFramePreferences;
        tp.textColumnCount = pp.textColumnCount; tp.textColumnGutter = pp.textColumnGutter;
        tp.insetSpacing = pp.insetSpacing; tp.verticalJustification = pp.verticalJustification;
        f.itemLayer = placeholder.itemLayer;
        placeholder.remove();
    }
    f.geometricBounds = bounds;
    if (args.columns) tp.textColumnCount = args.columns;
    if (args.gutter !== undefined && args.gutter !== null) tp.textColumnGutter = args.gutter;
    s.label = "toc:" + ts.name;
    return __tocResult(d, s, ts, b);
};

function __tocResult(d, s, ts, b) {
    var frames = [];
    for (var i = 0; i < s.textContainers.length; i++) frames.push(s.textContainers[i].id);
    var f = s.textContainers[0], page = null;
    try { page = f.parentPage.documentOffset + 1; } catch (e) {}
    var titled = ts.title ? 1 : 0;
    var entries = s.contents.length ? s.paragraphs.length - titled : 0;
    var r = { story_id: s.id, toc_style: ts.name, frames: frames, page: page, entries: entries, overset: s.overflows,
              text: __fromID(s.contents) };
    if (r.text.length > 4000) r.text = r.text.substr(0, 4000) + "\n… (" + s.paragraphs.length + " paragraphs)";
    if (!b) {
        var sources = __countSources(d, ts);
        r.headings_found = sources;
        if (sources != entries) r.note = "The TOC has " + entries + " entries but " + sources + " headings use its styles "
            + "(empty headings, hidden layers or pasteboard text can account for it)";
    }
    if (entries == 0) r.note = "The TOC is empty: no text uses the styles in TOC style '" + ts.name + "'";
    return r;
}

// Regenerate TOCs in place. With no toc_style, every TOC style that has a TOC
// in the document; InDesign has no way to ask a story which style made it, so
// each style is regenerated and any TOC that appears where none was is removed.
__TOOLS.tocUpdate = function (args) {
    var d = __doc(args), out = [], skipped = [];
    var list = [];
    if (args.toc_style) list.push(__tocStyle(d, args.toc_style, false));
    else for (var i = 0; i < d.tocStyles.length; i++) list.push(d.tocStyles[i]);
    for (var k = 0; k < list.length; k++) {
        var ts = list[k];
        if (!ts.tocStyleEntries.length) { if (args.toc_style) throw Error("TOC style '" + ts.name + "' has no entries"); continue; }
        var before = __tocIds(d);
        var b = __tocBook(args, ts);
        var stories;
        try { stories = d.createTOC(ts, true, b, undefined); }
        catch (e) { skipped.push({ toc_style: ts.name, reason: String(e.message || e) }); continue; }
        var s = stories && stories.length ? stories[0] : null;
        if (!s) continue;
        if (!before[s.id]) {
            var gone = [];
            for (var j = s.textContainers.length - 1; j >= 0; j--) gone.push(s.textContainers[j]);
            for (var g = 0; g < gone.length; g++) gone[g].remove();
            skipped.push({ toc_style: ts.name, reason: "no TOC of this style in the document (use action 'create')" });
            continue;
        }
        if (!s.label) s.label = "toc:" + ts.name;
        out.push(__tocResult(d, s, ts, b));
    }
    if (args.toc_style && !out.length) throw Error(skipped.length ? skipped[0].reason : "Nothing updated");
    return { updated: out, skipped: skipped };
};
