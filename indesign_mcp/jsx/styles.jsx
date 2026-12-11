// Phase 2: style management.

var __COMPOSERS = {
    "world-ready": "Adobe World-Ready Paragraph Composer",
    "world-ready-single-line": "Adobe World-Ready Single-line Composer",
    "paragraph": "Adobe Paragraph Composer",
    "single-line": "Adobe Single-line Composer"
};

var __JUSTIFY = {
    "left": "LEFT_ALIGN", "right": "RIGHT_ALIGN", "center": "CENTER_ALIGN",
    "justify": "LEFT_JUSTIFIED", "justify-left": "LEFT_JUSTIFIED", "justify-right": "RIGHT_JUSTIFIED",
    "justify-center": "CENTER_JUSTIFIED", "justify-all": "FULLY_JUSTIFIED",
    "towards-spine": "TO_BINDING_SIDE", "away-from-spine": "AWAY_FROM_BINDING_SIDE"
};

// Find a style by name, or "Group/Name" for one inside a style group.
function __findStyle(doc, kind, name) {
    var coll = kind == "character" ? doc.characterStyles : doc.paragraphStyles;
    var groups = kind == "character" ? doc.characterStyleGroups : doc.paragraphStyleGroups;
    var parts = String(name).split("/");
    if (parts.length > 1 && name.charAt(0) != "[") {
        var g = groups.itemByName(parts[0]);
        for (var i = 1; i < parts.length - 1 && g.isValid; i++) {
            g = (kind == "character" ? g.characterStyleGroups : g.paragraphStyleGroups).itemByName(parts[i]);
        }
        if (g.isValid) {
            var inGroup = (kind == "character" ? g.characterStyles : g.paragraphStyles).itemByName(parts[parts.length - 1]);
            if (inGroup.isValid) return inGroup;
        }
    }
    var s = coll.itemByName(name);
    return s.isValid ? s : null;
}

function __requireStyle(doc, kind, name) {
    var s = __findStyle(doc, kind, name);
    if (!s) throw Error("No " + kind + " style named '" + name + "'");
    return s;
}

function __swatch(doc, name) {
    var sw = doc.swatches.itemByName(name);
    if (!sw.isValid) throw Error("No swatch named '" + name + "'");
    return sw;
}

// Translate friendly keys into InDesign properties. Anything under `raw` is
// passed through untouched, for properties not covered here.
function __styleProps(doc, kind, p) {
    var o = {};
    if (p.font !== undefined) o.appliedFont = p.font;
    if (p.font_style !== undefined) o.fontStyle = p.font_style;
    if (p.size !== undefined) o.pointSize = p.size;
    if (p.leading !== undefined) o.leading = p.leading == "auto" ? Leading.AUTO : p.leading;
    if (p.tracking !== undefined) o.tracking = p.tracking;
    if (p.color !== undefined) o.fillColor = __swatch(doc, p.color);
    if (p.language !== undefined) {
        var lang = app.languagesWithVendors.itemByName(p.language);
        if (!lang.isValid) throw Error("Unknown language '" + p.language + "' (e.g. 'Hebrew', 'English: UK')");
        o.appliedLanguage = lang;
    }
    if (p.digits !== undefined) {
        var dg = { "default": "DEFAULT_DIGITS", "arabic": "ARABIC_DIGITS", "hindi": "HINDI_DIGITS", "farsi": "FARSI_DIGITS", "native": "NATIVE_DIGITS" };
        if (!dg[p.digits]) throw Error("digits must be one of default, arabic, hindi, farsi, native");
        o.digitsType = DigitsTypeOptions[dg[p.digits]];
    }
    if (p.character_direction !== undefined) {
        var cd = { "default": "DEFAULT_DIRECTION", "ltr": "LEFT_TO_RIGHT_DIRECTION", "rtl": "RIGHT_TO_LEFT_DIRECTION" };
        o.characterDirection = CharacterDirectionOptions[cd[p.character_direction]];
    }
    if (kind == "paragraph") {
        if (p.direction !== undefined) {
            if (p.direction != "rtl" && p.direction != "ltr") throw Error("direction must be 'rtl' or 'ltr'");
            o.paragraphDirection = p.direction == "rtl" ? ParagraphDirectionOptions.RIGHT_TO_LEFT_DIRECTION : ParagraphDirectionOptions.LEFT_TO_RIGHT_DIRECTION;
        }
        if (p.composer !== undefined) o.composer = __COMPOSERS[p.composer] || p.composer;
        if (p.justification !== undefined) {
            var j = __JUSTIFY[p.justification];
            if (!j) throw Error("Unknown justification '" + p.justification + "'");
            o.justification = Justification[j];
        }
        var lengths = { space_before: "spaceBefore", space_after: "spaceAfter", first_line_indent: "firstLineIndent",
            left_indent: "leftIndent", right_indent: "rightIndent", last_line_indent: "lastLineIndent" };
        for (var k in lengths) if (p[k] !== undefined) o[lengths[k]] = p[k];
        // Lines of the next paragraph to keep with this one (0-5); true means 2.
        if (p.keep_with_next !== undefined) o.keepWithNext = p.keep_with_next === true ? 2 : (p.keep_with_next === false ? 0 : p.keep_with_next);
        if (p.keep_lines_together !== undefined) o.keepLinesTogether = p.keep_lines_together;
        if (p.hyphenation !== undefined) o.hyphenation = p.hyphenation;
        if (p.drop_cap_lines !== undefined) o.dropCapLines = p.drop_cap_lines;
        if (p.drop_cap_characters !== undefined) o.dropCapCharacters = p.drop_cap_characters;
        if (p.next_style !== undefined) o.nextStyle = __requireStyle(doc, "paragraph", p.next_style);
    }
    if (p.raw) for (var r in p.raw) o[r] = p.raw[r];
    return o;
}

function __describeStyle(s, kind) {
    function v(fn) { try { return fn(); } catch (e) { return null; } }
    var out = {
        name: s.name,
        based_on: v(function () { return typeof s.basedOn == "string" ? s.basedOn : s.basedOn.name; }),
        font: v(function () { return typeof s.appliedFont == "string" ? s.appliedFont : s.appliedFont.name; }),
        font_style: v(function () { return s.fontStyle; }),
        size: v(function () { return s.pointSize; }),
        leading: v(function () { return String(s.leading); }),
        language: v(function () { return s.appliedLanguage.name; }),
        color: v(function () { return s.fillColor.name; })
    };
    if (kind == "paragraph") {
        out.direction = v(function () { return String(s.paragraphDirection); });
        out.composer = v(function () { return s.composer; });
        out.justification = v(function () { return String(s.justification); });
        out.space_before = v(function () { return s.spaceBefore; });
        out.space_after = v(function () { return s.spaceAfter; });
        out.first_line_indent = v(function () { return s.firstLineIndent; });
        out.next_style = v(function () { return s.nextStyle.name; });
    }
    // Character styles leave unset attributes as NothingEnum; drop those.
    for (var k in out) if (out[k] === "NOTHING" || out[k] === "") out[k] = null;
    return out;
}

function __allStyles(container, kind, prefix, out) {
    var coll = kind == "character" ? container.characterStyles : container.paragraphStyles;
    var all = coll.everyItem().getElements();
    for (var i = 0; i < all.length; i++) {
        var d = __describeStyle(all[i], kind);
        d.name = prefix + d.name;
        out.push(d);
    }
    var groups = kind == "character" ? container.characterStyleGroups : container.paragraphStyleGroups;
    for (var g = 0; g < groups.length; g++) __allStyles(groups[g], kind, prefix + groups[g].name + "/", out);
    return out;
}

__TOOLS.listStyles = function (args) {
    var d = __doc(args);
    var kind = args.kind || "paragraph";
    var styles = __allStyles(d, kind, "", []);
    if (args.with_usage) {
        // Count paragraphs (or text runs) using each style.
        var counts = {};
        var stories = d.stories.everyItem().getElements();
        for (var s = 0; s < stories.length; s++) {
            var coll = kind == "character" ? stories[s].textStyleRanges : stories[s].paragraphs;
            if (!coll.length) continue;
            var used = __arr(kind == "character" ? coll.everyItem().appliedCharacterStyle : coll.everyItem().appliedParagraphStyle);
            for (var u = 0; u < used.length; u++) {
                var n = __name(used[u]);
                counts[n] = (counts[n] || 0) + 1;
            }
        }
        for (var i = 0; i < styles.length; i++) {
            var leaf = styles[i].name.split("/").pop();
            styles[i].uses = counts[leaf] || 0;
        }
    }
    return { kind: kind, units: __unitsName(d), styles: styles };
};

__TOOLS.defineStyle = function (args) {
    var d = __doc(args);
    var kind = args.kind || "paragraph";
    // A style in a group is found by its "Group/Name" path, so look there first:
    // otherwise redefining a grouped style tries to create a duplicate.
    var s = (args.group && __findStyle(d, kind, args.group + "/" + args.name)) || __findStyle(d, kind, args.name);
    var created = false;
    if (!s) {
        var container = d;
        var leaf = args.name;
        if (args.group) {
            var groups = kind == "character" ? d.characterStyleGroups : d.paragraphStyleGroups;
            var g = groups.itemByName(args.group);
            if (!g.isValid) g = groups.add({ name: args.group });
            container = g;
        }
        s = (kind == "character" ? container.characterStyles : container.paragraphStyles).add({ name: leaf });
        created = true;
    }
    if (args.based_on) s.basedOn = __requireStyle(d, kind, args.based_on);
    var props = __styleProps(d, kind, args.properties || {});
    for (var k in props) {
        try { s[k] = props[k]; }
        catch (e) { throw Error("Could not set " + k + " on '" + args.name + "': " + e.message); }
    }
    return { created: created, style: __describeStyle(s, kind) };
};

function __paragraphRange(s, start, end) {
    var total = s.paragraphs.length;
    start = Math.max(0, start || 0);
    end = end === undefined || end === null ? start : end;
    if (end < 0) end = total - 1;
    if (start >= total || end >= total || end < start) throw Error("Paragraph range " + start + "-" + end + " is out of range (0-" + (total - 1) + ")");
    return { start: start, end: end };
}

__TOOLS.applyParagraphStyle = function (args) {
    var d = __doc(args);
    var s = __story(d, args.story_id);
    var style = __requireStyle(d, "paragraph", args.style);
    var r = __paragraphRange(s, args.start, args.end);
    for (var i = r.start; i <= r.end; i++) {
        s.paragraphs[i].applyParagraphStyle(style, !!args.clear_overrides);
    }
    return { story_id: s.id, style: style.name, start: r.start, end: r.end, overset: s.overflows };
};

// Apply a character style to every match of `text` (or to a character range)
// within a story, optionally limited to a paragraph range.
__TOOLS.applyCharacterStyle = function (args) {
    var d = __doc(args);
    var s = __story(d, args.story_id);
    var style = args.style == "[None]" ? d.characterStyles.itemByName("[None]") : __requireStyle(d, "character", args.style);
    var targets = [];
    var scope = s;
    if (args.start !== undefined && args.start !== null) {
        var r = __paragraphRange(s, args.start, args.end);
        scope = s.paragraphs.itemByRange(r.start, r.end);
    }
    if (args.text) {
        app.findTextPreferences = NothingEnum.NOTHING;
        app.changeTextPreferences = NothingEnum.NOTHING;
        var o = app.findChangeTextOptions;
        o.caseSensitive = args.case_sensitive !== false;
        o.wholeWord = !!args.whole_word;
        o.ignoreDiacritics = !!args.ignore_diacritics;
        o.includeFootnotes = true;
        app.findTextPreferences.findWhat = __toID(args.text);
        try { targets = scope.findText(); }
        finally { app.findTextPreferences = NothingEnum.NOTHING; }
    } else {
        throw Error("Give `text` to match");
    }
    // findText on a paragraph range returns one array of matches per paragraph.
    var flat = [];
    (function walk(a) {
        for (var w = 0; w < a.length; w++) {
            if (a[w] instanceof Array) walk(a[w]); else flat.push(a[w]);
        }
    })(targets);
    targets = flat;
    for (var i = 0; i < targets.length; i++) targets[i].applyCharacterStyle(style);
    return { story_id: s.id, style: style.name, applied: targets.length };
};

// Paragraphs whose formatting departs from their paragraph style, with the
// properties that differ in each run of text.
__TOOLS.findOverrides = function (args) {
    var d = __doc(args);
    var stories = args.story_id !== undefined && args.story_id !== null ? [__story(d, args.story_id)] : d.stories.everyItem().getElements();
    var limit = args.limit || 100;
    var props = ["appliedFont", "fontStyle", "pointSize", "leading", "tracking", "fillColor", "appliedLanguage",
                 "paragraphDirection", "justification", "composer", "spaceBefore", "spaceAfter", "firstLineIndent"];
    function val(x) {
        if (x === null || x === undefined) return null;
        if (typeof x == "object") {
            try { if (typeof x.name == "string") return x.name; } catch (e) {}
        }
        return String(x);
    }
    var found = [], scanned = 0, truncated = false;
    for (var si = 0; si < stories.length && !truncated; si++) {
        var s = stories[si];
        if (!s.paragraphs.length) continue;
        var flags = __arr(s.paragraphs.everyItem().styleOverridden);
        for (var pi = 0; pi < flags.length; pi++) {
            scanned++;
            if (!flags[pi]) continue;
            if (found.length >= limit) { truncated = true; break; }
            var para = s.paragraphs[pi];
            var style = para.appliedParagraphStyle;
            var diffs = {};
            var runs = para.textStyleRanges.everyItem().getElements();
            for (var ri = 0; ri < runs.length; ri++) {
                var cs = runs[ri].appliedCharacterStyle;
                var csSets = {};
                if (cs && cs.isValid && cs.name != "[None]") {
                    for (var q = 0; q < props.length; q++) {
                        try { var cv = val(cs[props[q]]); if (cv && cv != "NOTHING") csSets[props[q]] = true; } catch (e) {}
                    }
                }
                for (var k = 0; k < props.length; k++) {
                    var name = props[k];
                    if (csSets[name]) continue; // set by a character style: not an override
                    var a, b;
                    try { a = val(runs[ri][name]); b = val(style[name]); } catch (e) { continue; }
                    if (a !== b) diffs[name] = { style: b, actual: a };
                }
            }
            var text = String(para.contents);
            var item = { story_id: s.id, index: pi, style: style.name, preview: __fromID(text.substr(0, 60)), differences: diffs };
            found.push(item);
        }
    }
    return { paragraphs_scanned: scanned, overridden: found.length, truncated: truncated, items: found };
};

__TOOLS.clearOverrides = function (args) {
    var d = __doc(args);
    var s = __story(d, args.story_id);
    var r = __paragraphRange(s, args.start, args.end);
    var type = { all: "ALL", character: "CHARACTER_ONLY", paragraph: "PARAGRAPH_ONLY" }[args.scope || "all"];
    if (!type) throw Error("scope must be all, character or paragraph");
    for (var i = r.start; i <= r.end; i++) s.paragraphs[i].clearOverrides(OverrideType[type]);
    return { story_id: s.id, start: r.start, end: r.end, scope: args.scope || "all" };
};
