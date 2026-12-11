// Shared helpers. ExtendScript is ES3: no JSON object, no Array.map.

function __hex4(c) {
    var h = c.toString(16);
    while (h.length < 4) h = "0" + h;
    return h;
}

// JSON string literal with every non-ASCII character escaped, so the reply
// survives any code page on the way back to Python.
function __str(s) {
    var out = '"';
    for (var i = 0; i < s.length; i++) {
        var c = s.charCodeAt(i);
        var ch = s.charAt(i);
        if (ch == '"') out += '\\"';
        else if (ch == "\\") out += "\\\\";
        else if (c < 0x20 || c > 0x7e) out += "\\u" + __hex4(c);
        else out += ch;
    }
    return out + '"';
}

function __json(v) {
    if (v === null || v === undefined) return "null";
    var t = typeof v;
    if (t == "number") return isFinite(v) ? String(v) : "null";
    if (t == "boolean") return String(v);
    if (t == "string") return __str(v);
    if (v instanceof Array) {
        var a = [];
        for (var i = 0; i < v.length; i++) a.push(__json(v[i]));
        return "[" + a.join(",") + "]";
    }
    if (t == "object" && v.constructor === Object) {
        var p = [];
        for (var k in v) if (v.hasOwnProperty(k)) p.push(__str(k) + ":" + __json(v[k]));
        return "{" + p.join(",") + "}";
    }
    // InDesign objects and enumerators: fall back to their string form.
    return __str(String(v));
}

function __arr(v) {
    return v instanceof Array ? v : [v];
}

function __enumName(v) {
    try { return v === null || v === undefined ? null : String(v); } catch (e) { return null; }
}

function __name(obj) {
    try { return obj && obj.isValid ? obj.name : null; } catch (e) { return null; }
}

function __doc(args) {
    if (args && args.document) {
        var d = app.documents.itemByName(args.document);
        if (!d.isValid) throw Error("No open document named '" + args.document + "'");
        return d;
    }
    if (app.documents.length == 0) throw Error("No document is open");
    return app.activeDocument;
}

function __story(doc, id) {
    var s = doc.stories.itemByID(Number(id));
    if (!s.isValid) throw Error("No story with id " + id + " in " + doc.name);
    return s;
}

// Page by 1-based position in the document (not its displayed page name,
// which can repeat across sections).
function __page(doc, n) {
    n = Number(n);
    if (!(n >= 1 && n <= doc.pages.length)) throw Error("Page " + n + " is out of range (1-" + doc.pages.length + ")");
    return doc.pages[n - 1];
}

function __unitsName(doc) {
    return __enumName(doc.viewPreferences.horizontalMeasurementUnits);
}

// Paragraph separators: accept \n or \r from callers, InDesign wants \r.
function __toID(text) {
    return String(text).replace(/\r\n/g, "\r").replace(/\n/g, "\r");
}

function __fromID(text) {
    return String(text).replace(/\r/g, "\n");
}

// InDesign refuses to save while one of its dialogs is open (the user may be
// working in it), and says "open transactions in process on the database".
// Wait a few seconds for the dialog to close, then say what's wrong.
var __MODAL_MSG = "InDesign has a dialog open, so it can't save. Close the dialog in InDesign and try again.";

function __waitForDialogs() {
    for (var i = 0; i < 10 && app.modalState; i++) $.sleep(300);
    return !app.modalState;
}

function __save(d, file) {
    __waitForDialogs();
    try { return file ? d.save(file) : d.save(); }
    catch (e) {
        if (app.modalState || /open transactions/i.test(String(e.message || e))) throw Error(__MODAL_MSG);
        throw e;
    }
}
