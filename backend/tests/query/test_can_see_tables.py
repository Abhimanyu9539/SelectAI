import pytest

from selectai.connections.registry import AccessPolicy
from selectai.query.access import can_see_tables


def policy(allowed=None, denied=()) -> AccessPolicy:
    return AccessPolicy(None if allowed is None else frozenset(allowed), frozenset(denied), 5_000_000)


@pytest.mark.parametrize(
    "viewer,tables,expected",
    [
        (policy(), {"mills", "coils"}, True),
        (policy(allowed={"mills", "coils"}), {"mills"}, True),
        (policy(allowed={"mills"}), {"mills", "coils"}, False),
        (policy(denied={"coils.weight_t"}), {"coils"}, False),
        (policy(denied={"Coils.weight_t"}), {"coils"}, False),
        (policy(denied={"coils.weight_t"}), {"mills"}, True),
        (policy(allowed={"mills", "coils"}, denied={"coils.weight_t"}), {"mills", "coils"}, False),
        (policy(allowed={"mills"}), set(), True),
    ],
)
def test_can_see_tables(viewer, tables, expected):
    assert can_see_tables(viewer, tables) is expected
