// Phase 4: layout. Frames, threading, pages, parents, margins, sections.

// ------------------------------------------------------------ geometry

function __isLtr(doc) {
    return doc.documentPreferences.pageBinding != PageBindingOptions.RIGHT_TO_LEFT;
}

// InDesign stores facing-page margins as left/right, but what they mean
// depends on binding: left = inside for LTR books, right = inside for RTL.
function __insideOutside(doc, mp) {
    return __isLtr(doc) ? { inside: mp.left, outside: mp.right } : { inside: mp.right, outside: mp.left };
}

function __setInsideOutside(doc, mp, inside, outside) {
    if (__isLtr(doc)) { if (inside !== undefined) mp.left = inside; if (outside !== undefined) mp.right = outside; }
    else { if (inside !== undefined) mp.right = inside; if (outside !== undefined) mp.left = outside; }
}

// Margin area of a page (or parent page) as [top, left, bottom, right].
function __marginBox(doc, page) {
    var b = page.bounds, mp = page.marginPreferences;
    var left, right;
    if (page.side == PageSideOptions.SINGLE_SIDED || !doc.documentPreferences.facingPages) {
        left = mp.left; right = mp.right;
    } else {
        var io = __insideOutside(doc, mp);
        if (page.side == PageSideOptions.LEFT_HAND) { left = io.outside; right = io.inside; }
        else { left = io.inside; right = io.outside; }
    }
    return [b[0] + mp.top, b[1] + left, b[2] - mp.bottom, b[3] - right];
}

// Resolve an area name or explicit bounds on a page.
function __area(doc, page, args) {
    if (args.bounds) return args.bounds;
    var area = args.area || "margins";
    var b = page.bounds;
    if (area == "page") return [b[0], b[1], b[2], b[3]];
    if (area == "bleed") {
        var dp = doc.documentPreferences;
        return [b[0] - dp.documentBleedTopOffset, b[1] - dp.documentBleedInsideOrLeftOffset,
                b[2] + dp.documentBleedBottomOffset, b[3] + dp.documentBleedOutsideOrRightOffset];
    }
    var m = __marginBox(doc, page);
    if (area == "margins") return m;
    var col = /^column:(\d+)$/.exec(area);
    if (col) {
        var n = Number(col[1]), pos = page.marginPreferences.columnsPositions;
        var count = pos.length / 2;
        if (n < 1 || n > count) throw Error("Page has " + count + " column(s); column " + n + " doesn't exist");
        // Columns count from the reading side: right to left in RTL books.
        var k = __isLtr(doc) ? n - 1 : count - n;
        return [m[0], m[1] + pos[2 * k], m[2], m[1] + pos[2 * k + 1]];
    }
    throw Error("area must be page, margins, bleed or column:N (or give bounds)");
}

// ------------------------------------------------------------ targets

function __parent(doc, name) {
    var ms = doc.masterSpreads.itemByName(name);
    if (ms.isValid) return ms;
    for (var i = 0; i < doc.masterSpreads.length; i++) {
        var m = doc.masterSpreads[i];
        if (m.namePrefix == name || m.baseName == name) return m;
    }
    throw Error("No parent page named '" + name + "'");
}

// A document page (args.page, 1-based) or a parent page (args.parent +
// args.parent_side "left" | "right" | 1-based index).
function __targetPage(doc, args) {
    if (args.parent) {
        var ms = __parent(doc, args.parent);
        var side = args.parent_side;
        if (ms.pages.length == 1 || side === undefined || side === null) return ms.pages[0];
        if (side == "left" || side == "right") {
            var want = side == "left" ? PageSideOptions.LEFT_HAND : PageSideOptions.RIGHT_HAND;
            for (var i = 0; i < ms.pages.length; i++) if (ms.pages[i].side == want) return ms.pages[i];
            throw Error("Parent '" + args.parent + "' has no " + side + "-hand page");
        }
        var n = Number(side);
        if (!(n >= 1 && n <= ms.pages.length)) throw Error("Parent '" + args.parent + "' has " + ms.pages.length + " page(s)");
        return ms.pages[n - 1];
    }
    return __page(doc, args.page);
}

function __layer(doc, name) {
    var l = doc.layers.itemByName(name);
    if (!l.isValid) l = doc.layers.add({ name: name });
    return l;
}

// itemByID gives a generic PageItem; getElements() resolves the real type
// (TextFrame, Rectangle...), which instanceof checks and some methods need.
function __item(doc, id) {
    var it = doc.pageItems.itemByID(Number(id));
    if (it.isValid) return it.getElements()[0];
    // Items on parent pages aren't in doc.pageItems.
    for (var i = 0; i < doc.masterSpreads.length; i++) {
        var m = doc.masterSpreads[i].pageItems.itemByID(Number(id));
        if (m.isValid) return m.getElements()[0];
    }
    throw Error("No page item with id " + id);
}

// ------------------------------------------------------------ text with tokens

var __VJ = { top: "TOP_ALIGN", center: "CENTER_ALIGN", bottom: "BOTTOM_ALIGN", justify: "JUSTIFY_ALIGN" };

function __runningHeader(doc, styleName) {
    var vname = "Running head: " + styleName;
    var v = doc.textVariables.itemByName(vname);
    if (v.isValid) return v;
    var st = __requireStyle(doc, "paragraph", styleName);
    v = doc.textVariables.add({ name: vname, variableType: VariableTypes.MATCH_PARAGRAPH_STYLE_TYPE });
    v.variableOptions.appliedParagraphStyle = st;
    return v;
}

// Write text into a frame, turning {page}, {next_page}, {previous_page},
// {section} and {header:Style Name} into live page numbers and running heads.
function __writeTokens(doc, frame, text) {
    text = __toID(text);
    var re = /\{(page|next_page|previous_page|section|header:[^}]+)\}/g;
    var last = 0, m;
    var story = frame.parentStory;
    function put(s) { if (s) story.insertionPoints[-1].contents = s; }
    while ((m = re.exec(text)) !== null) {
        put(text.substring(last, m.index));
        var tok = m[1], ip = story.insertionPoints[-1];
        if (tok == "page") ip.contents = SpecialCharacters.AUTO_PAGE_NUMBER;
        else if (tok == "next_page") ip.contents = SpecialCharacters.NEXT_PAGE_NUMBER;
        else if (tok == "previous_page") ip.contents = SpecialCharacters.PREVIOUS_PAGE_NUMBER;
        else if (tok == "section") ip.contents = SpecialCharacters.SECTION_MARKER;
        else ip.textVariableInstances.add({ associatedTextVariable: __runningHeader(doc, tok.substr(7)) });
        last = re.lastIndex;
    }
    put(text.substring(last));
}

function __frameOptions(frame, args) {
    var o = frame.textFramePreferences;
    if (args.columns !== undefined && args.columns !== null) o.textColumnCount = args.columns;
    if (args.gutter !== undefined && args.gutter !== null) o.textColumnGutter = args.gutter;
    if (args.inset !== undefined && args.inset !== null) o.insetSpacing = [args.inset, args.inset, args.inset, args.inset];
    if (args.vertical_justification) {
        var vj = __VJ[args.vertical_justification];
        if (!vj) throw Error("vertical_justification must be top, center, bottom or justify");
        o.verticalJustification = VerticalJustification[vj];
    }
}

var __FIT = { proportional: "PROPORTIONALLY", fill: "FILL_PROPORTIONALLY", stretch: "CONTENT_TO_FRAME",
              frame_to_content: "FRAME_TO_CONTENT", center: "CENTER_CONTENT" };

function __fit(item, how) {
    var f = __FIT[how];
    if (!f) throw Error("fit must be proportional, fill, stretch, frame_to_content or center");
    item.fit(FitOptions[f]);
    if (how == "proportional" || how == "fill") item.fit(FitOptions.CENTER_CONTENT);
}

function __describeItem(it) {
    var r = { id: it.id, type: it.constructor.name, bounds: it.geometricBounds };
    try { r.page = it.parentPage ? (it.parentPage.parent instanceof MasterSpread ? it.parentPage.parent.name + " (" + __enumName(it.parentPage.side) + ")" : it.parentPage.documentOffset + 1) : null; } catch (e) {}
    try { r.layer = it.itemLayer.name; } catch (e) {}
    if (it instanceof TextFrame) {
        r.story_id = it.parentStory.id;
        r.overflows = it.overflows;
        r.columns = it.textFramePreferences.textColumnCount;
        try { r.preview = __fromID(String(it.texts[0].contents).substr(0, 50)); } catch (e) {}
    }
    try { if (it.label) r.label = it.label; } catch (e) {}
    return r;
}

// ------------------------------------------------------------ frames

__TOOLS.createFrame = function (args) {
    var d = __doc(args);
    var page = __targetPage(d, args);
    var bounds = __area(d, page, args);
    var props = { geometricBounds: bounds };
    if (args.layer) props.itemLayer = __layer(d, args.layer);
    if (args.label) props.label = args.label;
    var kind = args.kind || "text";
    var item;
    if (kind == "text") {
        item = page.textFrames.add(props);
        __frameOptions(item, args);
        if (args.continue_story_id !== undefined && args.continue_story_id !== null) {
            var s = __story(d, args.continue_story_id);
            var tc = s.textContainers;
            tc[tc.length - 1].nextTextFrame = item;
        } else if (args.text) {
            __writeTokens(d, item, args.text);
        }
        if (args.paragraph_style) {
            var ps = __requireStyle(d, "paragraph", args.paragraph_style);
            if (args.continue_story_id === undefined || args.continue_story_id === null)
                item.parentStory.paragraphs.everyItem().appliedParagraphStyle = ps;
        }
    } else if (kind == "image") {
        if (!args.image_path) throw Error("image_path is required for an image frame");
        var f = File(args.image_path);
        if (!f.exists) throw Error("Image not found: " + args.image_path);
        item = page.rectangles.add(props);
        item.place(f);
        __fit(item, args.fit || "proportional");
    } else if (kind == "rectangle") {
        item = page.rectangles.add(props);
    } else {
        throw Error("kind must be text, image or rectangle");
    }
    if (args.fill_color) item.fillColor = __swatch(d, args.fill_color);
    if (args.stroke_color) item.strokeColor = __swatch(d, args.stroke_color);
    if (args.stroke_weight !== undefined && args.stroke_weight !== null) item.strokeWeight = args.stroke_weight;
    return __describeItem(item);
};

__TOOLS.modifyItem = function (args) {
    var d = __doc(args);
    var it = __item(d, args.item_id);
    if (args.page) {
        // Same position on another page.
        var target = __page(d, args.page), from = it.parentPage;
        if (!from) throw Error("Item isn't on a page");
        var gb = it.geometricBounds, fb = from.bounds;
        var dy = gb[0] - fb[0], dx = gb[1] - fb[1], h = gb[2] - gb[0], w = gb[3] - gb[1];
        it.move(target);
        var tb = target.bounds;
        it.geometricBounds = [tb[0] + dy, tb[1] + dx, tb[0] + dy + h, tb[1] + dx + w];
    }
    if (args.bounds) it.geometricBounds = args.bounds;
    if (args.area) it.geometricBounds = __area(d, it.parentPage, args);
    if (args.move_by) it.move(undefined, [args.move_by[0], args.move_by[1]]);
    if (args.layer) it.itemLayer = __layer(d, args.layer);
    if (args.label !== undefined && args.label !== null) it.label = args.label;
    if (it instanceof TextFrame) __frameOptions(it, args);
    if (args.image_path) {
        var f = File(args.image_path);
        if (!f.exists) throw Error("Image not found: " + args.image_path);
        it.place(f);
        __fit(it, args.fit || "proportional");
    } else if (args.fit) {
        __fit(it, args.fit);
    }
    if (args.fill_color) it.fillColor = __swatch(d, args.fill_color);
    if (args.stroke_color) it.strokeColor = __swatch(d, args.stroke_color);
    if (args.stroke_weight !== undefined && args.stroke_weight !== null) it.strokeWeight = args.stroke_weight;
    if (args.arrange == "front") it.bringToFront();
    else if (args.arrange == "back") it.sendToBack();
    return __describeItem(it);
};

__TOOLS.deleteItems = function (args) {
    var d = __doc(args);
    var gone = [];
    for (var i = 0; i < args.item_ids.length; i++) {
        var it = __item(d, args.item_ids[i]);
        var desc = __describeItem(it);
        it.remove();
        gone.push(desc);
    }
    return { deleted: gone };
};

__TOOLS.threadFrames = function (args) {
    var d = __doc(args);
    var frames = [];
    for (var i = 0; i < args.item_ids.length; i++) {
        var f = __item(d, args.item_ids[i]);
        if (!(f instanceof TextFrame)) throw Error("Item " + args.item_ids[i] + " is not a text frame");
        frames.push(f);
    }
    if (args.action == "unlink") {
        for (var u = 0; u < frames.length; u++) frames[u].nextTextFrame = NothingEnum.NOTHING;
    } else {
        if (frames.length < 2) throw Error("Give at least two frames to link, in reading order");
        for (var k = 0; k < frames.length - 1; k++) frames[k].nextTextFrame = frames[k + 1];
    }
    var out = [];
    for (var j = 0; j < frames.length; j++) out.push(__describeItem(frames[j]));
    return { frames: out };
};

// Add pages, each with a margin-sized text frame threaded to the story,
// until the story's text all fits.
__TOOLS.autoflow = function (args) {
    var d = __doc(args);
    var s = __story(d, args.story_id);
    var maxPages = args.max_pages || 200, added = 0;
    var parent = args.parent ? __parent(d, args.parent) : null;
    while (s.overflows && added < maxPages) {
        var tc = s.textContainers, lastFrame = tc[tc.length - 1];
        var lastPage = lastFrame.parentPage;
        if (!lastPage) throw Error("The story's last frame isn't on a page");
        var np = d.pages.add(LocationOptions.AFTER, lastPage);
        np.appliedMaster = parent || lastPage.appliedMaster;
        var frame = np.textFrames.add({ geometricBounds: __marginBox(d, np) });
        frame.textFramePreferences.textColumnCount = np.marginPreferences.columnCount;
        frame.textFramePreferences.textColumnGutter = np.marginPreferences.columnGutter;
        lastFrame.nextTextFrame = frame;
        added++;
    }
    var tc2 = s.textContainers;
    var lp = tc2[tc2.length - 1].parentPage;
    return { story_id: s.id, pages_added: added, overset: s.overflows,
             last_page: lp ? lp.documentOffset + 1 : null, document_pages: d.pages.length,
             stopped_at_limit: s.overflows && added >= maxPages };
};

// ------------------------------------------------------------ pages

function __pageRange(d, from, to) {
    from = Number(from); to = to === undefined || to === null ? from : Number(to);
    if (!(from >= 1 && to <= d.pages.length && from <= to)) throw Error("Pages " + from + "-" + to + " are out of range (1-" + d.pages.length + ")");
    return [from, to];
}

var __NUMSTYLE = { arabic: "ARABIC", roman: "LOWER_ROMAN", upper_roman: "UPPER_ROMAN", letters: "LOWER_LETTERS",
                   upper_letters: "UPPER_LETTERS", hebrew: "HEBREW_NON_STANDARD", hebrew_biblical: "HEBREW_BIBLICAL" };

__TOOLS.managePages = function (args) {
    var d = __doc(args);
    var a = args.action;
    function after(pos) {
        pos = Number(pos || 0);
        if (pos == 0) return [LocationOptions.BEFORE, d.pages[0]];
        return [LocationOptions.AFTER, __page(d, pos)];
    }
    if (a == "add") {
        var loc = after(args.after === undefined || args.after === null ? d.pages.length : args.after);
        var parent = args.parent ? (args.parent == "[None]" ? NothingEnum.NOTHING : __parent(d, args.parent)) : null;
        var made = [];
        var ref = loc[1];
        for (var i = 0; i < (args.count || 1); i++) {
            var p = (i == 0) ? d.pages.add(loc[0], loc[1]) : d.pages.add(LocationOptions.AFTER, ref);
            if (parent !== null) p.appliedMaster = parent;
            ref = p;
            made.push(p.documentOffset + 1);
        }
        return { added: made, document_pages: d.pages.length };
    }
    if (a == "delete") {
        var r = __pageRange(d, args.from, args.to);
        if (r[1] - r[0] + 1 >= d.pages.length) throw Error("Can't delete every page in the document");
        for (var k = r[1]; k >= r[0]; k--) d.pages[k - 1].remove();
        return { deleted: r, document_pages: d.pages.length };
    }
    if (a == "move" || a == "duplicate") {
        var pg = __page(d, args.from);
        var l2 = after(args.after);
        var res = a == "move" ? pg.move(l2[0], l2[1]) : pg.duplicate(l2[0], l2[1]);
        return { page: res.documentOffset + 1, document_pages: d.pages.length };
    }
    if (a == "apply_parent") {
        var r2 = __pageRange(d, args.from, args.to);
        var par = args.parent == "[None]" ? NothingEnum.NOTHING : __parent(d, args.parent);
        for (var j = r2[0]; j <= r2[1]; j++) d.pages[j - 1].appliedMaster = par;
        return { pages: r2, parent: args.parent };
    }
    if (a == "section") {
        var sp = __page(d, args.from);
        var props = { continueNumbering: args.start === undefined || args.start === null };
        if (!props.continueNumbering) props.pageNumberStart = args.start;
        if (args.style) {
            if (!__NUMSTYLE[args.style]) throw Error("style must be one of arabic, roman, upper_roman, letters, upper_letters, hebrew, hebrew_biblical");
            props.pageNumberStyle = PageNumberStyle[__NUMSTYLE[args.style]];
        }
        if (args.prefix !== undefined && args.prefix !== null) { props.sectionPrefix = args.prefix; props.includeSectionPrefix = args.prefix !== ""; }
        if (args.marker !== undefined && args.marker !== null) props.marker = args.marker;
        var sec = sp.appliedSection;
        if (sec.pageStart.id != sp.id) sec = d.sections.add(sp);
        sec.properties = props;
        return { section_starts: sp.documentOffset + 1, first_page_name: sp.name, style: args.style || null };
    }
    throw Error("action must be add, delete, move, duplicate, apply_parent or section");
};

// ------------------------------------------------------------ parents and margins

function __describeParent(d, ms) {
    var pages = [];
    for (var i = 0; i < ms.pages.length; i++) {
        var p = ms.pages[i], mp = p.marginPreferences, io = __insideOutside(d, mp);
        var items = [], all = p.pageItems.everyItem().getElements();
        for (var k = 0; k < all.length; k++) items.push(__describeItem(all[k]));
        pages.push({ side: __enumName(p.side), margins: { top: mp.top, bottom: mp.bottom, inside: io.inside, outside: io.outside },
                     columns: mp.columnCount, gutter: mp.columnGutter, items: items });
    }
    var used = 0;
    for (var j = 0; j < d.pages.length; j++) { try { if (d.pages[j].appliedMaster && d.pages[j].appliedMaster.id == ms.id) used++; } catch (e) {} }
    var based = null;
    try { based = ms.appliedMaster ? ms.appliedMaster.name : null; } catch (e) {}
    return { name: ms.name, prefix: ms.namePrefix, base_name: ms.baseName, based_on: based, used_by_pages: used, pages: pages };
}

__TOOLS.parents = function (args) {
    var d = __doc(args);
    if (args.action == "create") {
        var ms = d.masterSpreads.add(d.documentPreferences.facingPages ? 2 : 1);
        if (args.prefix) ms.namePrefix = args.prefix;
        if (args.name) ms.baseName = args.name;
        if (args.based_on) ms.appliedMaster = __parent(d, args.based_on);
        __applyMargins(d, ms.pages, args);
        return __describeParent(d, ms);
    }
    var out = [];
    for (var i = 0; i < d.masterSpreads.length; i++) {
        if (args.name && d.masterSpreads[i].name != args.name && d.masterSpreads[i].namePrefix != args.name) continue;
        out.push(__describeParent(d, d.masterSpreads[i]));
    }
    return { units: __unitsName(d), parents: out };
};

function __applyMargins(d, pages, args) {
    for (var i = 0; i < pages.length; i++) {
        var mp = pages[i].marginPreferences;
        if (args.top !== undefined && args.top !== null) mp.top = args.top;
        if (args.bottom !== undefined && args.bottom !== null) mp.bottom = args.bottom;
        __setInsideOutside(d, mp, args.inside === null ? undefined : args.inside, args.outside === null ? undefined : args.outside);
        if (args.columns !== undefined && args.columns !== null) mp.columnCount = args.columns;
        if (args.gutter !== undefined && args.gutter !== null) mp.columnGutter = args.gutter;
    }
}

__TOOLS.setMargins = function (args) {
    var d = __doc(args);
    var pages = [];
    if (args.parent) {
        var ms = __parent(d, args.parent);
        for (var i = 0; i < ms.pages.length; i++) pages.push(ms.pages[i]);
    } else {
        var r = __pageRange(d, args.from, args.to);
        for (var k = r[0]; k <= r[1]; k++) pages.push(d.pages[k - 1]);
    }
    __applyMargins(d, pages, args);
    var mp = pages[0].marginPreferences, io = __insideOutside(d, mp);
    return { pages_changed: pages.length, margins: { top: mp.top, bottom: mp.bottom, inside: io.inside, outside: io.outside },
             columns: mp.columnCount, gutter: mp.columnGutter, margin_box_first_page: __marginBox(d, pages[0]) };
};
