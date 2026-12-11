// Runs __TOOLS[__NAME](__ARGS) with dialogs suppressed. Edits are wrapped in
// one undo step named __UNDO, so a single Ctrl+Z reverses a whole call.
var __reply;
(function () {
    var ui = app.scriptPreferences.userInteractionLevel;
    app.scriptPreferences.userInteractionLevel = UserInteractionLevels.NEVER_INTERACT;
    try {
        var fn = __TOOLS[__NAME];
        if (!fn) throw Error("Unknown tool " + __NAME);
        var result;
        var failure = null;
        if (__UNDO) {
            app.doScript(function () {
                try { result = fn(__ARGS); } catch (e) { failure = e; }
            }, ScriptLanguage.JAVASCRIPT, undefined, UndoModes.ENTIRE_SCRIPT, __UNDO);
            if (failure) throw failure;
        } else {
            result = fn(__ARGS);
        }
        __reply = __json({ ok: true, result: result === undefined ? null : result });
    } catch (e) {
        __reply = __json({ ok: false, error: String(e.message || e), line: e.line || null });
    } finally {
        app.scriptPreferences.userInteractionLevel = ui;
    }
})();
__reply;
