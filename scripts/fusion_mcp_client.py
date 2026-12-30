"""Stdlib-only client and CLI for the live Autodesk Fusion 360 MCP server.

Uses MCP Streamable HTTP against http://127.0.0.1:27182/mcp and coordinates
non-read-only script execution across processes with a Windows file lock.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import msvcrt
from pathlib import Path
import sys
import time
import urllib.error
import urllib.request

DEFAULT_URL = "http://127.0.0.1:27182/mcp"
DEFAULT_LOCK_PATH = Path(__file__).resolve().parents[1] / ".fusion_mcp.lock"
PROTOCOL_VERSION = "2025-03-26"
LOCK_POLL_INTERVAL_S = 0.1

PING_SCRIPT = """import json
import sys
import adsk.core
import adsk.fusion


def _collect_status():
    app = adsk.core.Application.get()
    active_doc = app.activeDocument
    open_docs = []
    for doc in app.documents:
        data_file = doc.dataFile
        open_docs.append({
            "name": doc.name,
            "isModified": bool(doc.isModified),
            "isSaved": bool(doc.isSaved),
            "dataFile": data_file.name if data_file is not None else None,
        })
    return {
        "fusionVersion": app.version,
        "pythonVersion": sys.version,
        "activeDocument": (
            {
                "name": active_doc.name,
                "isModified": bool(active_doc.isModified),
                "isSaved": bool(active_doc.isSaved),
            }
            if active_doc is not None
            else None
        ),
        "openDocuments": open_docs,
    }


def run(context):
    print(json.dumps(_collect_status(), indent=2))
"""


@contextlib.contextmanager
def _exclusive_file_lock(lock_path: Path, timeout: float = 300.0):
    """Acquire a cross-process exclusive Windows byte-range lock."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + max(0.0, float(timeout))
    handle = lock_path.open("a+b")
    locked = False
    try:
        while True:
            try:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                locked = True
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(
                        f"Timed out after {timeout}s waiting for Fusion MCP lock: {lock_path}"
                    )
                time.sleep(LOCK_POLL_INTERVAL_S)
        handle.seek(0, 2)
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        yield
    finally:
        if locked:
            try:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
        handle.close()


def _parse_sse_payload(body: str, expected_id: int | None) -> dict:
    """Parse one or more SSE events and return the matching JSON-RPC object."""
    events: list[dict] = []
    data_lines: list[str] = []

    def flush_event() -> None:
        if not data_lines:
            return
        chunk = "\n".join(data_lines).strip()
        data_lines.clear()
        if not chunk or chunk == "[DONE]":
            return
        try:
            obj = json.loads(chunk)
        except json.JSONDecodeError:
            return
        if isinstance(obj, dict):
            events.append(obj)

    for line in body.splitlines():
        if line == "":
            flush_event()
        elif line.startswith("data:"):
            data_lines.append(line[5:].lstrip(" "))
    flush_event()

    if not events:
        raise ValueError(f"No JSON-RPC payload found in SSE response: {body[:300]!r}")
    if expected_id is not None:
        for obj in events:
            if obj.get("id") == expected_id:
                return obj
    return events[-1]


def _parse_http_body(content_type: str, body: str, expected_id: int | None) -> dict:
    text = body.strip()
    if not text:
        return {}
    if "text/event-stream" in content_type.lower() or text.startswith(("data:", "event:")):
        return _parse_sse_payload(text, expected_id)
    parsed = json.loads(text)
    if isinstance(parsed, list):
        if expected_id is not None:
            for item in parsed:
                if isinstance(item, dict) and item.get("id") == expected_id:
                    return item
        for item in reversed(parsed):
            if isinstance(item, dict):
                return item
        return {"raw_list": parsed}
    if not isinstance(parsed, dict):
        return {"value": parsed}
    return parsed


def _is_session_error_http(status: int, body: str) -> bool:
    if status == 404:
        return True
    if status == 400 and "session" in body.lower():
        return True
    return False


def _is_session_error_rpc(response: dict) -> bool:
    err = response.get("error")
    if not isinstance(err, dict):
        return False
    msg = str(err.get("message", "")).lower()
    if "session" not in msg and "not initialized" not in msg:
        return False
    return any(
        token in msg
        for token in ("expired", "invalid", "not found", "missing", "unknown", "not initialized")
    )


def _extract_first_text(response: dict) -> str | None:
    result = response.get("result")
    if not isinstance(result, dict):
        return None
    content = result.get("content")
    if not isinstance(content, list):
        return None
    for item in content:
        if isinstance(item, dict) and isinstance(item.get("text"), str):
            return item["text"]
    return None


def _normalize_script_response(response: dict) -> dict:
    """Normalize a tools/call response for fusion_mcp_execute (script)."""
    if isinstance(response.get("error"), dict):
        rpc_err = response["error"]
        return {
            "success": False,
            "message": str(rpc_err.get("message", "")),
            "error": json.dumps(rpc_err),
            "raw": response,
        }

    result = response.get("result")
    if not isinstance(result, dict):
        return {
            "success": False,
            "message": "",
            "error": "Unexpected MCP response without 'result' object",
            "raw": response,
        }

    is_error = bool(result.get("isError", False))
    text = _extract_first_text(response)
    if text is None:
        return {
            "success": not is_error,
            "message": "",
            "error": json.dumps(result) if is_error else None,
            "raw": response,
        }

    stripped = text.strip()
    if stripped.startswith("{"):
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, dict):
            if "success" in payload:
                success = bool(payload["success"]) and not is_error
            else:
                success = (not is_error) and (not payload.get("error"))
            msg = payload.get("message")
            if not msg and payload.get("output") is not None:
                msg = str(payload["output"])
            elif not msg and payload.get("result") is not None:
                msg = (
                    payload["result"]
                    if isinstance(payload["result"], str)
                    else json.dumps(payload["result"])
                )
            elif msg is None:
                msg = text if success else ""
            else:
                msg = str(msg)
            err_val = payload.get("error")
            if err_val is not None:
                error = err_val if isinstance(err_val, str) else json.dumps(err_val)
            elif not success:
                error = text
            else:
                error = None
            return {
                "success": success,
                "message": msg,
                "error": error,
                "raw": response,
            }

    return {
        "success": not is_error,
        "message": text if not is_error else "",
        "error": text if is_error else None,
        "raw": response,
    }


def _normalize_read_response(response: dict) -> dict:
    """Normalize a tools/call response for fusion_mcp_read."""
    if isinstance(response.get("error"), dict):
        rpc_err = response["error"]
        return {
            "success": False,
            "message": str(rpc_err.get("message", "")),
            "error": json.dumps(rpc_err),
            "data": None,
            "raw": response,
        }

    result = response.get("result")
    if not isinstance(result, dict):
        return {
            "success": False,
            "message": "",
            "error": "Unexpected MCP response without 'result' object",
            "data": None,
            "raw": response,
        }

    is_error = bool(result.get("isError", False))
    text = _extract_first_text(response)
    data = None
    if text is not None:
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            data = text

    if isinstance(data, dict):
        success = (
            bool(data["success"]) and not is_error
            if "success" in data
            else (not is_error) and (not data.get("error"))
        )
        err_val = data.get("error")
        error = (
            (err_val if isinstance(err_val, str) else json.dumps(err_val))
            if err_val is not None
            else (text if not success else None)
        )
        msg = str(data.get("message", "")) if "message" in data else ""
    else:
        success = not is_error
        error = text if is_error else None
        msg = text if (isinstance(text, str) and not is_error) else ""

    return {
        "success": success,
        "message": msg,
        "error": error,
        "data": data,
        "raw": response,
    }


class _SessionExpiredError(RuntimeError):
    """Raised internally when the MCP server reports an invalid/expired session."""


class FusionMCPClient:
    """Minimal MCP Streamable HTTP client for Autodesk Fusion 360."""

    def __init__(
        self,
        url: str = DEFAULT_URL,
        timeout: int = 300,
        lock_path: str | Path | None = None,
    ) -> None:
        self.url = url
        self.timeout = timeout
        self.lock_path = Path(lock_path) if lock_path is not None else DEFAULT_LOCK_PATH
        self._session_id: str | None = None
        self._initialized = False
        self._next_id = 1

    def _alloc_id(self) -> int:
        req_id = self._next_id
        self._next_id += 1
        return req_id

    def _post(
        self,
        payload: dict,
        *,
        timeout: int | None = None,
        include_session: bool = True,
    ) -> tuple[dict, str | None]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if include_session and self._session_id:
            headers["MCP-Session-Id"] = self._session_id
        body_bytes = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(self.url, data=body_bytes, headers=headers, method="POST")
        eff_timeout = self.timeout if timeout is None else timeout
        expected_id = payload.get("id")
        try:
            with urllib.request.urlopen(req, timeout=eff_timeout) as resp:
                session_id = resp.headers.get("MCP-Session-Id")
                content_type = resp.headers.get("Content-Type", "")
                raw_text = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            if include_session and _is_session_error_http(exc.code, err_body):
                raise _SessionExpiredError(
                    f"HTTP {exc.code} session error: {err_body[:300]}"
                ) from exc
            raise RuntimeError(f"HTTP {exc.code}: {err_body[:500]}") from exc
        parsed = _parse_http_body(content_type, raw_text, expected_id)
        if include_session and _is_session_error_rpc(parsed):
            raise _SessionExpiredError(json.dumps(parsed.get("error")))
        return parsed, session_id

    def initialize(self, timeout: int | None = None) -> dict:
        """Perform the MCP Streamable HTTP handshake."""
        self._session_id = None
        self._initialized = False
        init_payload = {
            "jsonrpc": "2.0",
            "id": self._alloc_id(),
            "method": "initialize",
            "params": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "misc60-fusion-client", "version": "1.0"},
            },
        }
        resp, session_id = self._post(
            init_payload,
            timeout=timeout,
            include_session=False,
        )
        if isinstance(resp.get("error"), dict):
            raise RuntimeError(f"MCP initialize failed: {json.dumps(resp['error'])}")
        self._session_id = session_id
        self._initialized = True
        self._post(
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            timeout=timeout,
            include_session=True,
        )
        return resp

    def _call_tool(
        self,
        name: str,
        arguments: dict,
        *,
        timeout: int | None = None,
    ) -> dict:
        for attempt in range(2):
            if not self._initialized:
                self.initialize(timeout=timeout)
            payload = {
                "jsonrpc": "2.0",
                "id": self._alloc_id(),
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            }
            try:
                resp, new_sid = self._post(payload, timeout=timeout, include_session=True)
                if new_sid:
                    self._session_id = new_sid
                return resp
            except _SessionExpiredError:
                self._session_id = None
                self._initialized = False
                if attempt == 1:
                    raise
        raise RuntimeError("Unreachable retry loop exit")

    def run_script(
        self,
        script_code: str,
        read_only: bool = False,
        timeout: int | None = None,
        lock_timeout: int = 300,
    ) -> dict:
        """Execute a Python script inside Fusion 360."""
        arguments = {
            "featureType": "script",
            "object": {
                "script": script_code,
                "readOnly": bool(read_only),
            },
        }
        try:
            if read_only:
                raw = self._call_tool("fusion_mcp_execute", arguments, timeout=timeout)
            else:
                with _exclusive_file_lock(self.lock_path, timeout=lock_timeout):
                    raw = self._call_tool("fusion_mcp_execute", arguments, timeout=timeout)
        except (TimeoutError, RuntimeError, urllib.error.URLError, OSError, ValueError) as exc:
            return {
                "success": False,
                "message": "",
                "error": str(exc),
                "raw": {},
            }
        return _normalize_script_response(raw)

    def run_script_file(
        self,
        path: str | Path,
        read_only: bool = False,
        timeout: int | None = None,
    ) -> dict:
        """Read a UTF-8 Python script file and execute it via run_script."""
        script_path = Path(path)
        script_code = script_path.read_text(encoding="utf-8")
        return self.run_script(script_code, read_only=read_only, timeout=timeout)

    def read_query(self, query_type: str, **kwargs) -> dict:
        """Run a fusion_mcp_read query and return a normalized dict."""
        timeout = kwargs.pop("timeout", None)
        arguments = {"queryType": query_type}
        for key, value in kwargs.items():
            if value is not None:
                arguments[key] = value
        try:
            raw = self._call_tool("fusion_mcp_read", arguments, timeout=timeout)
        except (RuntimeError, urllib.error.URLError, OSError, ValueError) as exc:
            return {
                "success": False,
                "message": "",
                "error": str(exc),
                "data": None,
                "raw": {},
            }
        return _normalize_read_response(raw)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Client CLI for the Autodesk Fusion 360 MCP server."
    )
    parser.add_argument(
        "--url",
        default=DEFAULT_URL,
        help=f"Fusion MCP endpoint URL (default: {DEFAULT_URL})",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=300,
        help="HTTP request timeout in seconds (default: 300)",
    )
    parser.add_argument(
        "--read-only",
        action="store_true",
        help="Run --run-script with readOnly=True (skips write lock).",
    )
    parser.add_argument(
        "--filter",
        dest="api_filter",
        default=None,
        help="Namespace/class filter for --api-doc (e.g., adsk.fusion).",
    )
    parser.add_argument(
        "--api-category",
        choices=("class", "member", "description", "all"),
        default="all",
        help="Category for --api-doc search (default: all).",
    )

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--ping",
        action="store_true",
        help="Run a read-only script reporting Fusion version and open documents.",
    )
    group.add_argument(
        "--run-script",
        metavar="PATH",
        help="Execute a UTF-8 Python script file in Fusion 360.",
    )
    group.add_argument(
        "--api-doc",
        metavar="PATTERN",
        help="Query Fusion apiDocumentation with a regex searchPattern.",
    )
    group.add_argument(
        "--query",
        metavar="QUERY_TYPE",
        help="Run a fusion_mcp_read query (e.g., licensing, activeCommand, projects).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    client = FusionMCPClient(url=args.url, timeout=args.timeout)

    if args.ping:
        res = client.run_script(PING_SCRIPT, read_only=True, timeout=args.timeout)
        print(json.dumps({k: v for k, v in res.items() if k != "raw"}, indent=2))
        return 0 if res["success"] else 1

    if args.run_script:
        res = client.run_script_file(
            args.run_script,
            read_only=args.read_only,
            timeout=args.timeout,
        )
        print(json.dumps({k: v for k, v in res.items() if k != "raw"}, indent=2))
        return 0 if res["success"] else 1

    if args.api_doc:
        res = client.read_query(
            "apiDocumentation",
            searchPattern=args.api_doc,
            filter=args.api_filter,
            apiCategory=args.api_category,
            timeout=args.timeout,
        )
        print(json.dumps({k: v for k, v in res.items() if k != "raw"}, indent=2))
        return 0 if res["success"] else 1

    res = client.read_query(args.query, timeout=args.timeout)
    print(json.dumps({k: v for k, v in res.items() if k != "raw"}, indent=2))
    return 0 if res["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
