"""
handlers/abacus/player_system.py
--------------------------------
Abacus L1–L100 player level and rank badge helpers.
Reads thresholds and badges from game_settings.ABACUS_LEVEL_PROGRESSION.
"""

from typing import Tuple
from game_settings import ABACUS_LEVEL_PROGRESSION, ABACUS_MAX_PLAYER_LEVEL


def calculate_abacus_level(total_xp: int) -> int:
    current_level = 1
    for lvl in range(1, ABACUS_MAX_PLAYER_LEVEL + 1):
        req_xp, _ = ABACUS_LEVEL_PROGRESSION[lvl]
        if total_xp >= req_xp:
            current_level = lvl
        else:
            break
    return current_level


def get_abacus_badge(level: int) -> str:
    lvl = max(1, min(ABACUS_MAX_PLAYER_LEVEL, level))
    _, badge = ABACUS_LEVEL_PROGRESSION[lvl]
    return badge


def get_abacus_level_progress(total_xp: int) -> Tuple[int, str, int, int]:
    """Returns (level, badge, next_level_xp, xp_needed)."""
    level = calculate_abacus_level(total_xp)
    badge = get_abacus_badge(level)

    if level >= ABACUS_MAX_PLAYER_LEVEL:
        next_level_xp = ABACUS_LEVEL_PROGRESSION[ABACUS_MAX_PLAYER_LEVEL][0]
        xp_needed = 0
    else:
        next_level_xp = ABACUS_LEVEL_PROGRESSION[level + 1][0]
        xp_needed = max(0, next_level_xp - total_xp)

    return level, badge, next_level_xp, xp_needed
