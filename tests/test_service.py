import time

import pytest

from devwatch_mcp.client import ApiError
from devwatch_mcp.service import LogsService

REQ = "6f1d6c0e-1b7a-4c53-9a58-2d8f1a0e9b11"
GROUP_A = "/aws/lambda/create_booking-ReservationStackApi-prod"
GROUP_B = "/aws/lambda/get_all_bookings-ReservationStackApi-prod"
NOW_MS = int(time.time() * 1000)


def _event(offset, level, message, group=GROUP_A, request=REQ):
    return {"event_id": str(offset), "timestamp": NOW_MS - offset, "message": message, "log_stream_name": "s",
            "level": level, "request_id": request, "log_group_name": group}


class FakeClient:
    def __init__(self):
        self.calls = []
        self.events = [
            _event(300, "PLATFORM", f"START RequestId: {REQ} Version: $LATEST"),
            _event(200, "ERROR", f"[ERROR]\t{REQ}\tCourt not found"),
            _event(100, "PLATFORM", f"END RequestId: {REQ}"),
            _event(50, "PLATFORM", f"REPORT RequestId: {REQ}\tDuration: 12.50 ms\tBilled Duration: 13 ms\tMemory Size: 512 MB\tMax Memory Used: 80 MB"),
        ]
        self.next_token = None
        self.truncated = False

    def get(self, path, params=None):
        self.calls.append((path, params))
        if path == "projects":
            return {"projects": [{"project_id": "reservation", "name": "Reservation", "lambdas_count": 2,
                                  "components": [{"repo": "reservation_api", "kind": "back"}]}]}
        if path == "projects/reservation/lambdas":
            return {"lambdas": [
                {"log_group_name": GROUP_A, "module": "create_booking", "component_repo": "reservation_api"},
                {"log_group_name": GROUP_B, "module": "get_all_bookings", "component_repo": "reservation_api"},
            ]}
        if path == "logs":
            return {"events": self.events, "next_token": self.next_token, "truncated": self.truncated}
        raise AssertionError(path)


@pytest.fixture
def client():
    return FakeClient()


@pytest.fixture
def service(client):
    return LogsService(client)


class Test_LogsService:
    def test_list_projects_and_lambdas_are_didactic(self, service):
        projects = service.list_projects("prd")
        lambdas = service.list_lambdas("Reservation", "PRD")

        assert "reservation — Reservation: 2 Lambdas" in projects and "Próximo passo" in projects
        assert "create_booking  [reservation_api]" in lambdas

    def test_project_resolves_by_name_or_partial(self, service):
        assert service.resolve_project("RESERVATION", "PRD") == "reservation"
        assert service.resolve_project("reserv", "PRD") == "reservation"

    def test_unknown_project_lists_options(self, service):
        with pytest.raises(ApiError, match="Projetos disponíveis: reservation"):
            service.resolve_project("nope", "PRD")

    def test_invalid_environment(self, service):
        with pytest.raises(ApiError, match="DEV, HML ou PRD"):
            service.list_projects("QA")

    def test_get_logs_for_one_lambda_uses_its_log_group(self, service, client):
        text = service.get_logs("reservation", lambda_name="create_booking", level="error", search="Court", limit=500)

        path, params = client.calls[-1]
        assert path == "logs"
        assert params["log_group_name"] == GROUP_A and "project_id" not in params
        assert params["level"] == "ERROR" and params["filter"] == "Court" and params["limit"] == 100  # limite máximo
        assert params["environment"] == "PRD" and params["start_time"].endswith("Z")
        assert "ERROR" in text and "Court not found" in text and "trace_request" in text

    def test_get_logs_whole_project_shows_lambda_names(self, service, client):
        text = service.get_logs("reservation")

        assert client.calls[-1][1]["project_id"] == "reservation" and "log_group_name" not in client.calls[-1][1]
        assert "create_booking" in text

    def test_lambda_partial_name_and_ambiguity(self, service):
        assert service.resolve_lambda("create", "reservation", "PRD")["module"] == "create_booking"
        with pytest.raises(ApiError, match="Opções: create_booking, get_all_bookings"):
            service.resolve_lambda("zzz", "reservation", "PRD")
        with pytest.raises(ApiError, match="mais de uma Lambda"):
            service.resolve_lambda("book", "reservation", "PRD")

    def test_empty_result_gives_a_hint(self, service, client):
        client.events = []

        assert "aumentar o período" in service.get_logs("reservation")

    def test_has_more_and_truncated_warnings(self, service, client):
        client.next_token, client.truncated = "abc", True
        text = service.get_logs("reservation")

        assert "Há mais logs" in text and "cortado" in text

    def test_trace_request_explains_the_failure(self, service, client):
        text = service.trace_request(REQ, "reservation")

        assert client.calls[-2][1]["filter"] == REQ
        assert "FALHOU" in text and "Court not found" in text
        assert "duração 12 ms" in text and "memória 80 MB de 512 MB" in text
        assert "src/modules/create_booking" in text

    def test_trace_request_without_logs(self, service, client):
        client.events = []

        assert "Não encontrei logs" in service.trace_request(REQ, "reservation")

    def test_trace_request_detects_timeout(self, service, client):
        client.events = [_event(10, "ERROR".replace("ERROR", "INFO"), "Task timed out after 60.00 seconds")]

        assert "timeout" in service.trace_request(REQ, "reservation")
