from typing import Any, Dict, Optional

import httpx

from .auth import Authenticator, AuthError
from .config import Config


class ApiError(Exception):
    """Erro da API de logs já com uma explicação em português para o dev."""


class DevWatchClient:
    def __init__(self, config: Config, auth: Authenticator, http: Optional[httpx.Client] = None):
        self.config = config
        self.auth = auth
        self.http = http or httpx.Client(timeout=60)

    def get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        clean = {key: value for key, value in (params or {}).items() if value not in (None, "")}
        url = self.config.api_url + path.lstrip("/")

        response = self.http.get(url, params=clean, headers={"Authorization": self.auth.get_id_token()})
        if response.status_code == 401:
            # token recusado: renova (ou refaz o login) e tenta uma vez
            response = self.http.get(url, params=clean, headers={"Authorization": self.auth.get_id_token(force_refresh=True)})

        if response.status_code == 200:
            return response.json()
        raise ApiError(self._explain(response))

    @staticmethod
    def _explain(response: httpx.Response) -> str:
        try:
            detail = response.json()
        except ValueError:
            detail = response.text
        status = response.status_code
        if status in (401, 403):
            return "A API recusou o seu login. Peça para um dev rodar de novo o login do DevWatch (a sessão pode ter expirado)."
        if status == 404:
            return f"Não encontrei isso na API: {detail}. Confira o ambiente, o projeto e o nome da Lambda."
        if status == 400:
            return f"Algum filtro está inválido: {detail}."
        return f"A API de logs falhou (HTTP {status}): {detail}"


__all__ = ["DevWatchClient", "ApiError", "AuthError"]
