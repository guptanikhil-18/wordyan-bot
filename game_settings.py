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
    "🟣 <b>WORDYAN PLAY</b> ⚡\n"
    "━━━━━━━━━━━━━━━━\n"
    "Three competitive brain games in one bot — with <b>separate</b> levels, "
    "XP, profiles, and leaderboards.\n"
    "┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈\n"
    "🟣 <b>WORDYAN</b> · <i>Word Guess</i>\n"
    "• <code>/st</code> · <code>/new4</code> · <code>/new5</code> · <code>/new6</code>\n"
    "• 🟢 Exact  🟡 Misplaced  ⚫ Absent\n\n"
    "🔷 <b>ABACUS</b> · <i>Speed Math (Groups)</i>\n"
    "• <code>/game</code> — Solo Classic (Q1–Q50)\n"
    "• <code>/room</code> — Battle Royale Lobby\n\n"
    "⚡ <b>CHAINWORD</b> · <i>Word Chain (Groups)</i>\n"
    "• <code>/chain</code> — Classic, Elim, Banned, Required &amp; Chaos\n"
    "• <code>/join</code> · <code>/flee</code> · <code>/chainstats</code>\n"
    "┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈\n"
    "📊 <code>/profile</code> · <code>/leaderboard</code> · <code>/help</code>\n"
    "━━━━━━━━━━━━━━━━"
)

HELP_TEXT: str = (
    "📖 <b>WORDYAN GUIDE &amp; RULES</b>\n"
    "━━━━━━━━━━━━━━━━\n\n"
    "🔤 <b>1. WORDYAN (Word Guess)</b>\n"
    "• Start in DM or Group: <code>/new4</code>, <code>/new5</code>, <code>/new6</code>, or <code>/st</code>\n"
    "• Guess the secret word within <b>30 chances</b>.\n"
    "• 🟢 Green = Exact spot\n"
    "• 🟡 Yellow = In the word, wrong spot\n"
    "• ⚫ Black = Not in the word\n"
    "• Cancel anytime with <code>/cancel</code>.\n\n"
    "🧮 <b>2. ABACUS (Speed Math — Groups Only)</b>\n"
    "• Run <code>/game</code> in a group to start Solo Classic (Q1–Q50 speed race).\n"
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
    "🚧 <b>MAINTENANCE</b> · <i>WORDYAN is currently under maintenance. "
    "Please try again in a little while!</i>"
)

BANNED_MESSAGE: str = (
    "🚫 <b>ACCESS DENIED</b> · <i>You are banned from using WORDYAN.</i>"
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
# 4. ABACUS GAME SETTINGS (Q1–Q50 CURVE + L1–L50 RANK SYSTEM)
# ==============================================================================
ABACUS_CLASSIC_MAX_ROUND: int = 50
ABACUS_MAX_DIGITS: int = 5
ABACUS_MAX_OPERATIONS: int = 10
ABACUS_LEADERBOARD_LIMIT: int = 10

# Battle Royale settings (balanced to prevent 2-3k XP per-match inflation)
ABACUS_MP_MIN_PLAYERS: int = 2
ABACUS_MP_CHAMPS_BONUS_MULT: int = 4
ABACUS_MP_TIE_BONUS_MULT: int = 3

# Overdrive (Q51+) settings
ABACUS_OVERDRIVE_BASE_XP: int = 220
ABACUS_OVERDRIVE_XP_STEP: int = 15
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


# Smooth Q1–Q50 progression matrix with dynamic timers & rebalanced XP:
# (digits_max, total_ops, high_ops, parens_pairs, time_limit, base_xp, name)
ABACUS_LEVEL_DATA: Dict[int, Tuple[int, int, int, int, int, int, str]] = {
    # --- Q1–Q10: Basic (+, -, simple 2-step arithmetic; tighter 12s–14s timers) ---
    1:  (1, 1, 0, 0, 12,  2, "Starter I"),
    2:  (1, 1, 0, 0, 12,  3, "Starter II"),
    3:  (2, 1, 0, 0, 12,  4, "Starter III"),
    4:  (2, 1, 0, 0, 12,  5, "Starter IV"),
    5:  (2, 2, 0, 0, 12,  6, "Starter V"),
    6:  (2, 2, 0, 0, 13,  7, "Basic I"),
    7:  (2, 1, 1, 0, 13,  8, "Basic II"),
    8:  (2, 1, 1, 0, 13,  9, "Basic III"),
    9:  (2, 2, 1, 0, 14, 10, "Basic IV"),
    10: (2, 2, 1, 0, 14, 12, "Basic V"),

    # --- Q11–Q20: Intermediate (×, clean ÷, mixed 2–3 term BODMAS; 15s–17s timers) ---
    11: (2, 1, 1, 0, 15, 14, "Intermediate I"),
    12: (2, 1, 1, 0, 15, 16, "Intermediate II"),
    13: (2, 2, 2, 0, 15, 18, "Intermediate III"),
    14: (2, 2, 1, 0, 15, 20, "Intermediate IV"),
    15: (2, 2, 1, 0, 16, 22, "Intermediate V"),
    16: (2, 2, 1, 0, 16, 24, "Intermediate VI"),
    17: (2, 3, 2, 0, 16, 26, "Intermediate VII"),
    18: (3, 3, 2, 0, 16, 28, "Intermediate VIII"),
    19: (3, 3, 2, 0, 17, 30, "Intermediate IX"),
    20: (3, 3, 2, 0, 17, 32, "Intermediate X"),

    # --- Q21–Q30: Advanced (Brackets, powers, %, negatives, 3–4 terms; 18s–20s timers) ---
    21: (2, 2, 1, 1, 18, 35, "Advanced I"),
    22: (2, 2, 1, 1, 18, 38, "Advanced II"),
    23: (2, 2, 1, 0, 18, 41, "Advanced III"),
    24: (2, 3, 1, 1, 18, 44, "Advanced IV"),
    25: (3, 2, 1, 0, 19, 47, "Advanced V"),
    26: (3, 3, 1, 1, 19, 50, "Advanced VI"),
    27: (3, 3, 2, 2, 19, 54, "Advanced VII"),
    28: (3, 4, 2, 2, 19, 58, "Advanced VIII"),
    29: (3, 4, 2, 2, 20, 62, "Advanced IX"),
    30: (3, 4, 2, 2, 20, 66, "Advanced X"),

    # --- Q31–Q40: Master (Nested brackets, larger ×/÷, √, mod/powers; 22s–24s timers) ---
    31: (3, 3, 2, 1, 22,  70, "Master I"),
    32: (3, 3, 2, 1, 22,  75, "Master II"),
    33: (3, 4, 2, 2, 22,  80, "Master III"),
    34: (4, 4, 2, 2, 22,  85, "Master IV"),
    35: (3, 4, 2, 2, 23,  90, "Master V"),
    36: (3, 4, 2, 2, 23,  95, "Master VI"),
    37: (4, 5, 3, 2, 23, 100, "Master VII"),
    38: (4, 5, 3, 2, 24, 106, "Master VIII"),
    39: (4, 5, 3, 3, 24, 112, "Master IX"),
    40: (4, 5, 3, 3, 24, 118, "Master X"),

    # --- Q41–Q50: Expert (Complex BODMAS, fractions/decimals, √/² combos, missing ?; 25s–28s) ---
    41: (3, 4, 2, 1, 25, 125, "Expert I"),
    42: (3, 4, 2, 1, 25, 132, "Expert II"),
    43: (4, 4, 2, 2, 25, 140, "Expert III"),
    44: (4, 5, 3, 2, 26, 148, "Expert IV"),
    45: (4, 4, 2, 1, 26, 156, "Expert V"),
    46: (4, 4, 2, 2, 26, 165, "Expert VI"),
    47: (4, 5, 3, 2, 27, 174, "Grandmaster I"),
    48: (5, 5, 3, 3, 27, 184, "Grandmaster II"),
    49: (5, 6, 3, 3, 28, 194, "Apex"),
    50: (5, 6, 3, 3, 28, 205, "ABSOLUTE MAX"),
}


def build_abacus_level_rule(level: int) -> AbacusLevelRule:
    """Returns exact specifications for Q1–Q50 or Overdrive values for Q51+."""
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
        time_limit=22,
        base_xp=ABACUS_OVERDRIVE_BASE_XP + (level - ABACUS_CLASSIC_MAX_ROUND) * ABACUS_OVERDRIVE_XP_STEP,
        difficulty_name=ABACUS_OVERDRIVE_NAME,
    )


ABACUS_MAX_PLAYER_LEVEL: int = 50

# Rebalanced Abacus Player Progression Table — Level 1 to 50
# Lv 1–15: achievable | Lv 16–35: steady effort | Lv 36–50: prestigious
ABACUS_LEVEL_PROGRESSION: Dict[int, Tuple[int, str]] = {
    # 🥉 NOVICE TIER (Lv 1–5)
    1:  (0,      "🥉 Novice I"),
    2:  (50,     "🥉 Novice II"),
    3:  (120,    "🥉 Novice III"),
    4:  (220,    "🥉 Novice IV"),
    5:  (350,    "🥉 Novice V"),

    # 🥈 ROOKIE TIER (Lv 6–10)
    6:  (520,    "🥈 Rookie I"),
    7:  (740,    "🥈 Rookie II"),
    8:  (1020,   "🥈 Rookie III"),
    9:  (1360,   "🥈 Rookie IV"),
    10: (1770,   "🥈 Rookie V"),

    # 🎖️ SOLVER TIER (Lv 11–15)
    11: (2260,   "🎖️ Solver I"),
    12: (2840,   "🎖️ Solver II"),
    13: (3520,   "🎖️ Solver III"),
    14: (4310,   "🎖️ Solver IV"),
    15: (5220,   "🎖️ Solver V"),

    # 🏅 PRO TIER (Lv 16–20)
    16: (6260,   "🏅 Pro I"),
    17: (7450,   "🏅 Pro II"),
    18: (8800,   "🏅 Pro III"),
    19: (10320,  "🏅 Pro IV"),
    20: (12030,  "🏅 Pro V"),

    # 💠 PRIME TIER (Lv 21–25)
    21: (13950,  "💠 Prime I"),
    22: (16100,  "💠 Prime II"),
    23: (18500,  "💠 Prime III"),
    24: (21170,  "💠 Prime IV"),
    25: (24130,  "💠 Prime V"),

    # ⚔️ ACE TIER (Lv 26–30)
    26: (27400,  "⚔️ Ace I"),
    27: (31000,  "⚔️ Ace II"),
    28: (34950,  "⚔️ Ace III"),
    29: (39270,  "⚔️ Ace IV"),
    30: (43980,  "⚔️ Ace V"),

    # 💎 ELITE TIER (Lv 31–35)
    31: (49100,  "💎 Elite I"),
    32: (54650,  "💎 Elite II"),
    33: (60650,  "💎 Elite III"),
    34: (67120,  "💎 Elite IV"),
    35: (74080,  "💎 Elite V"),

    # 🔮 MASTER TIER (Lv 36–40)
    36: (81550,  "🔮 Master I"),
    37: (89550,  "🔮 Master II"),
    38: (98100,  "🔮 Master III"),
    39: (107220, "🔮 Master IV"),
    40: (116930, "🔮 Master V"),

    # 👑 GRAND MASTER TIER (Lv 41–45)
    41: (127250, "👑 Grand Master I"),
    42: (138200, "👑 Grand Master II"),
    43: (149800, "👑 Grand Master III"),
    44: (162070, "👑 Grand Master IV"),
    45: (175030, "👑 Grand Master V"),

    # ⚡ LEGEND & ASCENSION TIER (Lv 46–50)
    46: (188700, "⚡ Legend I"),
    47: (203100, "⚡ Legend II"),
    48: (218250, "⚡ Legend III"),
    49: (234170, "🌠 Mythic"),
    50: (250000, "🐐 The G.O.A.T"),
}

ABACUS_LEVEL_SPECS: Dict[int, AbacusLevelRule] = {
    level: build_abacus_level_rule(level)
    for level in range(1, ABACUS_MAX_PLAYER_LEVEL + 1)
}
