"""COM bridge to Adobe InDesign.

Every call runs one ExtendScript (JSX) through InDesign's COM ``DoScript``
method. Arguments go in as an ASCII-only JSON literal (non-ASCII escaped as
\\uXXXX) and results come back the same way, so Hebrew text, nikud and
te'amim cross the boundary unchanged. Text is never Unicode-normalised:
normalisation reorders Hebrew combining marks.

All COM work happens on one dedicated thread, which serialises calls and
keeps the apartment model simple.
"""

from __future__ import annotations

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pythoncom
import pywintypes
import win32com.client
from mcp.server.mcpserver.exceptions import ToolError

JSX_DIR = Path(__file__).parent / "jsx"
SCRIPT_LANGUAGE_JAVASCRIPT = 1246973031  # ScriptLanguage.JAVASCRIPT ('JScr')
PROGID = os.environ.get("INDESIGN_PROGID", "InDesign.Application")

# COM errors meaning "InDesign went away or is still starting".
_RECONNECT_HRESULTS = {
    -2147417848,  # RPC_E_DISCONNECTED
    -2147023174,  # RPC_S_SERVER_UNAVAILABLE
    -2147023170,  # RPC_S_CALL_FAILED
    -2147418111,  # RPC_E_CALL_REJECTED (busy at startup)
}


class InDesignError(ToolError):
    """InDesign reported an error. A ToolError, so the MCP client sees the message."""


class Bridge:
    def __init__(self) -> None:
        self._executor = ThreadPoolExecutor(
            max_workers=1, initializer=pythoncom.CoInitialize, thread_name_prefix="indesign-com"
        )
        self._app = None

    # -- runs on the COM thread -------------------------------------------
    def _connect(self):
        if self._app is None:
            self._app = win32com.client.Dispatch(PROGID)
        return self._app

    def _library(self) -> str:
        # Re-read each call so edits to the JSX apply without a restart.
        return "\n".join(
            (JSX_DIR / name).read_text(encoding="utf-8")
            for name in ("prelude.jsx", "tools.jsx", "styles.jsx", "audits.jsx", "proofing.jsx", "layout.jsx", "book.jsx", "wordimport.jsx", "toc.jsx")
        )

    def _run_sync(self, tool: str, args: dict, undo_name: str | None, user_code: str | None) -> Any:
        parts = [self._library()]
        if user_code is not None:
            parts.append("__TOOLS.__user = function (args) {\n" + user_code + "\n};")
        parts.append(
            "var __NAME = %s; var __ARGS = %s; var __UNDO = %s;"
            % (
                json.dumps(tool),
                json.dumps(args, ensure_ascii=True),
                json.dumps(undo_name, ensure_ascii=True),
            )
        )
        parts.append((JSX_DIR / "runner.jsx").read_text(encoding="utf-8"))
        script = "\n".join(parts)

        last_error: Exception | None = None
        for attempt in range(8):
            try:
                raw = self._connect().DoScript(script, SCRIPT_LANGUAGE_JAVASCRIPT)
                break
            except pywintypes.com_error as exc:
                if exc.args and exc.args[0] in _RECONNECT_HRESULTS:
                    self._app = None
                    last_error = exc
                    time.sleep(min(2 + attempt * 2, 10))
                    continue
                raise InDesignError(f"COM error: {exc}") from exc
        else:
            raise InDesignError(f"Could not reach InDesign ({PROGID}): {last_error}")

        try:
            payload = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise InDesignError(f"Unexpected reply from InDesign: {raw!r}") from exc
        if not payload.get("ok"):
            where = f" (line {payload['line']})" if payload.get("line") else ""
            raise InDesignError(f"{payload.get('error')}{where}")
        return payload.get("result")

    # -- public, called from the asyncio side -----------------------------
    async def call(
        self, tool: str, args: dict | None = None, *, undo_name: str | None = None, user_code: str | None = None
    ) -> Any:
        import asyncio

        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            self._executor, self._run_sync, tool, args or {}, undo_name, user_code
        )
