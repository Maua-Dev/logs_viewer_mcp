import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

# horário de Brasília (sem horário de verão desde 2019)
BRT = timezone(timedelta(hours=-3))
MAX_MESSAGE_CHARS = 500

_REPORT_REGEX = re.compile(
    r"Duration: (?P<duration>[\d.]+) ms.*?Billed Duration: (?P<billed>[\d.]+) ms.*?"
    r"Memory Size: (?P<size>\d+) MB.*?Max Memory Used: (?P<used>\d+) MB",
    re.S,
)


def format_time(timestamp_ms: int) -> str:
    return datetime.fromtimestamp(timestamp_ms / 1000, tz=BRT).strftime("%d/%m %H:%M:%S")


def shorten(message: str, limit: int = MAX_MESSAGE_CHARS) -> str:
    single_line = " ⏎ ".join(part.strip() for part in message.strip().splitlines() if part.strip())
    return single_line if len(single_line) <= limit else single_line[: limit - 1] + "…"


def format_projects(projects: List[Dict[str, Any]], environment: str) -> str:
    if not projects:
        return f"Nenhum projeto com Lambdas no ambiente {environment}."
    lines = [f"Projetos em {environment}:"]
    for project in projects:
        repos = ", ".join(f"{c['repo']} ({c['kind']})" for c in project["components"]) or "sem repositório mapeado"
        lines.append(f"- {project['project_id']} — {project['name']}: {project['lambdas_count']} Lambdas · {repos}")
    lines.append("\nPróximo passo: list_lambdas(project) para ver as Lambdas, ou get_logs(project) para ver os logs.")
    return "\n".join(lines)


def format_lambdas(lambdas: List[Dict[str, Any]], project_id: str, environment: str) -> str:
    lines = [f"Lambdas do projeto {project_id} em {environment} (cada uma é uma rota/módulo da API):"]
    for item in lambdas:
        repo = item.get("component_repo") or "sem repo"
        lines.append(f"- {item['module']}  [{repo}]")
    lines.append("\nPróximo passo: get_logs(project, lambda_name='<módulo>') para ver os logs de uma delas.")
    return "\n".join(lines)


def _event_line(event: Dict[str, Any], show_lambda: bool, names: Dict[str, str]) -> str:
    request = f" [{event['request_id'][:8]}]" if event.get("request_id") else ""
    where = f" {names.get(event.get('log_group_name') or '', '')}" if show_lambda else ""
    return f"{format_time(event['timestamp'])} {event['level']:<8}{where}{request} {shorten(event['message'])}"


def format_events(
    events: List[Dict[str, Any]],
    names: Dict[str, str],
    show_lambda: bool,
    truncated: bool,
    has_more: bool,
) -> str:
    if not events:
        return "Nenhum log encontrado com esses filtros. Tente aumentar o período (minutes) ou tirar o filtro de nível/texto."

    ordered = sorted(events, key=lambda event: event["timestamp"])
    lines = [_event_line(event, show_lambda, names) for event in ordered]
    errors = sum(1 for event in ordered if event["level"] == "ERROR")

    footer = [f"\n{len(ordered)} linhas (horário de Brasília), {errors} de erro."]
    if has_more:
        footer.append("Há mais logs no período: reduza o período ou use filtros para chegar no que importa.")
    if truncated:
        footer.append("Resultado cortado (muitas Lambdas): escolha uma Lambda com lambda_name.")
    if errors:
        footer.append("Dica: copie o código entre [colchetes] de uma linha de erro e use trace_request para ver a invocação inteira.")
    return "\n".join(lines + footer)


def summarize_report(events: List[Dict[str, Any]]) -> Optional[str]:
    for event in events:
        match = _REPORT_REGEX.search(event["message"])
        if event["message"].startswith("REPORT") and match:
            return (
                f"duração {float(match['duration']):.0f} ms (cobrado {float(match['billed']):.0f} ms), "
                f"memória {match['used']} MB de {match['size']} MB"
            )
    return None


def format_trace(events: List[Dict[str, Any]], request_id: str, names: Dict[str, str]) -> str:
    if not events:
        return (
            f"Não encontrei logs do request id {request_id} nesse período. "
            "Confirme o id, o ambiente e o projeto, ou aumente o período (minutes)."
        )
    ordered = sorted(events, key=lambda event: event["timestamp"])
    errors = [event for event in ordered if event["level"] == "ERROR"]
    timed_out = any("Task timed out" in event["message"] for event in ordered)
    lambda_name = names.get(ordered[0].get("log_group_name") or "", "?")

    lines = [f"Invocação {request_id} da Lambda {lambda_name}:", ""]
    lines += [f"{format_time(event['timestamp'])} {event['level']:<8} {shorten(event['message'], 800)}" for event in ordered]
    lines.append("")

    if errors:
        lines.append(f"Resultado: FALHOU — {len(errors)} linha(s) de erro. Primeiro erro: {shorten(errors[0]['message'], 300)}")
    elif timed_out:
        lines.append("Resultado: FALHOU — a Lambda estourou o tempo limite (timeout).")
    else:
        lines.append("Resultado: sem linhas de erro nessa invocação.")
    report = summarize_report(ordered)
    if report:
        lines.append(f"Recursos: {report}.")
    lines.append(f"Onde olhar no código: o módulo '{lambda_name}' (pasta src/modules/{lambda_name} do repositório do projeto).")
    return "\n".join(lines)
