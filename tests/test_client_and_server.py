import httpx

from devwatch_mcp import server
from devwatch_mcp.client import ApiError, DevWatchClient


class FakeAuth:
    def __init__(self):
        self.calls = []

    def get_id_token(self, force_refresh=False):
        self.calls.append(force_refresh)
        return "fresh" if force_refresh else "stale"


def _client(config, handler, auth=None):
    return DevWatchClient(config, auth or FakeAuth(), http=httpx.Client(transport=httpx.MockTransport(handler)))


class Test_DevWatchClient:
    def test_sends_id_token_and_drops_empty_params(self, config):
        seen = {}

        def handler(request):
            seen["auth"] = request.headers["Authorization"]
            seen["url"] = str(request.url)
            return httpx.Response(200, json={"ok": True})

        assert _client(config, handler).get("/logs", {"level": "", "limit": 5, "filter": None}) == {"ok": True}
        assert seen["auth"] == "stale" and seen["url"] == "https://api.test/logs?limit=5"

    def test_retries_once_with_a_fresh_token_on_401(self, config):
        auth = FakeAuth()

        def handler(request):
            return httpx.Response(200, json={"ok": 1}) if request.headers["Authorization"] == "fresh" else httpx.Response(401)

        assert _client(config, handler, auth).get("logs") == {"ok": 1}
        assert auth.calls == [False, True]

    def test_friendly_errors(self, config):
        for status, text in ((403, "recusou o seu login"), (404, "Não encontrei"), (400, "filtro está inválido"), (500, "HTTP 500")):
            client = _client(config, lambda request, s=status: httpx.Response(s, json="x"))
            try:
                client.get("logs")
                raise AssertionError("deveria falhar")
            except ApiError as err:
                assert text in str(err)


class Test_ServerTools:
    def test_missing_config_becomes_a_readable_message(self, monkeypatch):
        for name in ("DEVWATCH_API_URL", "DEVWATCH_AUTH_DOMAIN", "DEVWATCH_CLIENT_ID"):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setattr(server, "_service", None)

        text = server.list_projects("PRD")

        assert text.startswith("⚠️") and "DEVWATCH_API_URL" in text

    def test_tools_and_prompt_are_registered(self):
        import asyncio

        names = {tool.name for tool in asyncio.run(server.mcp.list_tools())}

        assert names == {"list_projects", "list_lambdas", "get_logs", "trace_request"}
        assert "trace_request" in server.entender_erro("reservation")
