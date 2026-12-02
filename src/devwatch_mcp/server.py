from mcp.server.fastmcp import FastMCP

from .auth import Authenticator
from .client import ApiError, DevWatchClient
from .auth import AuthError
from .config import ConfigError, load_config
from .service import LogsService

mcp = FastMCP(
    "devwatch",
    instructions=(
        "Ferramentas do DevWatch para ler os logs (CloudWatch) das aplicações da Dev. Community. "
        "Comece por list_projects, depois list_lambdas/get_logs; para entender uma falha, use trace_request. "
        "Ao explicar um erro, seja didático: diga o que aconteceu, em qual módulo/arquivo olhar e como confirmar."
    ),
)

_service: LogsService | None = None


def _get_service() -> LogsService:
    global _service
    if _service is None:
        config = load_config()
        _service = LogsService(DevWatchClient(config, Authenticator(config)))
    return _service


def _run(action):
    """Erros esperados viram mensagem clara (em vez de stack trace) para o dev e para o modelo."""
    try:
        return action(_get_service())
    except (ApiError, AuthError, ConfigError) as err:
        return f"⚠️ {err}"


@mcp.tool()
def list_projects(environment: str = "PRD") -> str:
    """Lista os projetos (aplicações) que têm Lambdas no ambiente. environment: DEV, HML ou PRD."""
    return _run(lambda service: service.list_projects(environment))


@mcp.tool()
def list_lambdas(project: str, environment: str = "PRD") -> str:
    """Lista as Lambdas (rotas/módulos) de um projeto. project aceita o id ou o nome (ex: 'reservation')."""
    return _run(lambda service: service.list_lambdas(project, environment))


@mcp.tool()
def get_logs(
    project: str,
    lambda_name: str = "",
    environment: str = "PRD",
    minutes: int = 60,
    level: str = "",
    search: str = "",
    limit: int = 50,
) -> str:
    """
    Busca logs recentes. Sem lambda_name mistura todas as Lambdas do projeto.
    minutes: janela para trás (padrão 60). level: ERROR, WARNING, INFO, DEBUG ou PLATFORM (vazio = todos).
    search: texto literal ou request id. limit: até 100 linhas.
    Para achar falhas: level='ERROR'.
    """
    return _run(lambda service: service.get_logs(project, lambda_name, environment, minutes, level, search, limit))


@mcp.tool()
def trace_request(request_id: str, project: str, environment: str = "PRD", minutes: int = 180) -> str:
    """Mostra a invocação inteira de uma Lambda (início, erros, fim, duração e memória) a partir do request id."""
    return _run(lambda service: service.trace_request(request_id, project, environment, minutes))


@mcp.prompt()
def entender_erro(project: str, environment: str = "PRD") -> str:
    """Guia o modelo a investigar e explicar, de forma didática, o que está dando erro num projeto."""
    return (
        f"Quero entender o que está dando erro no projeto '{project}' em {environment}.\n"
        "1. Use get_logs com level='ERROR' (últimos 60 minutos) para achar os erros.\n"
        "2. Pegue o request id de um deles e use trace_request para ver a invocação inteira.\n"
        "3. Explique para um estudante, em linguagem simples: o que aconteceu, em qual Lambda/módulo "
        "(pasta src/modules/<módulo>) olhar, a causa mais provável e como confirmar (qual log ou teste conferir).\n"
        "4. Se faltar informação, diga o que mais precisa ser olhado em vez de chutar."
    )


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
