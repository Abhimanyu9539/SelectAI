import time
import uuid

from selectai.appdb.accounts import hash_password, verify_password
from selectai.auth.sessions import make_session_token, read_session_token

SECRET = "test-session-secret"


def test_password_hash_and_verify():
    pw_hash = hash_password("correct horse battery")
    assert "correct horse battery" not in pw_hash
    assert verify_password(pw_hash, "correct horse battery") is True
    assert verify_password(pw_hash, "wrong password") is False


def test_token_round_trips():
    user_id = uuid.uuid4()
    token = make_session_token(user_id, SECRET)
    assert read_session_token(token, SECRET, max_age_s=60) == user_id


def test_tampered_token_gives_none():
    # Another user's id with this token's timestamp and signature.
    token = make_session_token(uuid.uuid4(), SECRET)
    other_payload = make_session_token(uuid.uuid4(), SECRET).split(".")[0]
    tampered = ".".join([other_payload, *token.split(".")[1:]])
    assert read_session_token(tampered, SECRET, max_age_s=60) is None


def test_expired_token_gives_none():
    token = make_session_token(uuid.uuid4(), SECRET)
    time.sleep(1.1)
    assert read_session_token(token, SECRET, max_age_s=0) is None
