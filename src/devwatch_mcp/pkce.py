import base64
import hashlib
import secrets


def random_string(byte_length: int = 32) -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(byte_length)).rstrip(b"=").decode()


def code_challenge(verifier: str) -> str:
    """BASE64URL(SHA256(verifier)) — RFC 7636, método S256."""
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
