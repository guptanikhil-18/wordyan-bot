"""
game_settings.py
----------------
Central customization file for WORDYAN.
Edit numbers, thresholds, XP rewards, rank titles, button labels, and UI texts
here without touching any handler or database logic.
"""

from dataclasses import dataclass
from typing import Dict, Tuple


# ==============================================================================
# 1. BRANDING & GENERAL TEXTS
# ==============================================================================
BOT_NAME: str = "WORDYAN"

START_HUB_TEXT: str = (
    "✨ <b>WELCOME TO WORDYAN</b> ✨\n"
    "━━━━━━━━━━━━━━━━━━━━\n"
    "Three classic brain games in one bot — with <b>separate</b> levels, "
    "XP, profiles, and leaderboards.\n\n"
    "🔤 <b>WORDYAN (Word Guess):</b>\n"
    "• <code>/st</code> or <code>/new4</code> | <code>/new5</code> | <code>/new6</code>\n"
    "• 🟢 Green = Exact spot\n"
    "• 🟡 Yellow = In the word, wrong spot\n"
    "• ⚫ Black = Not in the word\n\n"
    "🧮 <b>ABACUS (Speed Math — Groups):</b>\n"
    "• <code>/game</code> — Start Solo Classic (Q1–Q30)\n"
    "• <code>/room</code> — Create a Battle Royale lobby\n\n"
    "🔗 <b>CHAINWORD (Word Chain — Groups):</b>\n"
    "• <code>/chain</code> — Host a Classic, Elimination, Banned, Required, or Chaos match\n"
    "• <code>/join</code> | <code>/flee</code> | <code>/chainstats</code>\n\n"
    "📊 <b>Stats &amp; Rankings:</b>\n"
    "• <code>/profile</code> or <code>/me</code> — View Wordyan &amp; Abacus profiles\n"
    "• <code>/leaderboard</code> or <code>/lb</code> — View separate leaderboards\n"
    "━━━━━━━━━━━━━━━━━━━━"
)

HELP_TEXT: str = (
    "📖 <b>WORDYAN GUIDE &amp; RULES</b>\n"
    "━━━━━━━━━━━━━━━━━━━━\n\n"
    "🔤 <b>1. WORDYAN (Word Guess)</b>\n"
    "• Start in DM or Group: <code>/new4</code>, <code>/new5</code>, <code>/new6</code>, or <code>/st</code>\n"
    "• Guess the secret word within <b>30 chances</b>.\n"
    "• 🟢 Green = Exact spot\n"
    "• 🟡 Yellow = In the word, wrong spot\n"
    "• ⚫ Black = Not in the word\n"
    "• Cancel anytime with <code>/cancel</code>.\n\n"
    "🧮 <b>2. ABACUS (Speed Math — Groups Only)</b>\n"
    "• Run <code>/game</code> in a group to start Solo Classic (Q1–Q30 speed race).\n"
    "• Run <code>/room</code> for turn-by-turn Battle Royale elimination.\n"
    "• Fastest exact integer answer wins XP!\n"
    "• Stop anytime with <code>/cancel</code>, or use <code>/leaveroom</code> / <code>/cancelroom</code>.\n\n"
    "🔗 <b>3. CHAINWORD (Word Chain — Groups Only)</b>\n"
    "• Run <code>/chain</code> to pick a mode and open a lobby; players join with <code>/join</code>.\n"
    "• Play valid 3–22 letter English words starting with the previous word's last letter.\n"
    "• View ChainWord stats with <code>/chainstats</code>.\n\n"
    "👤 <b>4. PROFILES &amp; LEADERBOARDS</b>\n"
    "• <code>/profile</code> (or reply / <code>/profile @user</code>)\n"
    "• <code>/leaderboard</code> or <code>/lb</code>"
)

MAINTENANCE_MESSAGE: str = (
    "🚧 <b>WORDYAN is currently under maintenance.</b>\n"
    "Please try again in a little while!"
)

BANNED_MESSAGE: str = (
    "⛔ <b>Access Denied:</b> You are banned from using WORDYAN."
)


# ==============================================================================
# 2. BUTTON LABELS (Customize UI labels in one place)
# ==============================================================================
BTN_PLAY_WORDYAN: str = "🔤 Play Wordyan"
BTN_PLAY_ABACUS: str = "🧮 Play Abacus"
BTN_PROFILE: str = "👤 My Profile"
BTN_LEADERBOARD: str = "🏆 Leaderboards"
BTN_HELP: str = "📖 Help & Rules"
BTN_BACK_HUB: str = "⬅️ Back to Hub"

BTN_TAB_WORDYAN: str = "🔤 Wordyan"
BTN_TAB_ABACUS: str = "🧮 Abacus"

BTN_ABACUS_CLASSIC: str = "⚡ Solo Classic"
BTN_ABACUS_ROOM: str = "👑 Battle Royale Room"
BTN_ABACUS_START_AGAIN: str = "🔄 START AGAIN"


# ==============================================================================
# 3. WORDYAN GAME SETTINGS & SEPARATE XP / LEVEL SYSTEM
# ==============================================================================
WORDYAN_MAX_GUESSES: int = 30
WORDYAN_VALID_LENGTHS: Tuple[int, ...] = (4, 5, 6)
WORDYAN_LEADERBOARD_TZ: str = "Asia/Kolkata"
WORDYAN_LEADERBOARD_LIMIT: int = 10


def calculate_wordyan_points(
    max_guesses: int,
    attempts_used: int,
) -> int:
    """
    Exact 30-guess Wordyan points formula: max(0, max_guesses - attempts_used).
    - 1st guess  -> 29 pts
    - 7th guess  -> 23 pts
    - 15th guess -> 15 pts
    - 30th guess -> 0 pts
    """
    return max(0, max_guesses - attempts_used)


# Wordyan 8-Tier Rank System (Ranks 1–8)
# A player advances ONLY when BOTH total_points >= total_req AND
# 4L, 5L, AND 6L points are each >= min_each_mode_req.
# Format: rank_num: (total_req, min_each_mode_req, "Rank Title")
WORDYAN_MAX_RANK: int = 8
WORDYAN_RANKS: Dict[int, Tuple[int, int, str]] = {
    1: (0,      0,     "🌱 Newbie"),
    2: (500,    100,   "📘 Beginner"),
    3: (3500,   700,   "🧭 Explorer"),
    4: (8000,   1500,  "✍️ Wordsmith"),
    5: (20000,  4000,  "🧠 Expert"),
    6: (40000,  8000,  "🏅 Master"),
    7: (75000,  15000, "🔥 Legend"),
    8: (150000, 30000, "🐐 GOAT"),
}


# ==============================================================================
# 4. ABACUS GAME SETTINGS (Q1–Q30 CURVE + L1–L100 RANK SYSTEM)
# ==============================================================================
ABACUS_CLASSIC_MAX_ROUND: int = 30
ABACUS_MAX_DIGITS: int = 5
ABACUS_MAX_OPERATIONS: int = 10
ABACUS_LEADERBOARD_LIMIT: int = 10

# Battle Royale settings
ABACUS_MP_MIN_PLAYERS: int = 2
ABACUS_MP_CHAMPS_BONUS_MULT: int = 15
ABACUS_MP_TIE_BONUS_MULT: int = 10

# Overdrive (Q31+) settings
ABACUS_OVERDRIVE_BASE_XP: int = 800
ABACUS_OVERDRIVE_XP_STEP: int = 40
ABACUS_OVERDRIVE_NAME: str = "Overdrive"


@dataclass(frozen=True)
class AbacusLevelRule:
    digits_max: int
    total_ops: int
    high_ops: int       # Maximum count of × / ÷
    parens_pairs: int   # Number of parentheses pairs
    time_limit: int     # Seconds
    base_xp: int
    difficulty_name: str


# Smooth Q1–Q30 progression matrix:
# (digits_max, total_ops, high_ops, parens_pairs, time_limit, base_xp, name)
ABACUS_LEVEL_DATA: Dict[int, Tuple[int, int, int, int, int, int, str]] = {
    # --- Q1–Q5: Starter (Simple 2-number + / - with small numbers 1..30, 20s) ---
    1:  (1, 1, 0, 0, 20, 10,  "Starter I"),
    2:  (1, 1, 0, 0, 20, 14,  "Starter II"),
    3:  (2, 1, 0, 0, 20, 18,  "Starter III"),
    4:  (2, 1, 0, 0, 20, 22,  "Starter IV"),
    5:  (2, 1, 0, 0, 20, 28,  "Starter V"),

    # --- Q6–Q10: Basic (Medium 2-number +/- or simple single-digit ×, 18s–20s) ---
    6:  (2, 1, 1, 0, 20, 35,  "Basic I"),
    7:  (2, 1, 1, 0, 20, 42,  "Basic II"),
    8:  (2, 1, 1, 0, 19, 50,  "Basic III"),
    9:  (2, 1, 1, 0, 19, 60,  "Basic IV"),
    10: (2, 1, 1, 0, 18, 72,  "Basic V"),

    # --- Q11–Q18: Intermediate (2-step BODMAS or medium ×/÷, 18s–20s) ---
    11: (2, 2, 1, 0, 20, 86,  "Intermediate I"),
    12: (2, 2, 1, 0, 20, 100, "Intermediate II"),
    13: (2, 2, 1, 0, 19, 116, "Intermediate III"),
    14: (2, 2, 1, 1, 19, 134, "Intermediate IV"),
    15: (2, 3, 1, 1, 19, 154, "Intermediate V"),
    16: (3, 3, 1, 1, 18, 176, "Intermediate VI"),
    17: (3, 3, 1, 1, 18, 200, "Intermediate VII"),
    18: (3, 3, 2, 1, 18, 226, "Intermediate VIII"),

    # --- Q19–Q30: Advanced / Master (Multi-step arithmetic, 15s–20s) ---
    19: (3, 3, 2, 1, 20, 255, "Advanced I"),
    20: (3, 4, 2, 1, 19, 286, "Advanced II"),
    21: (3, 4, 2, 1, 19, 320, "Advanced III"),
    22: (3, 4, 2, 2, 18, 356, "Advanced IV"),
    23: (4, 4, 2, 2, 18, 395, "Expert I"),
    24: (4, 5, 2, 2, 17, 436, "Expert II"),
    25: (4, 5, 3, 2, 17, 480, "Master I"),
    26: (4, 5, 3, 2, 16, 526, "Master II"),
    27: (4, 5, 3, 3, 16, 575, "Grandmaster I"),
    28: (4, 6, 3, 3, 16, 628, "Grandmaster II"),
    29: (5, 6, 3, 3, 15, 685, "Apex"),
    30: (5, 6, 3, 3, 15, 750, "ABSOLUTE MAX"),
}


def build_abacus_level_rule(level: int) -> AbacusLevelRule:
    """Returns exact specifications for Q1–Q30 or Overdrive values for Q31+."""
    if level in ABACUS_LEVEL_DATA:
        d_max, t_ops, h_ops, parens, t_limit, xp, name = ABACUS_LEVEL_DATA[level]
        return AbacusLevelRule(
            digits_max=d_max,
            total_ops=t_ops,
            high_ops=h_ops,
            parens_pairs=parens,
            time_limit=t_limit,
            base_xp=xp,
            difficulty_name=name,
        )

    return AbacusLevelRule(
        digits_max=ABACUS_MAX_DIGITS,
        total_ops=ABACUS_MAX_OPERATIONS,
        high_ops=6,
        parens_pairs=5,
        time_limit=7,
        base_xp=ABACUS_OVERDRIVE_BASE_XP + (level - ABACUS_CLASSIC_MAX_ROUND) * ABACUS_OVERDRIVE_XP_STEP,
        difficulty_name=ABACUS_OVERDRIVE_NAME,
    )


ABACUS_MAX_PLAYER_LEVEL: int = 100

# Unchanged Abacus Player Progression Table — Level 1 to 100 (10M Total XP Cap)
ABACUS_LEVEL_PROGRESSION: Dict[int, Tuple[int, str]] = {
    # 🥉 NOVICE TIER
    1:  (0, "🥉 Novice I"),
    2:  (1020, "🥉 Novice II"),
    3:  (4081, "🥉 Novice III"),
    4:  (9183, "🥉 Novice IV"),
    5:  (16325, "🥉 Novice V"),

    # 🥈 ROOKIE TIER
    6:  (25508, "🥈 Rookie I"),
    7:  (36731, "🥈 Rookie II"),
    8:  (49995, "🥈 Rookie III"),
    9:  (65299, "🥈 Rookie IV"),
    10: (82645, "🥈 Rookie V"),

    # 🎖️ SOLVER TIER
    11: (102030, "🎖️ Solver I"),
    12: (123457, "🎖️ Solver II"),
    13: (146924, "🎖️ Solver III"),
    14: (172431, "🎖️ Solver IV"),
    15: (199980, "🎖️ Solver V"),

    # 🏅 PRO TIER
    16: (229568, "🏅 Pro I"),
    17: (261198, "🏅 Pro II"),
    18: (294867, "🏅 Pro III"),
    19: (330578, "🏅 Pro IV"),
    20: (368329, "🏅 Pro V"),

    # 💠 PRIME TIER
    21: (408120, "💠 Prime I"),
    22: (449953, "💠 Prime II"),
    23: (493825, "💠 Prime III"),
    24: (539739, "💠 Prime IV"),
    25: (587693, "💠 Prime V"),

    # ⚔️ ACE TIER
    26: (637687, "⚔️ Ace I"),
    27: (689722, "⚔️ Ace II"),
    28: (743798, "⚔️ Ace III"),
    29: (799914, "⚔️ Ace IV"),
    30: (858071, "⚔️ Ace V"),

    # 💎 ELITE TIER
    31: (918269, "💎 Elite I"),
    32: (980507, "💎 Elite II"),
    33: (1044786, "💎 Elite III"),
    34: (1111105, "💎 Elite IV"),
    35: (1179466, "💎 Elite V"),

    # 🔮 MASTER TIER
    36: (1249866, "🔮 Master I"),
    37: (1322308, "🔮 Master II"),
    38: (1396790, "🔮 Master III"),
    39: (1473313, "🔮 Master IV"),
    40: (1551876, "🔮 Master V"),

    # 👑 GRAND MASTER TIER
    41: (1632480, "👑 Grand Master I"),
    42: (1715125, "👑 Grand Master II"),
    43: (1799810, "👑 Grand Master III"),
    44: (1886536, "👑 Grand Master IV"),
    45: (1975303, "👑 Grand Master V"),

    # ⚡ LEGEND TIER
    46: (2066110, "⚡ Legend I"),
    47: (2158957, "⚡ Legend II"),
    48: (2253846, "⚡ Legend III"),
    49: (2350774, "⚡ Legend IV"),
    50: (2449744, "⚡ Legend V"),

    # 🌠 MYTHIC TIER
    51: (2550754, "🌠 Mythic I"),
    52: (2653805, "🌠 Mythic II"),
    53: (2758896, "🌠 Mythic III"),
    54: (2866028, "🌠 Mythic IV"),
    55: (2975200, "🌠 Mythic V"),

    # 🔱 SOVEREIGN TIER
    56: (3086413, "🔱 Sovereign I"),
    57: (3199667, "🔱 Sovereign II"),
    58: (3314961, "🔱 Sovereign III"),
    59: (3432296, "🔱 Sovereign IV"),
    60: (3551672, "🔱 Sovereign V"),

    # 🌀 TRANSCENDENT TIER
    61: (3673088, "🌀 Transcendent I"),
    62: (3796545, "🌀 Transcendent II"),
    63: (3922043, "🌀 Transcendent III"),
    64: (4049581, "🌀 Transcendent IV"),
    65: (4179160, "🌀 Transcendent V"),

    # 🛡️ IMMORTAL TIER
    66: (4310780, "🛡️ Immortal I"),
    67: (4444440, "🛡️ Immortal II"),
    68: (4580141, "🛡️ Immortal III"),
    69: (4717882, "🛡️ Immortal IV"),
    70: (4857665, "🛡️ Immortal V"),

    # ✨ CELESTIAL TIER
    71: (4999487, "✨ Celestial I"),
    72: (5143351, "✨ Celestial II"),
    73: (5289255, "✨ Celestial III"),
    74: (5437199, "✨ Celestial IV"),
    75: (5587185, "✨ Celestial V"),

    # ⏳ ETERNAL TIER
    76: (5739211, "⏳ Eternal I"),
    77: (5893278, "⏳ Eternal II"),
    78: (6049385, "⏳ Eternal III"),
    79: (6207533, "⏳ Eternal IV"),
    80: (6367722, "⏳ Eternal V"),

    # 🔥 APEX TIER
    81: (6529951, "🔥 Apex I"),
    82: (6694222, "🔥 Apex II"),
    83: (6860533, "🔥 Apex III"),
    84: (7028884, "🔥 Apex IV"),
    85: (7199277, "🔥 Apex V"),

    # 🌌 SUPREME TIER
    86: (7371710, "🌌 Supreme I"),
    87: (7546183, "🌌 Supreme II"),
    88: (7722698, "🌌 Supreme III"),
    89: (7901253, "🌌 Supreme IV"),
    90: (8081849, "🌌 Supreme V"),

    # 💫 ULTIMATE TIER
    91: (8264485, "💫 Ultimate I"),
    92: (8449163, "💫 Ultimate II"),
    93: (8635881, "💫 Ultimate III"),
    94: (8824639, "💫 Ultimate IV"),
    95: (9015438, "💫 Ultimate V"),

    # 🚀 COSMIC ASCENSION
    96: (9208277, "🚀 Cosmic"),
    97: (9403157, "🪐 Hyper Cosmic"),
    98: (9600077, "☄️ Infinite Cosmic"),
    99: (9799037, "🌠 Beyond Cosmic"),

    # 🐐 THE G.O.A.T
    100: (10000000, "🐐 The G.O.A.T"),
}

ABACUS_LEVEL_SPECS: Dict[int, AbacusLevelRule] = {
    level: build_abacus_level_rule(level)
    for level in range(1, ABACUS_MAX_PLAYER_LEVEL + 1)
}
