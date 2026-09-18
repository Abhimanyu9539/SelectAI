from datetime import date

from selectai.api.deps import today_for
from selectai.config import get_settings


def test_today_for_uses_fixed_today_when_set():
    settings = get_settings().model_copy(update={"fixed_today": date(2026, 12, 13)})
    assert today_for(settings) == date(2026, 12, 13)


def test_today_for_is_the_real_date_otherwise():
    settings = get_settings().model_copy(update={"fixed_today": None})
    assert today_for(settings) == date.today()
