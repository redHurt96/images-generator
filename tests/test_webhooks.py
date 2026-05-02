import hashlib
import hmac

from app.services.webhooks import _backoff_seconds, sign


def test_sign_matches_hmac_sha256() -> None:
    secret = "topsecret"
    body = b'{"job_id":"abc"}'
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    assert sign(secret, body) == expected


def test_backoff_grows_exponentially_and_caps() -> None:
    assert _backoff_seconds(1) == 2
    assert _backoff_seconds(2) == 4
    assert _backoff_seconds(3) == 8
    assert _backoff_seconds(4) == 16
    assert _backoff_seconds(8) == 256
    assert _backoff_seconds(20) == 300
