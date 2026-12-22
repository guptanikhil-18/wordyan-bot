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
    "• Guess the secret word within <b>15 chances</b>.\n"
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
WORDYAN_MAX_GUESSES: int = 15
WORDYAN_VALID_LENGTHS: Tuple[int, ...] = (4, 5, 6)
WORDYAN_LEADERBOARD_TZ: str = "Asia/Kolkata"
WORDYAN_LEADERBOARD_LIMIT: int = 10


def calculate_wordyan_points(
    max_guesses: int,
    attempts_used: int,
) -> int:
    """
    Wordyan points formula: max(0, max_guesses - attempts_used) * 2.
    - 1st guess  -> 28 pts
    - 8th guess  -> 14 pts
    - 15th guess -> 0 pts
    """
    return max(0, max_guesses - attempts_used) * 2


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

# Battle Royale settings (original XP multipliers preserved)
ABACUS_MP_MIN_PLAYERS: int = 2
ABACUS_MP_CHAMPS_BONUS_MULT: int = 15
ABACUS_MP_TIE_BONUS_MULT: int = 10

# Overdrive (Q51+) settings
ABACUS_OVERDRIVE_BASE_XP: int = 3000
ABACUS_OVERDRIVE_XP_STEP: int = 100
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


# Smooth Q1–Q50 progression matrix (original Q1–Q30 XP & difficulty preserved + Q31–Q50):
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

    # --- Q31–Q40: Master+ (Strictly harder than Q30; tighter 14s–16s pressure) ---
    31: (4, 5, 3, 2, 16, 800,  "Master+ I"),
    32: (4, 5, 3, 2, 16, 860,  "Master+ II"),
    33: (4, 5, 3, 2, 16, 925,  "Master+ III"),
    34: (4, 6, 3, 3, 15, 995,  "Master+ IV"),
    35: (4, 6, 3, 3, 15, 1070, "Master+ V"),
    36: (5, 6, 3, 3, 15, 1150, "Master+ VI"),
    37: (5, 6, 4, 3, 15, 1235, "Master+ VII"),
    38: (5, 6, 4, 3, 14, 1325, "Master+ VIII"),
    39: (5, 7, 4, 3, 14, 1420, "Master+ IX"),
    40: (5, 7, 4, 3, 14, 1520, "Master+ X"),

    # --- Q41–Q50: Grandmaster / Godspeed (Chained multi-step expressions; 12s–14s) ---
    41: (5, 7, 4, 3, 14, 1625, "Legend I"),
    42: (5, 7, 4, 3, 14, 1735, "Legend II"),
    43: (5, 7, 4, 3, 13, 1850, "Legend III"),
    44: (5, 8, 4, 4, 13, 1970, "Legend IV"),
    45: (5, 8, 4, 4, 13, 2095, "Legend V"),
    46: (5, 8, 5, 4, 13, 2225, "Mythic I"),
    47: (5, 8, 5, 4, 12, 2360, "Mythic II"),
    48: (5, 9, 5, 4, 12, 2500, "Sovereign"),
    49: (5, 9, 5, 4, 12, 2650, "Transcendent"),
    50: (5, 10, 5, 5, 12, 2800, "THE G.O.A.T"),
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
        time_limit=10,
        base_xp=ABACUS_OVERDRIVE_BASE_XP + (level - ABACUS_CLASSIC_MAX_ROUND) * ABACUS_OVERDRIVE_XP_STEP,
        difficulty_name=ABACUS_OVERDRIVE_NAME,
    )


ABACUS_MAX_PLAYER_LEVEL: int = 50

# Exponential Abacus Player Progression Table — Level 1 to 50 (10,000,000 Total XP Cap)
ABACUS_LEVEL_PROGRESSION: Dict[int, Tuple[int, str]] = {
    # 🥉 NOVICE TIER (Lv 1–5)
    1:  (0,        "🥉 Novice I"),
    2:  (405,      "🥉 Novice II"),
    3:  (2455,     "🥉 Novice III"),
    4:  (7048,     "🥉 Novice IV"),
    5:  (14884,    "🥉 Novice V"),

    # 🥈 ROOKIE TIER (Lv 6–10)
    6:  (26572,    "🥈 Rookie I"),
    7:  (42663,    "🥈 Rookie II"),
    8:  (63676,    "🥈 Rookie III"),
    9:  (90105,    "🥈 Rookie IV"),
    10: (122423,   "🥈 Rookie V"),

    # 🎖️ SOLVER TIER (Lv 11–15)
    11: (161085,   "🎖️ Solver I"),
    12: (206530,   "🎖️ Solver II"),
    13: (259184,   "🎖️ Solver III"),
    14: (319462,   "🎖️ Solver IV"),
    15: (387767,   "🎖️ Solver V"),

    # 🏅 PRO TIER (Lv 16–20)
    16: (464493,   "🏅 Pro I"),
    17: (550026,   "🏅 Pro II"),
    18: (644745,   "🏅 Pro III"),
    19: (749022,   "🏅 Pro IV"),
    20: (863222,   "🏅 Pro V"),

    # 💠 PRIME TIER (Lv 21–25)
    21: (987707,   "💠 Prime I"),
    22: (1122831,  "💠 Prime II"),
    23: (1268944,  "💠 Prime III"),
    24: (1426393,  "💠 Prime IV"),
    25: (1595519,  "💠 Prime V"),

    # ⚔️ ACE TIER (Lv 26–30)
    26: (1776661,  "⚔️ Ace I"),
    27: (1970155,  "⚔️ Ace II"),
    28: (2176332,  "⚔️ Ace III"),
    29: (2395522,  "⚔️ Ace IV"),
    30: (2628050,  "⚔️ Ace V"),

    # 💎 ELITE TIER (Lv 31–35)
    31: (2874240,  "💎 Elite I"),
    32: (3134414,  "💎 Elite II"),
    33: (3408889,  "💎 Elite III"),
    34: (3697982,  "💎 Elite IV"),
    35: (4002006,  "💎 Elite V"),

    # 🔮 MASTER TIER (Lv 36–40)
    36: (4321274,  "🔮 Master I"),
    37: (4656096,  "🔮 Master II"),
    38: (5006780,  "🔮 Master III"),
    39: (5373633,  "🔮 Master IV"),
    40: (5756959,  "🔮 Master V"),

    # 👑 GRAND MASTER TIER (Lv 41–45)
    41: (6157061,  "👑 Grand Master I"),
    42: (6574241,  "👑 Grand Master II"),
    43: (7008798,  "👑 Grand Master III"),
    44: (7461031,  "👑 Grand Master IV"),
    45: (7931236,  "👑 Grand Master V"),

    # ⚡ LEGEND & ASCENSION TIER (Lv 46–50)
    46: (8419710,  "⚡ Legend I"),
    47: (8926747,  "⚡ Legend II"),
    48: (9452640,  "⚡ Legend III"),
    49: (9750000,  "🌠 Mythic"),
    50: (10000000, "🐐 The G.O.A.T"),
}

ABACUS_LEVEL_SPECS: Dict[int, AbacusLevelRule] = {
    level: build_abacus_level_rule(level)
    for level in range(1, ABACUS_MAX_PLAYER_LEVEL + 1)
}
