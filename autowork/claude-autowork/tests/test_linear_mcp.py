"""用内存响应验证 OAuth 续期、握手和两种 MCP 响应。"""
from __future__ import annotations

import io
import json
import stat
import time
import urllib.error
import urllib.parse
import urllib.request
from email.message import Message
from unittest.mock import Mock

import pytest

from common import linear_mcp as mcp


class Response(io.BytesIO):
    def __init__(self, body: str, mime: str = "application/json", session: str = "") -> None:
        super().__init__(body.encode())
        self.headers = Message()
        self.headers["Content-Type"] = mime
        if session:
            self.headers["Mcp-Session-Id"] = session


def credentials(seconds: int) -> None:
    mcp.TOKEN_FILE.write_text(json.dumps({
        "client_id": "client", "access_token": "old-access", "refresh_token": "old-refresh",
        "redirect_uri": mcp.REDIRECT, "expires_at": time.time() + seconds,
    }))


def rotated() -> Response:
    return Response(json.dumps({"access_token": "new-access", "refresh_token": "new-refresh", "expires_in": 3600}))


@pytest.mark.parametrize("sse, text, expected", [(False, '{"ok": true}', {"ok": True}), (True, "原文", "原文")])
def test_handshake(monkeypatch: pytest.MonkeyPatch, sse: bool, text: str, expected: object) -> None:
    credentials(3600)
    result = json.dumps({"jsonrpc": "2.0", "id": 2, "result": {"content": [{"type": "text", "text": text}]}})
    reply = Response('data: {"id":3}\n\nevent: message\ndata: ' + result + '\n\n', "text/event-stream") if sse else Response(result)
    post = Mock(side_effect=[Response('{"id":1,"result":{}}', session="sid"), Response(""), reply])
    monkeypatch.setattr(urllib.request, "urlopen", post)
    assert mcp.call("get_issue", {"id": "ENG-1"}) == expected
    requests = [call.args[0] for call in post.call_args_list]
    bodies = [json.loads(req.data) for req in requests]
    assert [body["method"] for body in bodies] == ["initialize", "notifications/initialized", "tools/call"]
    assert bodies[0]["params"]["protocolVersion"] == "2025-06-18"
    assert "id" not in bodies[1]
    assert bodies[2]["params"] == {"name": "get_issue", "arguments": {"id": "ENG-1"}}
    assert all(req.get_header("Authorization") == "Bearer old-access" for req in requests)
    assert all(req.get_header("Mcp-session-id") == "sid" for req in requests[1:])
    assert all(call.kwargs["timeout"] == 30 for call in post.call_args_list)


def test_refresh_rotation(monkeypatch: pytest.MonkeyPatch) -> None:
    credentials(30)
    post = Mock(return_value=rotated())
    monkeypatch.setattr(urllib.request, "urlopen", post)
    assert mcp.access_token() == mcp.access_token() == "new-access"
    post.assert_called_once()
    req = post.call_args.args[0]
    assert req.full_url.endswith("/token")
    assert urllib.parse.parse_qs(req.data.decode()) == {"grant_type": ["refresh_token"], "client_id": ["client"],
                                                      "resource": [mcp.RESOURCE], "refresh_token": ["old-refresh"]}
    saved = json.loads(mcp.TOKEN_FILE.read_text())
    assert saved["refresh_token"] == "new-refresh" and saved["expires_at"] > time.time() + 60
    assert stat.S_IMODE(mcp.TOKEN_FILE.stat().st_mode) == 0o600


@pytest.mark.parametrize("again", [False, True])
def test_unauthorized_restarts_handshake_once(monkeypatch: pytest.MonkeyPatch, again: bool) -> None:
    credentials(3600)

    def unauthorized() -> urllib.error.HTTPError:
        return urllib.error.HTTPError(mcp.RESOURCE, 401, "Unauthorized", Message(), None)

    last = unauthorized() if again else Response('{"id":2,"result":{"content":[{"type":"text","text":"ok"}]}}')
    post = Mock(side_effect=[Response('{"id":1,"result":{}}'), Response(""), unauthorized(), rotated(),
                             Response('{"id":1,"result":{}}'), Response(""), last])
    monkeypatch.setattr(urllib.request, "urlopen", post)
    if again:
        with pytest.raises(urllib.error.HTTPError, match="401"):
            mcp.call("whoami", {})
    else:
        assert mcp.call("whoami", {}) == "ok"
    assert post.call_count == 7
    assert all(c.args[0].get_header("Authorization") == "Bearer new-access" for c in post.call_args_list[4:])


def test_missing_credentials() -> None:
    with pytest.raises(RuntimeError, match="python3 common/linear_mcp.py login"):
        mcp.access_token()


@pytest.mark.parametrize("message", [{"error": {"message": "工具不存在"}}, {"result": {"isError": True, "content": [
    {"type": "text", "text": "工具不存在"}]}}])
def test_rpc_and_tool_errors(monkeypatch: pytest.MonkeyPatch, message: dict) -> None:
    credentials(3600)
    post = Mock(side_effect=[Response('{"id":1,"result":{}}'), Response(""), Response(json.dumps({"id": 2, **message}))])
    monkeypatch.setattr(urllib.request, "urlopen", post)
    with pytest.raises(RuntimeError, match="工具不存在"):
        mcp.call("whoami", {})
