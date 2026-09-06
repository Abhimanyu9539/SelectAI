import pytest
import redis
from sqlalchemy import create_engine, text

from selectai.config import get_settings


def select_one(url: str) -> int:
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            return conn.execute(text("SELECT 1")).scalar_one()
    finally:
        engine.dispose()


@pytest.mark.integration
def test_target_pg():
    s = get_settings()
    assert select_one(s.plant_db_admin_url) == 1
    assert select_one(s.quality_db_admin_url) == 1


@pytest.mark.integration
def test_app_pg():
    s = get_settings()
    assert select_one(s.app_db_url) == 1
    assert select_one(s.test_app_db_url) == 1


@pytest.mark.integration
def test_redis():
    assert redis.Redis.from_url(get_settings().redis_url).ping() is True
