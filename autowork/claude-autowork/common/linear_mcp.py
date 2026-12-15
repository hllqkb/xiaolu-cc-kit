"""Linear MCP 的独立 OAuth 登录、续期和工具调用。"""
from __future__ import annotations

import argparse
import base64
import fcntl
import hashlib
import json
import secrets
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import BinaryIO, Iterator

TOKEN_FILE = Path.home() / ".config/claude-autowork/linear-mcp.json"
SERVER = "https://mcp.linear.app"
RESOURCE = SERVER + "/mcp"
PORT = 8765
REDIRECT = f"http://127.0.0.1:{PORT}/callback"
VERSION = "2025-06-18"
LOGIN_HINT = "请运行 python3 common/linear_mcp.py login"


@contextmanager
def _locked() -> Iterator[None]:
    """watch 和 worker 共用轮换的刷新令牌，读取和换新放在同一把锁里。"""
    TOKEN_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TOKEN_FILE.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _post(path: str, fields: dict, *, form: bool = False) -> dict:
    body = urllib.parse.urlencode(fields) if form else json.dumps(fields)
    mime = "application/x-www-form-urlencoded" if form else "application/json"
    req = urllib.request.Request(SERVER + path, data=body.encode(), headers={"Content-Type": mime})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def _save_tokens(credentials: dict, result: dict) -> None:
    updated = {**credentials, "access_token": result["access_token"],
               "refresh_token": result.get("refresh_token") or credentials.get("refresh_token"),
               "expires_at": time.time() + int(result["expires_in"])}
    if not updated["refresh_token"]:
        raise RuntimeError("Linear 没有返回刷新令牌")
    with tempfile.NamedTemporaryFile(dir=TOKEN_FILE.parent, mode="w", delete=False) as tmp:
        path = Path(tmp.name)
        try:
            json.dump(updated, tmp)
            tmp.flush()
            path.replace(TOKEN_FILE)
        finally:
            path.unlink(missing_ok=True)


def login() -> None:
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    callback: dict[str, str] = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            pass  # 回调地址里有授权码。

        def do_GET(self) -> None:
            url = urllib.parse.urlsplit(self.path)
            query = urllib.parse.parse_qs(url.query)
            if url.path != "/callback" or query.get("state") != [state]:
                self.send_error(400)
                return
            callback.update({key: values[0] for key, values in query.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write("请返回终端查看授权结果。".encode())

    with HTTPServer(("127.0.0.1", PORT), Handler) as server:
        saved = json.loads(TOKEN_FILE.read_text()) if TOKEN_FILE.exists() else {}
        client_id = saved.get("client_id") or _post("/register", {
            "client_name": "claude-autowork", "redirect_uris": [REDIRECT], "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
        })["client_id"]
        url = SERVER + "/authorize?" + urllib.parse.urlencode({
            "response_type": "code", "client_id": client_id, "redirect_uri": REDIRECT, "scope": "read write",
            "resource": RESOURCE, "state": state, "code_challenge_method": "S256", "code_challenge": challenge,
        })
        print(f"请在浏览器打开：{url}", flush=True)
        try:
            webbrowser.open(url)
        except webbrowser.Error:
            pass
        while not callback:
            server.handle_request()
    if not callback.get("code"):
        raise RuntimeError("未获得授权码：" + callback.get("error", "回调缺少 code"))
    with _locked():
        result = _post("/token", {"grant_type": "authorization_code", "code": callback["code"],
                                  "client_id": client_id, "redirect_uri": REDIRECT, "code_verifier": verifier,
                                  "resource": RESOURCE}, form=True)
        _save_tokens({"client_id": client_id, "redirect_uri": REDIRECT}, result)
    print("Linear 授权已保存。")


def access_token(rejected: str | None = None) -> str:
    with _locked():
        try:
            saved = json.loads(TOKEN_FILE.read_text())
        except FileNotFoundError as err:
            raise RuntimeError(f"缺少 Linear MCP 凭据，{LOGIN_HINT}") from err
        if time.time() + 60 < saved["expires_at"] and saved["access_token"] != rejected:
            return saved["access_token"]
        try:
            result = _post("/token", {"grant_type": "refresh_token", "client_id": saved["client_id"],
                                      "refresh_token": saved["refresh_token"], "resource": RESOURCE}, form=True)
            _save_tokens(saved, result)
        except (OSError, ValueError, KeyError, RuntimeError) as err:
            raise RuntimeError(f"Linear 刷新令牌失败：{err}；{LOGIN_HINT}") from err
        return result["access_token"]


def _message(stream: BinaryIO, mime: str, request_id: int) -> dict:
    if mime.split(";")[0].strip().lower() == "text/event-stream":
        for line in stream:
            if line.startswith(b"data:") and line[5:].strip():
                msg = json.loads(line[5:])
                if msg.get("id") == request_id:
                    return msg
    else:
        msg = json.load(stream)
        if msg.get("id") == request_id:
            return msg
    raise RuntimeError(f"Linear MCP 响应缺少请求 {request_id}")


def _rpc(headers: dict, method: str, params: dict, request_id: int | None = None) -> dict:
    body = {"jsonrpc": "2.0", "method": method, "params": params}
    if request_id is not None:
        body["id"] = request_id
    req = urllib.request.Request(RESOURCE, data=json.dumps(body).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        if method == "initialize" and resp.headers.get("Mcp-Session-Id"):
            headers["Mcp-Session-Id"] = resp.headers["Mcp-Session-Id"]
        if request_id is None:
            return {}
        msg = _message(resp, resp.headers.get("Content-Type", ""), request_id)
    if "error" in msg:
        raise RuntimeError(str(msg["error"])[:300])
    result = msg["result"]
    if result.get("isError"):
        raise RuntimeError(str(result.get("content", result))[:300])
    return result


def call(tool: str, args: dict) -> object:
    token = access_token()
    for attempt in range(2):
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream"}
        try:
            init = _rpc(headers, "initialize", {"protocolVersion": VERSION, "capabilities": {},
                                                "clientInfo": {"name": "claude-autowork", "version": "1"}}, 1)
            headers["MCP-Protocol-Version"] = init.get("protocolVersion", VERSION)
            _rpc(headers, "notifications/initialized", {})
            result = _rpc(headers, "tools/call", {"name": tool, "arguments": args}, 2)
            break
        except urllib.error.HTTPError as err:
            if err.code != 401 or attempt:
                raise
            err.close()
            token = access_token(rejected=token)
    for item in result.get("content", []):
        if item.get("type") == "text":
            try:
                return json.loads(item["text"])
            except json.JSONDecodeError:
                return item["text"]
    raise RuntimeError("Linear MCP 工具响应缺少文本")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["login", "whoami"])
    try:
        if parser.parse_args().command == "login":
            login()
        else:
            print(json.dumps(call("whoami", {}), ensure_ascii=False, indent=2))
    except (OSError, RuntimeError, KeyError, ValueError) as exc:
        sys.exit(str(exc))
