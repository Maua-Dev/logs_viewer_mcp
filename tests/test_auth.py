import socket
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from devwatch_mcp.auth import Authenticator, AuthError, TokenStore, is_expired
from devwatch_mcp.config import Config
from tests.conftest import make_jwt


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _auth(config, handler, tmp_path, open_browser=lambda url: None):
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return Authenticator(config, http=http, store=TokenStore(tmp_path / "tokens.json"), open_browser=open_browser)


class Test_Authenticator:
    def test_is_expired(self):
        assert is_expired(make_jwt(-10)) and is_expired("not-a-jwt")
        assert not is_expired(make_jwt(3600))
        assert is_expired(make_jwt(30))  # dentro da margem de 60s

    def test_valid_cached_token_is_used_without_network(self, config, tmp_path):
        auth = _auth(config, lambda request: pytest.fail("não deveria chamar a rede"), tmp_path)
        token = make_jwt(3600)
        auth.store.save({"id_token": token, "refresh_token": "r"})

        assert auth.get_id_token() == token

    def test_expired_token_is_refreshed_and_keeps_refresh_token(self, config, tmp_path):
        new_token = make_jwt(3600, "new")
        seen = {}

        def handler(request):
            seen.update(parse_qs(request.content.decode()))
            return httpx.Response(200, json={"id_token": new_token})

        auth = _auth(config, handler, tmp_path)
        auth.store.save({"id_token": make_jwt(-5), "refresh_token": "refresh-1"})

        assert auth.get_id_token() == new_token
        assert seen["grant_type"] == ["refresh_token"] and seen["refresh_token"] == ["refresh-1"]
        assert auth.store.load() == {"id_token": new_token, "refresh_token": "refresh-1"}

    def test_login_flow_with_pkce_and_loopback(self, tmp_path):
        config = Config(api_url="https://api.test/", auth_domain="auth.test", client_id="client123", callback_port=_free_port())
        issued = make_jwt(3600, "login")
        token_request = {}

        def handler(request):
            token_request.update(parse_qs(request.content.decode()))
            return httpx.Response(200, json={"id_token": issued, "refresh_token": "refresh-new"})

        def fake_browser(url):
            query = parse_qs(urlparse(url).query)
            assert urlparse(url).netloc == "auth.test" and query["code_challenge_method"] == ["S256"]
            assert query["redirect_uri"] == [config.redirect_uri] and query["client_id"] == ["client123"]
            # o "navegador" volta para o callback local com o code e o state recebidos
            httpx.get(f"{config.redirect_uri}?code=the-code&state={query['state'][0]}")

        auth = _auth(config, handler, tmp_path, open_browser=fake_browser)

        assert auth.get_id_token() == issued
        assert token_request["grant_type"] == ["authorization_code"] and token_request["code"] == ["the-code"]
        assert "code_verifier" in token_request
        assert auth.store.load()["refresh_token"] == "refresh-new"

    def test_login_rejects_wrong_state(self, tmp_path):
        config = Config(api_url="https://api.test/", auth_domain="auth.test", client_id="c", callback_port=_free_port())
        auth = _auth(config, lambda r: httpx.Response(200, json={}), tmp_path,
                     open_browser=lambda url: httpx.get(f"{config.redirect_uri}?code=x&state=forged"))

        with pytest.raises(AuthError, match="state"):
            auth.get_id_token()

    def test_login_cancelled(self, tmp_path):
        config = Config(api_url="https://api.test/", auth_domain="auth.test", client_id="c", callback_port=_free_port())
        auth = _auth(config, lambda r: httpx.Response(200, json={}), tmp_path,
                     open_browser=lambda url: httpx.get(f"{config.redirect_uri}?error=access_denied"))

        with pytest.raises(AuthError, match="recusado"):
            auth.get_id_token()

    def test_failed_refresh_clears_tokens_and_falls_back_to_login(self, tmp_path):
        config = Config(api_url="https://api.test/", auth_domain="auth.test", client_id="c", callback_port=_free_port())
        issued = make_jwt(3600, "fallback")

        def handler(request):
            if b"refresh_token" in request.content:
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"id_token": issued, "refresh_token": "r2"})

        def browser(url):
            state = parse_qs(urlparse(url).query)["state"][0]
            httpx.get(f"{config.redirect_uri}?code=c&state={state}")

        auth = _auth(config, handler, tmp_path, open_browser=browser)
        auth.store.save({"id_token": make_jwt(-5), "refresh_token": "revoked"})

        assert auth.get_id_token() == issued
