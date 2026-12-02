from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from .client import ApiError, DevWatchClient
from .formatting import format_events, format_lambdas, format_projects, format_trace

ENVIRONMENTS = ("DEV", "HML", "PRD")
MAX_LIMIT = 100


def normalize_environment(value: str) -> str:
    environment = (value or "PRD").strip().upper()
    if environment not in ENVIRONMENTS:
        raise ApiError(f"Ambiente inválido: '{value}'. Use DEV, HML ou PRD.")
    return environment


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _window(minutes: int) -> Tuple[str, str]:
    minutes = max(1, min(int(minutes), 7 * 24 * 60))
    now = datetime.now(timezone.utc)
    return _iso(now - timedelta(minutes=minutes)), _iso(now)


class LogsService:
    """Regras do MCP em cima da API: aceita nomes amigáveis e devolve texto didático."""

    def __init__(self, client: DevWatchClient):
        self.client = client

    # ---------- resolução de nomes ----------

    def _projects(self, environment: str) -> List[Dict[str, Any]]:
        return self.client.get("projects", {"environment": environment})["projects"]

    def resolve_project(self, project: str, environment: str) -> str:
        wanted = (project or "").strip().lower()
        projects = self._projects(environment)
        for item in projects:
            if wanted in (item["project_id"].lower(), item["name"].lower()):
                return item["project_id"]
        partial = [item for item in projects if wanted and (wanted in item["project_id"].lower() or wanted in item["name"].lower())]
        if len(partial) == 1:
            return partial[0]["project_id"]
        options = ", ".join(item["project_id"] for item in (partial or projects))
        raise ApiError(f"Não achei o projeto '{project}' em {environment}. Projetos disponíveis: {options}.")

    def _lambdas(self, project_id: str, environment: str) -> List[Dict[str, Any]]:
        return self.client.get(f"projects/{project_id}/lambdas", {"environment": environment})["lambdas"]

    def resolve_lambda(self, lambda_name: str, project_id: str, environment: str) -> Dict[str, Any]:
        lambdas = self._lambdas(project_id, environment)
        wanted = lambda_name.strip().lower()
        exact = [item for item in lambdas if item["module"].lower() == wanted]
        if len(exact) == 1:
            return exact[0]
        candidates = exact or [item for item in lambdas if wanted in item["module"].lower()]
        if len(candidates) == 1:
            return candidates[0]
        options = ", ".join(sorted({item["module"] for item in (candidates or lambdas)}))
        reason = "mais de uma Lambda combina com" if candidates else "não achei a Lambda"
        raise ApiError(f"{reason} '{lambda_name}' no projeto {project_id}. Opções: {options}.")

    # ---------- ferramentas ----------

    def list_projects(self, environment: str = "PRD") -> str:
        environment = normalize_environment(environment)
        return format_projects(self._projects(environment), environment)

    def list_lambdas(self, project: str, environment: str = "PRD") -> str:
        environment = normalize_environment(environment)
        project_id = self.resolve_project(project, environment)
        return format_lambdas(self._lambdas(project_id, environment), project_id, environment)

    def get_logs(
        self,
        project: str,
        lambda_name: str = "",
        environment: str = "PRD",
        minutes: int = 60,
        level: str = "",
        search: str = "",
        limit: int = 50,
    ) -> str:
        environment = normalize_environment(environment)
        project_id = self.resolve_project(project, environment)
        start, end = _window(minutes)
        params: Dict[str, Any] = {
            "environment": environment,
            "start_time": start,
            "end_time": end,
            "filter": search,
            "level": level.upper() if level else "",
            "limit": max(1, min(int(limit), MAX_LIMIT)),
        }

        names = {item["log_group_name"]: item["module"] for item in self._lambdas(project_id, environment)}
        if lambda_name:
            target = self.resolve_lambda(lambda_name, project_id, environment)
            params["log_group_name"] = target["log_group_name"]
        else:
            params["project_id"] = project_id

        body = self.client.get("logs", params)
        return format_events(
            body["events"], names, show_lambda=not lambda_name, truncated=body.get("truncated", False), has_more=bool(body.get("next_token"))
        )

    def trace_request(self, request_id: str, project: str, environment: str = "PRD", minutes: int = 180) -> str:
        environment = normalize_environment(environment)
        project_id = self.resolve_project(project, environment)
        start, end = _window(minutes)
        body = self.client.get("logs", {
            "environment": environment,
            "project_id": project_id,
            "start_time": start,
            "end_time": end,
            "filter": request_id.strip(),
            "limit": MAX_LIMIT,
        })
        names = {item["log_group_name"]: item["module"] for item in self._lambdas(project_id, environment)}
        return format_trace(body["events"], request_id.strip(), names)
