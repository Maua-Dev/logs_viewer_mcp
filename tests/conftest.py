import time

import pytest

from devwatch_mcp.config import Config


def make_jwt(exp_offset_seconds: int, extra: str = "") -> str:
    import base64
    import json

    payload = base64.urlsafe_b64encode(json.dumps({"exp": int(time.time()) + exp_offset_seconds, "x": extra}).encode()).rstrip(b"=").decode()
    return f"aaa.{payload}.bbb"


@pytest.fixture
def config():
    return Config(api_url="https://api.test/", auth_domain="auth.test", client_id="client123", callback_port=0)
