import base64
import json
import os
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, Optional
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from .config import Config
from .pkce import code_challenge, random_string

LOGIN_TIMEOUT_SECONDS = 180
_EXPIRY_MARGIN_SECONDS = 60


class AuthError(Exception):
    pass


def jwt_expiry(token: str) -> Optional[int]:
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return int(json.loads(base64.urlsafe_b64decode(payload))["exp"])
    except (IndexError, KeyError, ValueError):
        return None


def is_expired(token: str, margin: int = _EXPIRY_MARGIN_SECONDS) -> bool:
    exp = jwt_expiry(token)
    return exp is None or exp - margin <= time.time()


class TokenStore:
    """Guarda os tokens do próprio dev no computador dele (~/.devwatch/tokens.json, só o dono lê)."""

    def __init__(self, path: Optional[Path] = None):
        home = Path(os.environ.get("DEVWATCH_HOME") or Path.home() / ".devwatch")
        self.path = path or home / "tokens.json"

    def load(self) -> Dict[str, str]:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def save(self, tokens: Dict[str, str]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(tokens), encoding="utf-8")
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass  # Windows: a permissão do perfil do usuário já protege a pasta

    def clear(self) -> None:
        try:
            self.path.unlink()
        except OSError:
            pass


def _make_callback_handler(result: Dict[str, Any], done: threading.Event):
    class CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            params = {key: values[0] for key, values in parse_qs(parsed.query).items()}
            result.update(params)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            ok = "code" in params and "error" not in params
            message = "Login concluído! Pode fechar esta aba e voltar para o Claude." if ok else "Não foi possível entrar. Volte ao Claude e tente de novo."
            self.wfile.write(f"<html><body style='font-family:sans-serif;text-align:center;margin-top:20vh'><h2>DevWatch</h2><p>{message}</p></body></html>".encode())
            done.set()

        def log_message(self, *args):  # silencioso: stdout é o canal do protocolo MCP
            pass

    return CallbackHandler


class Authenticator:
    """Entrega um ID token válido: cache → refresh token → login no navegador (code + PKCE, igual ao site)."""

    def __init__(
        self,
        config: Config,
        http: Optional[httpx.Client] = None,
        store: Optional[TokenStore] = None,
        open_browser: Callable[[str], Any] = webbrowser.open,
    ):
        self.config = config
        self.http = http or httpx.Client(timeout=30)
        self.store = store or TokenStore()
        self.open_browser = open_browser

    @property
    def _token_url(self) -> str:
        return f"https://{self.config.auth_domain}/oauth2/token"

    def get_id_token(self, force_refresh: bool = False) -> str:
        tokens = self.store.load()
        id_token = tokens.get("id_token")
        if id_token and not force_refresh and not is_expired(id_token):
            return id_token

        if tokens.get("refresh_token"):
            refreshed = self._refresh(tokens["refresh_token"])
            if refreshed:
                return refreshed

        return self._login()

    def logout(self) -> None:
        self.store.clear()

    def _post_token(self, data: Dict[str, str]) -> httpx.Response:
        return self.http.post(
            self._token_url,
            data={"client_id": self.config.client_id, **data},
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )

    def _refresh(self, refresh_token: str) -> Optional[str]:
        response = self._post_token({"grant_type": "refresh_token", "refresh_token": refresh_token})
        if response.status_code != 200:
            self.store.clear()  # refresh token expirado ou revogado: precisa logar de novo
            return None
        id_token = response.json()["id_token"]
        # o Cognito não devolve outro refresh token no refresh: mantém o atual
        self.store.save({"id_token": id_token, "refresh_token": refresh_token})
        return id_token

    def _login(self) -> str:
        verifier = random_string(48)
        state = random_string(16)
        query = urlencode({
            "response_type": "code",
            "client_id": self.config.client_id,
            "redirect_uri": self.config.redirect_uri,
            "scope": "openid email profile",
            "state": state,
            "code_challenge": code_challenge(verifier),
            "code_challenge_method": "S256",
        })

        result: Dict[str, Any] = {}
        done = threading.Event()
        try:
            server = HTTPServer(("127.0.0.1", self.config.callback_port), _make_callback_handler(result, done))
        except OSError as err:
            raise AuthError(
                f"Não consegui abrir a porta {self.config.callback_port} para receber o login "
                f"(já está em uso?). Defina DEVWATCH_CALLBACK_PORT com outra porta liberada no app client. ({err})"
            ) from err

        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            self.open_browser(f"https://{self.config.auth_domain}/oauth2/authorize?{query}")
            if not done.wait(LOGIN_TIMEOUT_SECONDS):
                raise AuthError("Tempo esgotado esperando o login no navegador. Tente novamente.")
        finally:
            server.shutdown()
            server.server_close()

        if result.get("error") or "code" not in result:
            raise AuthError("O login foi recusado ou cancelado.")
        if result.get("state") != state:
            raise AuthError("Resposta de login inválida (state diferente).")

        response = self._post_token({
            "grant_type": "authorization_code",
            "code": result["code"],
            "redirect_uri": self.config.redirect_uri,
            "code_verifier": verifier,
        })
        if response.status_code != 200:
            raise AuthError(f"O Cognito recusou a troca do código de login (HTTP {response.status_code}).")
        body = response.json()
        self.store.save({"id_token": body["id_token"], "refresh_token": body.get("refresh_token", "")})
        return body["id_token"]
