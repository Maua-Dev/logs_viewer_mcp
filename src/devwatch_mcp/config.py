import os
from dataclasses import dataclass
from typing import Mapping, Optional


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    api_url: str  # base da logs_viewer_api, termina com "/"
    auth_domain: str  # domínio do Hosted UI do Cognito, sem https://
    client_id: str  # app client (SPA, sem secret) do user pool
    callback_port: int = 8765  # o redirect http://localhost:<porta>/callback precisa estar no app client

    @property
    def redirect_uri(self) -> str:
        return f"http://localhost:{self.callback_port}/callback"


_REQUIRED = {
    "DEVWATCH_API_URL": "URL da API de logs (a mesma usada pelo site DevWatch)",
    "DEVWATCH_AUTH_DOMAIN": "domínio do login do Cognito, sem https:// (ex: auth.devmaua.com)",
    "DEVWATCH_CLIENT_ID": "id do app client do Cognito usado pelo DevWatch",
}


def load_config(env: Optional[Mapping[str, str]] = None) -> Config:
    """Lê a configuração das variáveis de ambiente: nenhuma URL fica no código."""
    env = os.environ if env is None else env
    missing = [name for name in _REQUIRED if not (env.get(name) or "").strip()]
    if missing:
        details = "\n".join(f"  - {name}: {_REQUIRED[name]}" for name in missing)
        raise ConfigError(f"Faltam variáveis de ambiente do DevWatch MCP:\n{details}")

    api_url = env["DEVWATCH_API_URL"].strip()
    return Config(
        api_url=api_url if api_url.endswith("/") else api_url + "/",
        auth_domain=env["DEVWATCH_AUTH_DOMAIN"].strip().removeprefix("https://").rstrip("/"),
        client_id=env["DEVWATCH_CLIENT_ID"].strip(),
        callback_port=int(env.get("DEVWATCH_CALLBACK_PORT") or 8765),
    )
