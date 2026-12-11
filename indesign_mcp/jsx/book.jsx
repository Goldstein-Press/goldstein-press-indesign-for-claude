// Phase 5: InDesign books (.indb) and working across their documents.

function __book(args) {
    var b = null;
    if (args.book) {
        for (var i = 0; i < app.books.length; i++) {
            var x = app.books[i];
            var p = null;
            try { p = x.fullName.fsName; } catch (e) {}
            if (x.name == args.book || (p && p.toLowerCase() == File(args.book).fsName.toLowerCase())) { b = x; break; }
        }
        if (!b) {
            var f = File(args.book);
            if (f.exists) b = app.open(f);
        }
        if (!b) throw Error("No open book named '" + args.book + "' (give its name or .indb path)");
        return b;
    }
    if (app.books.length == 1) return app.books[0];
    if (app.books.length == 0) throw Error("No book is open: give a .indb path");
    throw Error("Several books are open: say which");
}

function __content(b, which) {
    if (typeof which == "number") {
        if (!(which >= 1 && which <= b.bookContents.length)) throw Error("Book has " + b.bookContents.length + " documents");
        return b.bookContents[which - 1];
    }
    for (var i = 0; i < b.bookContents.length; i++) if (b.bookContents[i].name == which) return b.bookContents[i];
    throw Error("No document named '" + which + "' in the book");
}

function __describeBook(b) {
    var docs = [];
    for (var i = 0; i < b.bookContents.length; i++) {
        var c = b.bookContents[i], path = null;
        try { path = c.fullName.fsName; } catch (e) {}
        var isSource = false;
        try {
            // styleSourceDocument may come back as a File or as a document object.
            var src = b.styleSourceDocument, sp;
            try { sp = src.fullName.fsName; } catch (e2) { sp = src.fsName; }
            isSource = sp.toLowerCase() == c.fullName.fsName.toLowerCase();
        } catch (e) {}
        docs.push({ position: i + 1, name: c.name, path: path, status: __enumName(c.status),
                    page_range: c.documentPageRange, style_source: isSource });
    }
    var path2 = null;
    try { path2 = b.fullName.fsName; } catch (e) {}
    return { name: b.name, path: path2, modified: b.modified, automatic_pagination: b.automaticPagination, documents: docs };
}

__TOOLS.bookManage = function (args) {
    var a = args.action;
    if (a == "list") {
        var all = [];
        for (var i = 0; i < app.books.length; i++) all.push(__describeBook(app.books[i]));
        return { books: all };
    }
    if (a == "create") {
        var f = File(args.path);
        if (f.exists) throw Error("A file already exists at " + args.path);
        var nb = app.books.add(f);
        return __describeBook(nb);
    }
    var b = __book(args);
    if (a == "open" || a == "info") return __describeBook(b);
    if (a == "add") {
        for (var k = 0; k < args.documents.length; k++) {
            var df = File(args.documents[k]);
            if (!df.exists) throw Error("Document not found: " + args.documents[k]);
            b.bookContents.add(df);
        }
    } else if (a == "remove") {
        __content(b, args.document_ref).remove();
    } else if (a == "move") {
        var c = __content(b, args.document_ref);
        var to = Number(args.position);
        if (!(to >= 1 && to <= b.bookContents.length)) throw Error("position must be 1-" + b.bookContents.length);
        if (to == 1) c.move(LocationOptions.AT_BEGINNING);
        else {
            // Position counts the document's own slot, so compare against the others.
            var others = [];
            for (var m = 0; m < b.bookContents.length; m++) if (b.bookContents[m].id != c.id) others.push(b.bookContents[m]);
            c.move(LocationOptions.AFTER, others[to - 2]);
        }
    } else if (a == "style_source") {
        b.styleSourceDocument = __content(b, args.document_ref);
    } else if (a == "sync") {
        var o = b; // sync options are properties of the book itself
        var opts = args.sync || {};
        var map = { paragraph_styles: "synchronizeParagraphStyle", character_styles: "synchronizeCharacterStyle",
                    object_styles: "synchronizeObjectStyle", table_styles: "synchronizeTableStyle",
                    cell_styles: "synchronizeCellStyle", swatches: "synchronizeSwatch", parents: "synchronizeMasterPage",
                    text_variables: "synchronizeTextVariable", numbered_lists: "synchronizeBulletNumberingList",
                    cross_reference_formats: "synchronizeCrossReferenceFormat", toc_styles: "synchronizeTableOfContentStyle",
                    conditional_text: "synchronizeConditionalText" };
        for (var key in map) {
            try { o[map[key]] = opts[key] !== undefined ? !!opts[key] : (key == "paragraph_styles" || key == "character_styles" || key == "swatches"); } catch (e) {}
        }
        if (args.document_refs && args.document_refs.length) {
            var list = [];
            for (var r = 0; r < args.document_refs.length; r++) list.push(__content(b, args.document_refs[r]));
            b.synchronize(list);
        } else {
            b.synchronize();
        }
    } else if (a == "repaginate") {
        b.repaginate();
        b.updateAllNumbers();
    } else if (a == "save") {
        // Saving an unchanged book throws ("Fail to save the book as another book"),
        // and so does saving straight after a book export that is still finishing:
        // retry for a few seconds.
        if (args.path || b.modified) {
            if (!__waitForDialogs()) throw Error(__MODAL_MSG);
            for (var tries = 0; ; tries++) {
                try { if (args.path) b = b.save(File(args.path)); else b.save(); break; }
                catch (e) { if (tries >= 20 || !b.modified) { if (!b.modified) break; throw e; } $.sleep(500); }
            }
        }
    } else if (a == "close") {
        var info = __describeBook(b);
        b.close(args.save ? SaveOptions.YES : SaveOptions.NO);
        return { closed: info.name };
    } else if (a == "export_pdf") {
        var preset = app.pdfExportPresets.itemByName(args.preset || "[High Quality Print]");
        if (!preset.isValid) throw Error("No PDF preset named '" + args.preset + "'");
        var out = File(args.path);
        if (args.document_refs && args.document_refs.length) {
            var parts = [];
            for (var q = 0; q < args.document_refs.length; q++) parts.push(__content(b, args.document_refs[q]));
            b.exportFile(ExportFormat.PDF_TYPE, out, false, preset, parts);
        } else {
            b.exportFile(ExportFormat.PDF_TYPE, out, false, preset);
        }
        var res = __describeBook(b);
        res.pdf = out.fsName;
        return res;
    } else {
        throw Error("Unknown book action " + a);
    }
    return __describeBook(b);
};

// Open each listed book document (without a window if not already open) and
// report its name; Python works through them, then closes the ones opened here.
__TOOLS.bookOpenDocument = function (args) {
    var b = __book(args);
    var c = __content(b, args.position);
    var path = c.fullName;
    for (var i = 0; i < app.documents.length; i++) {
        var d = app.documents[i];
        try { if (d.fullName.fsName == path.fsName) return { name: d.name, opened_here: false, position: args.position }; } catch (e) {}
    }
    if (!path.exists) throw Error("Book document is missing: " + path.fsName);
    var nd = app.open(path, false);
    return { name: nd.name, opened_here: true, position: args.position };
};

__TOOLS.closeDocument = function (args) {
    var d = app.documents.itemByName(args.name);
    if (d.isValid) d.close(args.save ? SaveOptions.YES : SaveOptions.NO);
    return null;
};
