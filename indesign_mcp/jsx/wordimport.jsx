// Phase 6: importing Word documents onto a designed set of styles.

__TOOLS.fontNames = function () {
    return __arr(app.fonts.everyItem().name);
};

function __styleNames(coll) {
    var out = [], names = __arr(coll.everyItem().name);
    for (var i = 0; i < names.length; i++) out.push(String(names[i]));
    return out;
}

// Place a Word/RTF file into a new margin frame on a page, or into an empty
// frame. Reports the styles the import created, so they can be mapped.
__TOOLS.wordPlace = function (args) {
    var d = __doc(args);
    var f = File(args.path);
    if (!f.exists) throw Error("File not found: " + args.path);
    var frame;
    if (args.frame_id) {
        frame = __item(d, args.frame_id);
        if (!(frame instanceof TextFrame)) throw Error("Item " + args.frame_id + " is not a text frame");
        if (frame.parentStory.characters.length) throw Error("That frame's story already has text: place into an empty frame");
    } else {
        var pg = __page(d, args.page || 1);
        frame = pg.textFrames.add({ geometricBounds: __marginBox(d, pg) });
        var cols = pg.marginPreferences.columnCount;
        if (cols > 1) { frame.textFramePreferences.textColumnCount = cols; frame.textFramePreferences.textColumnGutter = pg.marginPreferences.columnGutter; }
    }
    var beforeP = __styleNames(d.paragraphStyles);   // Word styles always arrive at the root
    var beforeC = __styleNames(d.characterStyles);
    var p = app.wordRTFImportPreferences;
    var keep = {};
    var settings = {
        convertTablesTo: ConvertTablesOptions.UNFORMATTED_TABLE, importUnusedStyles: false,
        preserveGraphics: !!args.import_images, removeFormatting: false, importTOC: false, importIndex: false,
        importFootnotes: true, importEndnotes: true, convertPageBreaks: ConvertPageBreaks.NONE,
        useTypographersQuotes: !!args.typographers_quotes,
        resolveParagraphStyleClash: ResolveStyleClash.RESOLVE_CLASH_AUTO_RENAME,
        resolveCharacterStyleClash: ResolveStyleClash.RESOLVE_CLASH_AUTO_RENAME
    };
    for (var k in settings) { try { keep[k] = p[k]; p[k] = settings[k]; } catch (e) {} }
    try { frame.place(f); }
    finally { for (var r in keep) { try { p[r] = keep[r]; } catch (e2) {} } }
    var s = frame.parentStory;
    function added(before, coll) {
        var seen = {}, out = [];
        for (var i = 0; i < before.length; i++) seen[before[i]] = 1;
        var now = __styleNames(coll);
        for (var j = 0; j < now.length; j++) if (!seen[now[j]]) out.push(now[j]);
        return out;
    }
    // Styles in use in the placed story, including table cells.
    var used = {};
    var names = __arr(s.paragraphs.everyItem().appliedParagraphStyle);
    for (var u = 0; u < names.length; u++) used[names[u].name] = (used[names[u].name] || 0) + 1;
    for (var t = 0; t < s.tables.length; t++) {
        var cps = s.tables[t].cells.everyItem().paragraphs.everyItem().getElements();
        for (var c = 0; c < cps.length; c++) { var nm = cps[c].appliedParagraphStyle.name; used[nm] = (used[nm] || 0) + 1; }
    }
    return {
        story_id: s.id, frame_id: frame.id, page: frame.parentPage ? frame.parentPage.documentOffset + 1 : null,
        paragraphs: s.paragraphs.length, characters: s.characters.length, tables: s.tables.length,
        overset: s.overflows,
        new_paragraph_styles: added(beforeP, d.paragraphStyles),
        new_character_styles: added(beforeC, d.characterStyles),
        styles_in_use: used
    };
};

function __isBold(fs) { return /Bold|Semi|Demi|Black|Heavy/i.test(fs); }
function __isItalic(fs) { return /Italic|Oblique/i.test(fs); }

// Map the imported Word styles onto the document's own, converting run
// formatting to character styles first, then clearing local overrides.
__TOOLS.wordMap = function (args) {
    var d = __doc(args), s = __story(d, args.story_id);
    var out = { paragraphs_restyled: 0, unmapped: {}, character_styles_applied: {}, tables_styled: 0, hebrew_runs: 0,
                empty_paragraphs_removed: 0, word_styles_removed: [], notes: [] };
    var pmap = {}, cmap = {}, k;
    for (k in args.paragraph_map) pmap[k] = __requireStyle(d, "paragraph", args.paragraph_map[k]);
    for (k in args.character_map) cmap[k] = args.character_map[k] == "[None]" ? d.characterStyles[0] : __requireStyle(d, "character", args.character_map[k]);
    var fmt = args.formatting || {};
    var F = {};
    for (k in fmt) {
        if (k == "fonts") { F.fonts = {}; for (var fam in fmt.fonts) F.fonts[fam] = __requireStyle(d, "character", fmt.fonts[fam]); }
        else if (k == "grep") { F.grep = []; for (var pat in fmt.grep) F.grep.push([pat, __requireStyle(d, "character", fmt.grep[pat])]); }
        else F[k] = __requireStyle(d, "character", fmt[k]);
    }
    var none = d.characterStyles[0];

    // ---- tables first, so mapped paragraph styles win inside cells
    var cellStyles = [], ts = null;
    if (args.table_style) ts = __findStyleIn(d.tableStyles, d.tableStyleGroups, args.table_style, "table style");
    if (args.cell_styles) for (var cs = 0; cs < args.cell_styles.length; cs++)
        cellStyles.push(args.cell_styles[cs] ? __findStyleIn(d.cellStyles, d.cellStyleGroups, args.cell_styles[cs], "cell style") : null);
    if (ts || cellStyles.length || args.table_width == "frame") {
        var frameW = null;
        if (args.table_width == "frame") {
            var tf = s.textContainers[0], gb = tf.geometricBounds, tp = tf.textFramePreferences;
            var colsN = tp.textColumnCount, gut = tp.textColumnGutter, ins = tp.insetSpacing;
            frameW = ((gb[3] - gb[1]) - ins[1] - ins[3] - gut * (colsN - 1)) / colsN;
        }
        for (var t = 0; t < s.tables.length; t++) {
            var tb = s.tables[t];
            if (ts) { tb.appliedTableStyle = ts; tb.clearTableStyleOverrides(); }
            if (frameW) {
                var old = tb.width, ws = __arr(tb.columns.everyItem().width);
                for (var w = 0; w < ws.length; w++) tb.columns[w].width = ws[w] * frameW / old;
            }
            if (cellStyles.length) {
                var cols = tb.columns;
                for (var ci = 0; ci < cols.length; ci++) {
                    var st = cellStyles[Math.min(ci, cellStyles.length - 1)];
                    if (st) { cols[ci].cells.everyItem().appliedCellStyle = st; cols[ci].cells.everyItem().clearCellStyleOverrides(true); }
                }
            }
            out.tables_styled++;
        }
    }

    // ---- every paragraph, including table cells
    var paras = s.paragraphs.everyItem().getElements();
    for (var tt = 0; tt < s.tables.length; tt++) {
        var cellParas = s.tables[tt].cells.everyItem().paragraphs.everyItem().getElements();
        for (var q = 0; q < cellParas.length; q++) paras.push(cellParas[q]);
    }
    for (var i = 0; i < paras.length; i++) {
        var p = paras[i], wstyle = p.appliedParagraphStyle, target = pmap[wstyle.name];
        if (!target) {
            // inside a cell, the cell style's paragraph style stands in for an unmapped Word style
            if (p.parent instanceof Cell && p.parent.appliedCellStyle && p.parent.appliedCellStyle.appliedParagraphStyle &&
                p.parent.appliedCellStyle.name != "[None]") target = p.parent.appliedCellStyle.appliedParagraphStyle;
        }
        if (!target) { out.unmapped[wstyle.name] = (out.unmapped[wstyle.name] || 0) + 1; continue; }
        var wfs = String(wstyle.fontStyle);
        var runs = p.textStyleRanges.everyItem().getElements();
        for (var r = 0; r < runs.length; r++) {
            var run = runs[r], cname = run.appliedCharacterStyle.name, apply = null;
            if (cmap[cname]) apply = cmap[cname];
            else {
                var pos = run.position, fsr = String(run.fontStyle), famr = "";
                try { famr = run.appliedFont.fontFamily; } catch (e3) {}
                if (F.fonts && F.fonts[famr]) apply = F.fonts[famr];
                else if (pos == Position.SUPERSCRIPT || pos == Position.OT_SUPERSCRIPT) apply = F.superscript || null;
                else if (pos == Position.SUBSCRIPT || pos == Position.OT_SUBSCRIPT) apply = F.subscript || null;
                if (!apply) {
                    var b = __isBold(fsr) && !__isBold(wfs), it = __isItalic(fsr) && !__isItalic(wfs);
                    if (b && it) apply = F.bold_italic || F.bold || F.italic || null;
                    else if (b) apply = F.bold || null;
                    else if (it) apply = F.italic || null;
                }
            }
            if (apply) {
                run.appliedCharacterStyle = apply;
                out.character_styles_applied[apply.name] = (out.character_styles_applied[apply.name] || 0) + 1;
            } else if (cname != "[None]") run.appliedCharacterStyle = none;
        }
        p.appliedParagraphStyle = target;
        if (args.clear_overrides !== false) p.clearOverrides(OverrideType.ALL);
        out.paragraphs_restyled++;
    }

    // ---- Hebrew runs inside left-to-right paragraphs
    if (args.hebrew_style) {
        var HS = __requireStyle(d, "character", args.hebrew_style);
        app.findGrepPreferences = NothingEnum.NOTHING;
        var H = "[\\x{0591}-\\x{05F4}\\x{FB1D}-\\x{FB4F}]", word = H + "+(?:[\"'\\x{05F3}\\x{05F4}]" + H + "+)*";
        // Spaces and maqaf join words into one run; no-break spaces stay outside it,
        // since many Hebrew fonts have no U+00A0.
        app.findGrepPreferences.findWhat = word + "(?:[ \\x{05BE}]+" + word + ")*";
        try {
            var found = s.findGrep();
            for (var h = 0; h < found.length; h++) {
                var para = found[h].paragraphs[0];
                if (para.paragraphDirection == ParagraphDirectionOptions.RIGHT_TO_LEFT_DIRECTION) continue;
                found[h].appliedCharacterStyle = HS;
                found[h].clearOverrides(OverrideType.CHARACTER_ONLY);
                out.hebrew_runs++;
            }
        } finally { app.findGrepPreferences = NothingEnum.NOTHING; }
    } else {
        app.findGrepPreferences = NothingEnum.NOTHING;
        app.findGrepPreferences.findWhat = "[\\x{05D0}-\\x{05EA}]";
        var any = s.findGrep();
        app.findGrepPreferences = NothingEnum.NOTHING;
        if (any.length) out.notes.push("The text contains Hebrew but no hebrew_style was given: Hebrew inside English paragraphs keeps whatever font the paragraph style has, which may have no Hebrew letters. Run indesign_audit_fonts.");
    }

    // ---- GREP patterns -> character styles (symbols, verse numbers, anything the fonts rule can't see)
    if (F.grep) {
        for (var gp = 0; gp < F.grep.length; gp++) {
            app.findGrepPreferences = NothingEnum.NOTHING;
            app.findGrepPreferences.findWhat = F.grep[gp][0];
            try {
                var hits = s.findGrep();
                for (var gh = 0; gh < hits.length; gh++) {
                    hits[gh].appliedCharacterStyle = F.grep[gp][1];
                    hits[gh].clearOverrides(OverrideType.CHARACTER_ONLY);
                }
                if (hits.length) out.character_styles_applied[F.grep[gp][1].name] = (out.character_styles_applied[F.grep[gp][1].name] || 0) + hits.length;
            } finally { app.findGrepPreferences = NothingEnum.NOTHING; }
        }
    }

    // ---- empty paragraphs (Word spacing), never one holding a table
    if (args.remove_empty_paragraphs) {
        var ps = s.paragraphs;
        for (var e = ps.length - 1; e >= 0; e--) {
            var pe = ps[e];
            if (pe.tables.length == 0 && /^[\s ]*$/.test(pe.contents)) { pe.remove(); out.empty_paragraphs_removed++; }
        }
    }

    // ---- remove the Word styles that were mapped (their few stray uses elsewhere follow the mapping)
    if (args.remove_word_styles !== false) {
        for (k in pmap) { var ws2 = d.paragraphStyles.itemByName(k); if (ws2.isValid && ws2.id != pmap[k].id) { ws2.remove(pmap[k]); out.word_styles_removed.push(k); } }
        for (k in cmap) { var wc = d.characterStyles.itemByName(k); if (wc.isValid && wc.id != cmap[k].id && wc.name.charAt(0) != "[") { wc.remove(cmap[k]); out.word_styles_removed.push(k); } }
        // Word styles the import brought in only as parents of others, now unused
        var extra = args.imported_unused || [];
        for (var x = 0; x < extra.length; x++) {
            var us = d.paragraphStyles.itemByName(extra[x]);
            if (us.isValid && !__styleInUse(d, us)) { us.remove(); out.word_styles_removed.push(extra[x]); }
            var uc = d.characterStyles.itemByName(extra[x]);
            if (uc.isValid && !__styleInUse(d, uc)) { uc.remove(); out.word_styles_removed.push(extra[x]); }
        }
    }
    out.overset = s.overflows;
    out.paragraphs = s.paragraphs.length;
    return out;
};

function __findStyleIn(coll, groups, path, what) {
    var parts = String(path).split("/"), st = null;
    if (parts.length == 1) st = coll.itemByName(path);
    else {
        var g = groups.itemByName(parts[0]);
        if (g.isValid) st = (what == "table style" ? g.tableStyles : g.cellStyles).itemByName(parts[1]);
    }
    if (!st || !st.isValid) throw Error("No " + what + " named '" + path + "'");
    return st;
}

function __styleInUse(d, st) {
    var isPara = st instanceof ParagraphStyle;
    var pref = isPara ? "appliedParagraphStyle" : "appliedCharacterStyle";
    app.findTextPreferences = NothingEnum.NOTHING;
    app.findTextPreferences[pref] = st;
    var n = 0;
    try { n = d.findText().length; } catch (e) { n = 1; }
    app.findTextPreferences = NothingEnum.NOTHING;
    if (n) return true;
    // used as a parent of another style?
    var all = isPara ? d.allParagraphStyles : d.allCharacterStyles;
    for (var i = 0; i < all.length; i++) { try { if (all[i].basedOn && all[i].basedOn.id == st.id) return true; } catch (e2) {} }
    return false;
}

// Table and cell styles: create or update in one go.
__TOOLS.defineTableStyles = function (args) {
    var d = __doc(args), out = { cell_styles: [], table_style: null };
    function sw(name) { return name ? __swatch(d, name) : null; }
    var cells = args.cell_styles || [];
    for (var i = 0; i < cells.length; i++) {
        var c = cells[i], cs = d.cellStyles.itemByName(c.name);
        if (!cs.isValid) cs = d.cellStyles.add({ name: c.name });
        if (c.paragraph_style) cs.appliedParagraphStyle = __requireStyle(d, "paragraph", c.paragraph_style);
        var ins = c.insets || {};
        if (ins.top !== undefined) cs.topInset = ins.top;
        if (ins.bottom !== undefined) cs.bottomInset = ins.bottom;
        if (ins.left !== undefined) cs.leftInset = ins.left;
        if (ins.right !== undefined) cs.rightInset = ins.right;
        if (c.vertical_justification) cs.verticalJustification = { top: VerticalJustification.TOP_ALIGN, center: VerticalJustification.CENTER_ALIGN, bottom: VerticalJustification.BOTTOM_ALIGN }[c.vertical_justification];
        if (c.fill) { cs.fillColor = sw(c.fill); cs.fillTint = c.fill_tint === undefined ? 100 : c.fill_tint; }
        var edges = c.strokes || {};
        var map = { top: "topEdgeStroke", bottom: "bottomEdgeStroke", left: "leftEdgeStroke", right: "rightEdgeStroke" };
        for (var e in map) {
            var s = edges[e];
            if (s === undefined) continue;
            if (s === null || s === 0 || (s.weight !== undefined && s.weight == 0)) { cs[map[e] + "Weight"] = 0; continue; }
            cs[map[e] + "Weight"] = s.weight === undefined ? 0.5 : s.weight;
            if (s.color) cs[map[e] + "Color"] = sw(s.color);
            cs[map[e] + "Tint"] = s.tint === undefined ? 100 : s.tint;
        }
        out.cell_styles.push(cs.name);
    }
    if (args.table_style) {
        var t = args.table_style, ts = d.tableStyles.itemByName(t.name);
        if (!ts.isValid) ts = d.tableStyles.add({ name: t.name });
        if (t.space_before !== undefined) ts.spaceBefore = t.space_before;
        if (t.space_after !== undefined) ts.spaceAfter = t.space_after;
        if (t.body_cell_style) ts.bodyRegionCellStyle = d.cellStyles.itemByName(t.body_cell_style);
        if (t.border === null || t.border === 0) {
            ts.topBorderStrokeWeight = 0; ts.bottomBorderStrokeWeight = 0; ts.leftBorderStrokeWeight = 0; ts.rightBorderStrokeWeight = 0;
        }
        if (t.rows === null || t.rows === 0) { try { ts.startRowStrokeWeight = 0; ts.endRowStrokeWeight = 0; } catch (e3) {} }
        if (t.columns === null || t.columns === 0) { try { ts.startColumnStrokeWeight = 0; ts.endColumnStrokeWeight = 0; } catch (e4) {} }
        out.table_style = ts.name;
    }
    return out;
};
