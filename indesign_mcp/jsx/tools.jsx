// Tool implementations. Each takes one args object and returns plain data.
var __TOOLS = {};

// ---------------------------------------------------------------- status
__TOOLS.status = function (args) {
    var docs = [];
    for (var i = 0; i < app.documents.length; i++) {
        var d = app.documents[i];
        var path = null;
        try { path = d.saved ? d.fullName.fsName : null; } catch (e) {}
        docs.push({
            name: d.name,
            path: path,
            pages: d.pages.length,
            modified: d.modified,
            active: d === app.activeDocument || d.name == app.activeDocument.name
        });
    }
    return { application: app.name, version: app.version, documents: docs };
};

// ---------------------------------------------------------------- documents
__TOOLS.openDocument = function (args) {
    var f = File(args.path);
    if (!f.exists) throw Error("File not found: " + args.path);
    var d = app.open(f, true);
    return { name: d.name, pages: d.pages.length };
};

__TOOLS.saveDocument = function (args) {
    var d = __doc(args);
    if (args.path) d = __save(d, File(args.path));
    else {
        if (!d.saved) throw Error("Document has never been saved; give a path");
        d = __save(d);
    }
    return { name: d.name, path: d.fullName.fsName };
};

__TOOLS.createDocument = function (args) {
    var d = app.documents.add(true);
    d.viewPreferences.horizontalMeasurementUnits = MeasurementUnits.MILLIMETERS;
    d.viewPreferences.verticalMeasurementUnits = MeasurementUnits.MILLIMETERS;
    var dp = d.documentPreferences;
    dp.facingPages = args.facing_pages !== false;
    dp.pageWidth = args.width_mm || 210;
    dp.pageHeight = args.height_mm || 297;
    dp.pagesPerDocument = args.pages || 1;
    if (args.right_to_left) dp.pageBinding = PageBindingOptions.RIGHT_TO_LEFT;

    var m = args.margins_mm || {};
    var mt = m.top || 15, mb = m.bottom || 15, mi = m.inside || 15, mo = m.outside || 15;
    // Margins are stored as left/right; which is "inside" depends on the
    // binding (see __setInsideOutside in layout.jsx). Set them on the parent
    // spread so they propagate to the pages.
    var ms = d.masterSpreads[0];
    for (var i = 0; i < ms.pages.length; i++) {
        var mp = ms.pages[i].marginPreferences;
        mp.top = mt; mp.bottom = mb;
        __setInsideOutside(d, mp, mi, mo);
    }
    var dm = d.marginPreferences;
    dm.top = mt; dm.bottom = mb;
    __setInsideOutside(d, dm, mi, mo);

    if (args.right_to_left) {
        var bp = d.paragraphStyles.item("[Basic Paragraph]");
        bp.paragraphDirection = ParagraphDirectionOptions.RIGHT_TO_LEFT_DIRECTION;
        bp.composer = "Adobe World-Ready Paragraph Composer";
        try { bp.appliedLanguage = app.languagesWithVendors.itemByName("Hebrew"); } catch (e) {}
    }

    var storyId = null;
    if (args.text_frames !== false) {
        // InDesign's default settings may have added primary text frames (at
        // the default margins). The document is brand new, so any text frame
        // is one of those: remove them so ours are the only ones.
        for (var r = d.masterSpreads.length - 1; r >= 0; r--) {
            var mtf = d.masterSpreads[r].textFrames;
            for (var q = mtf.length - 1; q >= 0; q--) mtf[q].remove();
        }
        var ptf = d.textFrames;
        for (var q2 = ptf.length - 1; q2 >= 0; q2--) ptf[q2].remove();
        var prev = null;
        for (var p = 0; p < d.pages.length; p++) {
            var pg = d.pages[p];
            var tf = pg.textFrames.add({ geometricBounds: __marginBox(d, pg) });
            if (prev) prev.nextTextFrame = tf;
            prev = tf;
            if (storyId === null) storyId = tf.parentStory.id;
        }
    }
    if (args.save_path) {
        // Don't leave an unsaved "Untitled" document behind if the save fails.
        try { d = __save(d, File(args.save_path)); }
        catch (e) { d.close(SaveOptions.NO); throw e; }
    }
    return { name: d.name, pages: d.pages.length, units: "MILLIMETERS", main_story_id: storyId };
};

// ---------------------------------------------------------------- structure
__TOOLS.documentInfo = function (args) {
    var d = __doc(args);
    var dp = d.documentPreferences;
    var path = null;
    try { path = d.saved ? d.fullName.fsName : null; } catch (e) {}

    var offset = args.story_offset || 0, limit = args.story_limit || 100;
    var stories = [];
    var total = d.stories.length;
    for (var i = offset; i < Math.min(total, offset + limit); i++) {
        var s = d.stories[i];
        var frames = s.textContainers;
        var firstPage = null;
        try { if (frames.length && frames[0].parentPage) firstPage = frames[0].parentPage.documentOffset + 1; } catch (e) {}
        var dir = null;
        try { if (s.paragraphs.length) dir = __enumName(s.paragraphs[0].paragraphDirection); } catch (e) {}
        var preview = "";
        try { preview = s.characters.length ? String(s.texts[0].contents).substr(0, 80) : ""; } catch (e) {}
        stories.push({
            id: s.id,
            characters: s.characters.length,
            paragraphs: s.paragraphs.length,
            frames: frames.length,
            first_page: firstPage,
            overset: s.overflows,
            first_paragraph_direction: dir,
            preview: __fromID(preview)
        });
    }

    var fonts = [];
    var fl = d.fonts.everyItem().getElements();
    for (var f = 0; f < fl.length; f++) {
        fonts.push({ name: fl[f].name, status: __enumName(fl[f].status) });
    }

    function styleNames(coll) {
        var out = [], all = coll.everyItem().getElements();
        for (var k = 0; k < all.length; k++) out.push(all[k].name);
        return out;
    }
    function groupedStyles(container, kind) {
        // Styles can live in groups; walk them so none are missed.
        var out = styleNames(container[kind]);
        var groups = kind == "paragraphStyles" ? container.paragraphStyleGroups : container.characterStyleGroups;
        for (var g = 0; g < groups.length; g++) {
            var inner = groupedStyles(groups[g], kind);
            for (var n = 0; n < inner.length; n++) out.push(groups[g].name + "/" + inner[n]);
        }
        return out;
    }

    return {
        name: d.name,
        path: path,
        units: __unitsName(d),
        page_width: dp.pageWidth,
        page_height: dp.pageHeight,
        pages: d.pages.length,
        spreads: d.spreads.length,
        facing_pages: dp.facingPages,
        page_binding: __enumName(dp.pageBinding),
        stories_total: total,
        stories_offset: offset,
        stories: stories,
        parents: (function () {
            var o = [];
            for (var k = 0; k < d.masterSpreads.length; k++) o.push(d.masterSpreads[k].name);
            return o;
        })(),
        layers: (function () {
            var o = [];
            for (var k = 0; k < d.layers.length; k++) o.push({ name: d.layers[k].name, visible: d.layers[k].visible, locked: d.layers[k].locked });
            return o;
        })(),
        sections: (function () {
            var o = [];
            for (var k = 0; k < d.sections.length; k++) {
                var sc = d.sections[k];
                o.push({ starts_at: sc.pageStart.documentOffset + 1, first_page_name: sc.pageStart.name,
                         style: __enumName(sc.pageNumberStyle), prefix: sc.sectionPrefix || null, marker: sc.marker || null });
            }
            return o;
        })(),
        paragraph_styles: groupedStyles(d, "paragraphStyles"),
        character_styles: groupedStyles(d, "characterStyles"),
        fonts: fonts
    };
};

__TOOLS.pageItems = function (args) {
    var d = __doc(args);
    var pg = __page(d, args.page);
    var items = pg.pageItems.everyItem().getElements();
    var out = [];
    for (var i = 0; i < items.length; i++) {
        var it = items[i];
        var row = {
            id: it.id,
            type: it.constructor.name,
            bounds: it.geometricBounds,
            layer: __name(it.itemLayer),
            label: it.label || null
        };
        if (it instanceof TextFrame) {
            row.story_id = it.parentStory.id;
            row.overflows = it.overflows;
            row.frame_index_in_story = it.parentStory.textContainers.length > 1 ? (function () {
                var tc = it.parentStory.textContainers;
                for (var k = 0; k < tc.length; k++) if (tc[k].id == it.id) return k;
                return null;
            })() : 0;
            try { row.preview = __fromID(String(it.texts[0].contents).substr(0, 60)); } catch (e) {}
        } else {
            try {
                if (it.allGraphics.length) {
                    var g = it.allGraphics[0];
                    row.graphic = g.itemLink && g.itemLink.isValid ? g.itemLink.name : g.constructor.name;
                }
            } catch (e) {}
        }
        out.push(row);
    }
    return {
        page: args.page,
        page_name: pg.name,
        side: __enumName(pg.side),
        bounds: pg.bounds,
        units: __unitsName(d),
        items: out
    };
};

// ---------------------------------------------------------------- text
__TOOLS.storyText = function (args) {
    var d = __doc(args);
    var s = __story(d, args.story_id);
    var total = s.paragraphs.length;
    var start = Math.max(0, args.start || 0);
    var count = args.count || 50;
    var end = Math.min(total, start + count) - 1;
    var paras = [];
    if (total > 0 && start <= end) {
        // Index paragraphs one by one: paragraphs.itemByRange() yields a single
        // merged text object, not a list.
        for (var i = 0; i <= end - start; i++) {
            var para = s.paragraphs[start + i];
            var t = String(para.contents);
            if (t.charAt(t.length - 1) == "\r") t = t.substr(0, t.length - 1);
            paras.push({
                index: start + i,
                style: __name(para.appliedParagraphStyle),
                direction: __enumName(para.paragraphDirection),
                language: __name(para.appliedLanguage),
                text: __fromID(t)
            });
        }
    }
    return {
        story_id: s.id,
        paragraphs_total: total,
        start: start,
        overset: s.overflows,
        paragraphs: paras
    };
};

__TOOLS.setStoryText = function (args) {
    var d = __doc(args);
    var s = __story(d, args.story_id);
    // Look the style up first ("Group/Name" allowed), so a bad name changes nothing.
    var ps = args.paragraph_style ? __requireStyle(d, "paragraph", args.paragraph_style) : null;
    s.contents = __toID(args.text);
    if (ps) s.paragraphs.everyItem().appliedParagraphStyle = ps;
    return { story_id: s.id, paragraphs: s.paragraphs.length, overset: s.overflows };
};

function __paragraph(s, index) {
    index = Number(index);
    if (!(index >= 0 && index < s.paragraphs.length)) throw Error("Paragraph " + index + " is out of range (0-" + (s.paragraphs.length - 1) + ")");
    return s.paragraphs[index];
}

// Replace a paragraph's text but keep its paragraph mark, so its paragraph
// style and attributes survive. New text inherits the formatting at the
// start of the paragraph.
__TOOLS.replaceParagraph = function (args) {
    var d = __doc(args);
    var s = __story(d, args.story_id);
    var p = __paragraph(s, args.index);
    var text = __toID(args.text);
    var n = p.characters.length;
    var hasMark = n > 0 && p.characters[n - 1].contents == "\r";
    var oldLen = hasMark ? n - 1 : n;
    var startAt = n > 0 ? p.characters[0].index : p.insertionPoints[0].index;
    p.insertionPoints[0].contents = text;
    if (oldLen > 0) {
        s.characters.itemByRange(startAt + text.length, startAt + text.length + oldLen - 1).remove();
    }
    return { story_id: s.id, paragraphs: s.paragraphs.length, overset: s.overflows };
};

__TOOLS.insertParagraphs = function (args) {
    var d = __doc(args);
    var s = __story(d, args.story_id);
    var text = __toID(args.text);
    var index = Number(args.index);
    var p = __paragraph(s, index);
    var style = null;
    if (args.paragraph_style) {
        style = __requireStyle(d, "paragraph", args.paragraph_style);
    }
    var added = text.split("\r").length;
    var first;
    if (args.position == "before") {
        p.insertionPoints[0].contents = text + "\r";
        first = index;
    } else {
        var n = p.characters.length;
        var hasMark = n > 0 && p.characters[n - 1].contents == "\r";
        if (hasMark) p.insertionPoints[-1].contents = text + "\r";
        else p.insertionPoints[-1].contents = "\r" + text;
        first = index + 1;
    }
    if (style) {
        for (var i = first; i < first + added; i++) s.paragraphs[i].appliedParagraphStyle = style;
    }
    return { story_id: s.id, inserted_at: first, inserted: added, paragraphs: s.paragraphs.length, overset: s.overflows };
};

// ---------------------------------------------------------------- export
__TOOLS.exportPng = function (args) {
    var d = __doc(args);
    var pg = __page(d, args.page);
    var pe = app.pngExportPreferences;
    pe.pngExportRange = PNGExportRangeEnum.EXPORT_RANGE;
    pe.pageString = "+" + (pg.documentOffset + 1);
    pe.exportResolution = args.resolution || 100;
    pe.exportingSpread = !!args.spread;
    pe.antiAlias = true;
    pe.transparentBackground = false;
    pe.useDocumentBleeds = false;
    pe.pngQuality = PNGQualityEnum.HIGH;
    var f = File(args.path);
    d.exportFile(ExportFormat.PNG_FORMAT, f, false);
    return { path: f.fsName, page_name: pg.name };
};

__TOOLS.exportPdf = function (args) {
    var d = __doc(args);
    var pref = app.pdfExportPreferences;
    pref.pageRange = args.pages ? String(args.pages) : PageRange.ALL_PAGES;
    var presetName = args.preset || "[High Quality Print]";
    var preset = app.pdfExportPresets.itemByName(presetName);
    if (!preset.isValid) throw Error("No PDF preset named '" + presetName + "'");
    var f = File(args.path);
    d.exportFile(ExportFormat.PDF_TYPE, f, false, preset);
    return { path: f.fsName, preset: presetName };
};
