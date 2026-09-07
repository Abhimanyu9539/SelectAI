import random
from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    name: str
    days: int
    coils_per_mill_shift_day: int
    events_per_coil: int


PROFILES = {
    "small": Profile("small", 120, 12, 8),
    "large": Profile("large", 365, 15, 300),
}


def table_rng(seed: int, table: str) -> random.Random:
    """Each table gets its own random stream, so adding a table never changes another table's data."""
    return random.Random(f"{seed}:{table}")
