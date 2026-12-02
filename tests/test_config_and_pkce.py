import pytest

from devwatch_mcp.config import ConfigError, load_config
from devwatch_mcp.pkce import code_challenge, random_string


class Test_Config:
    def test_load(self):
        config = load_config({
            "DEVWATCH_API_URL": "https://api.test/prod",
            "DEVWATCH_AUTH_DOMAIN": "https://auth.test/",
            "DEVWATCH_CLIENT_ID": "abc",
            "DEVWATCH_CALLBACK_PORT": "9000",
        })

        assert config.api_url == "https://api.test/prod/"
        assert config.auth_domain == "auth.test"
        assert config.redirect_uri == "http://localhost:9000/callback"

    def test_missing_variables_are_listed(self):
        with pytest.raises(ConfigError) as err:
            load_config({"DEVWATCH_API_URL": "x"})

        assert "DEVWATCH_AUTH_DOMAIN" in str(err.value) and "DEVWATCH_CLIENT_ID" in str(err.value)
        assert "DEVWATCH_API_URL" not in str(err.value)


class Test_Pkce:
    def test_rfc7636_example(self):
        assert code_challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk") == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"

    def test_random_strings_are_url_safe_and_differ(self):
        first = random_string(48)
        assert first.replace("-", "").replace("_", "").isalnum() and first != random_string(48)
