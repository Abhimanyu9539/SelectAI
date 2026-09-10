import re
from uuid import UUID

from selectai.query.fingerprint import approval_hash, normalize_sql
from selectai.query.parse import validate_select

USER_A = UUID("00000000-0000-0000-0000-00000000000a")
USER_B = UUID("00000000-0000-0000-0000-00000000000b")


def hash_of(sql, connection_id="plant_db", user_id=USER_A):
    return approval_hash(connection_id, user_id, normalize_sql(validate_select(sql, "postgres")))


def test_spacing_case_and_comments_do_not_matter():
    assert hash_of("SELECT  mill_code\nFROM mills -- note") == hash_of("select mill_code from mills")


def test_different_values_differ():
    assert hash_of("SELECT mill_code FROM mills WHERE mill_id = 3") != hash_of("SELECT mill_code FROM mills WHERE mill_id = 4")


def test_users_and_connections_differ():
    sql = "SELECT mill_code FROM mills"
    assert hash_of(sql, user_id=USER_A) != hash_of(sql, user_id=USER_B)
    assert hash_of(sql, connection_id="plant_db") != hash_of(sql, connection_id="quality_db")


def test_hash_is_64_hex_characters():
    assert re.fullmatch(r"[0-9a-f]{64}", hash_of("SELECT mill_code FROM mills"))


# Beyond the plan's cases.

def test_case_inside_string_values_matters():
    assert hash_of("SELECT mill_code FROM mills WHERE name = 'Mill 3'") != hash_of("SELECT mill_code FROM mills WHERE name = 'mill 3'")
