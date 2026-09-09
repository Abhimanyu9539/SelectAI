from cryptography.fernet import Fernet

from selectai.connections.crypto import decrypt_url, encrypt_url
from selectai.connections.registry import ConnectionInfo

URL = "postgresql+psycopg://selectai_ro:secret@localhost:5433/plant_db"


def test_url_round_trips_and_is_hidden():
    key = Fernet.generate_key().decode()
    token = encrypt_url(URL, key)
    assert "localhost" not in token
    assert decrypt_url(token, key) == URL


def test_connection_info_repr_has_no_url():
    info = ConnectionInfo(id="plant_db", name="PLANT_DB", engine="postgresql", dialect="postgres",
                          rows_per_second=None)
    assert "://" not in repr(info)
