from app.security import hash_token
from app.services.auth import code_digest


def test_refresh_token_hash_is_one_way_and_deterministic():
    raw = "refresh-token-example"
    assert hash_token(raw) == hash_token(raw)
    assert hash_token(raw) != raw


def test_verification_code_digest_is_bound_to_email_and_purpose():
    digest = code_digest("person@example.com", "email_verification", "123456")
    assert digest == code_digest("person@example.com", "email_verification", "123456")
    assert digest != code_digest("other@example.com", "email_verification", "123456")
    assert digest != code_digest("person@example.com", "password_reset", "123456")
