# logs_viewer_mcp 🔎🤖

MCP do **DevWatch**: deixa o Claude (ou outro cliente MCP) ler os logs das aplicações da Dev. Community e **explicar, de forma didática, onde está o erro**.

Ele só consome a [`logs_viewer_api`](https://github.com/Maua-Dev/logs_viewer_api) e usa o **mesmo login Cognito do site** (os usuários do pool da entidade). Cada dev entra com a própria conta; nada é compartilhado.

## O que o Claude consegue fazer

| Ferramenta | Para que serve |
|---|---|
| `list_projects(environment)` | Projetos com Lambdas no ambiente (`DEV`, `HML` ou `PRD`, padrão `PRD`) |
| `list_lambdas(project, environment)` | As Lambdas (rotas/módulos) de um projeto |
| `get_logs(project, lambda_name, environment, minutes, level, search, limit)` | Logs recentes, com filtros. `level='ERROR'` acha falhas |
| `trace_request(request_id, project, environment)` | A invocação inteira de uma Lambda: início, erros, fim, duração e memória |
| prompt `entender_erro(project)` | Roteiro para investigar e explicar um erro como se fosse para um estudante |

Os nomes são amigáveis: `project` aceita `reservation` ou `Reservation`, e `lambda_name` aceita parte do nome (`create`). Quando há dúvida, a resposta lista as opções. Os horários saem em horário de Brasília.

Exemplo de conversa: *"Tem algum erro no Reservation em PRD na última hora? Me explica como se eu fosse iniciante."*

## Instalação

Precisa de Python 3.11+.

```bash
git clone https://github.com/Maua-Dev/logs_viewer_mcp.git
cd logs_viewer_mcp
pip install .
```

### Configuração

Nenhuma URL fica no código: tudo vem de variáveis de ambiente.

| Variável | O que é |
|---|---|
| `DEVWATCH_API_URL` | URL da API de logs (a mesma que o site DevWatch usa) |
| `DEVWATCH_AUTH_DOMAIN` | Domínio do login do Cognito, sem `https://` (ex: `auth.devmaua.com`) |
| `DEVWATCH_CLIENT_ID` | Id do app client do Cognito do DevWatch |
| `DEVWATCH_CALLBACK_PORT` | (opcional) Porta local do login. Padrão `8765` |

No **Claude Code**:

```bash
claude mcp add devwatch \
  -e DEVWATCH_API_URL=<url da api> \
  -e DEVWATCH_AUTH_DOMAIN=auth.devmaua.com \
  -e DEVWATCH_CLIENT_ID=<client id> \
  -- devwatch-mcp
```

No **Claude Desktop** (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "devwatch": {
      "command": "devwatch-mcp",
      "env": {
        "DEVWATCH_API_URL": "<url da api>",
        "DEVWATCH_AUTH_DOMAIN": "auth.devmaua.com",
        "DEVWATCH_CLIENT_ID": "<client id>"
      }
    }
  }
}
```

## Login

Na primeira pergunta sobre logs o navegador abre o login do Cognito (code + PKCE, igual ao site). Depois do login os tokens ficam em `~/.devwatch/tokens.json` (só no seu computador) e são renovados sozinhos. Para sair, apague essa pasta.

O login volta para `http://localhost:8765/callback`, então esse endereço precisa estar na lista de callbacks do app client (`LOGS_VIEWER_COGNITO_CALLBACK_URLS` na `logs_viewer_api`).

## Desenvolvimento

```bash
pip install -r requirements-dev.txt
pytest
```

Estrutura: `auth.py` (login e tokens), `client.py` (chamadas à API), `service.py` (nomes amigáveis e regras), `formatting.py` (texto didático) e `server.py` (as ferramentas MCP).

> Os logs podem conter dados de usuários. Eles passam a fazer parte da conversa com o modelo: não cole logs em lugares públicos.
