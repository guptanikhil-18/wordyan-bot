"""
handlers/chainword/dictionary.py
--------------------------------
Standalone 3-22 letter English dictionary loader and auto-builder for ChainWord.
Reads from data/words_chain.txt (auto-fetching from dwyl/english-words on first run)
and keeps Wordyan's 4L/5L/6L PostgreSQL dictionaries completely untouched.
"""

import asyncio
import json
import logging
import random
import string
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import aiohttp

logger = logging.getLogger(__name__)

CHAIN_MIN_WORD_LEN: int = 3
CHAIN_MAX_WORD_LEN: int = 22
START_WORD_ENDINGS = frozenset({"S", "T", "R", "E", "N", "P", "C", "M", "D", "L"})

WORDS_ALPHA_URL: str = (
    "https://raw.githubusercontent.com/dwyl/english-words/master/words_alpha.txt"
)

CHAIN_WORDS_FILE: Path = Path(__file__).resolve().parents[2] / "data" / "words_chain.txt"

# Curated 3+ letter modern/everyday words often missing from legacy word lists
MODERN_COMMON_WORDS: frozenset[str] = frozenset({
    "WEBSITE", "WEBSITES", "WIFI", "BLOG", "BLOGS", "BLOGGER", "BLOGGERS",
    "VLOG", "VLOGS", "VLOGGER", "VLOGGERS", "SELFIE", "SELFIES",
    "EMOJI", "EMOJIS", "MEME", "MEMES", "PODCAST", "PODCASTS", "PODCASTER",
    "PODCASTING", "HASHTAG", "HASHTAGS", "APP", "APPS", "GAMER", "GAMERS",
    "NOOB", "NOOBS", "CHATBOT", "CHATBOTS", "ONLINE", "OFFLINE", "STREAM",
    "STREAMS", "STREAMER", "STREAMERS", "STREAMING", "SERVER", "SERVERS",
    "ADMIN", "ADMINS", "PIXEL", "PIXELS", "AVATAR", "AVATARS", "CRYPTO",
    "BOT", "BOTS", "LAPTOP", "LAPTOPS", "SMARTPHONE", "SMARTPHONES",
    "TABLET", "TABLETS", "ROUTER", "ROUTERS", "BROWSER", "BROWSERS",
    "DOWNLOAD", "DOWNLOADS", "UPLOAD", "UPLOADS", "USERNAME", "USERNAMES",
    "PASSWORD", "PASSWORDS", "DATABASE", "DATABASES", "SOFTWARE", "HARDWARE",
    "UPDATE", "UPDATES", "REBOOT", "REBOOTS", "EMAIL", "EMAILS", "WEBPAGE",
    "WEBPAGES", "INTERNET", "PLAYLIST", "PLAYLISTS", "SCREENSHOT",
    "SCREENSHOTS", "LIVESTREAM", "LIVESTREAMS", "CYBER", "TECH", "GEEK",
    "NERDS", "VIRAL", "TRENDING", "FOLLOWER", "FOLLOWERS", "UNFOLLOW",
    "BOOKMARK", "BOOKMARKS", "NOTIFICATION", "NOTIFICATIONS", "CLICKBAIT",
    "DARKMODE", "FIREWALL", "BACKUP", "BACKUPS", "CLOUD", "PLUGIN", "PLUGINS",
    "WIDGET", "WIDGETS", "CODING", "CODER", "CODERS", "DEBUG", "DEBUGGING",
    "PYTHON", "JAVASCRIPT", "TYPESCRIPT", "ANDROID", "IOS", "LINUX",
    "WINDOWS", "MACBOOK", "IPHONE", "IPAD", "GOOGLE", "YOUTUBE", "WHATSAPP",
    "TELEGRAM", "INSTAGRAM", "DISCORD", "TIKTOK", "NETFLIX", "SPOTIFY",
    "REDDIT", "GITHUB", "OPENAI", "CHATGPT", "GEMINI", "CLAUDE", "COPILOT",
    "PROMPT", "PROMPTS", "PROMPTING", "NEURAL", "TOKEN", "TOKENS",
    "VECTOR", "VECTORS", "DATASET", "DATASETS", "API", "APIS", "SDK", "SDKS",
    "DEPLOY", "DEPLOYED", "DEPLOYING", "DOCKER", "KUBERNETES", "DEVOPS",
    "BACKEND", "FRONTEND", "FULLSTACK", "CODEBASE", "REFACTOR", "HOTFIX",
    "UPTIME", "LATENCY", "BANDWIDTH", "CACHE", "CACHED", "CACHING",
    "BITCOIN", "ETHEREUM", "BLOCKCHAIN", "WALLET", "WALLETS", "AIRDROP",
    "MEMECOIN", "NFT", "NFTS", "DEFI", "WEBTHREE", "METAVERSE",
    "RESPAWN", "RESPAWNED", "HEADSHOT", "CLUTCH", "SPEEDRUN", "SPEEDRUNNER",
    "LEADERBOARD", "LEADERBOARDS", "NERF", "NERFED", "BUFF", "BUFFED",
    "TRYHARD", "AFK", "BRB", "LOL", "LMAO", "ROFL", "GOAT", "SLAY",
    "OKAY", "COOL", "CHILL", "VIBE", "VIBES", "VIBING", "TYPO", "TYPOS",
    "CRINGE", "CRINGEY", "FLEX", "FLEXING", "GHOSTED", "GHOSTING",
    "FOMO", "YOLO", "YEET", "SUS", "BRUH", "BESTIE", "BESTIES", "LOWKEY",
    "HIGHKEY", "SALTY", "TOXIC", "CLOUT", "DRIP", "SNACK", "CRUSH",
    "GLITCH", "GLITCHES", "GLITCHY", "LAGGY", "PING", "PINGED", "PINGING",
    "MUTE", "MUTED", "KICKED", "BANNED", "UNBAN", "UNBANNED", "REPLAY",
    "REMIX", "UNBOX", "UNBOXING", "UPVOTE", "UPVOTES", "DOWNVOTE",
    "DOWNVOTES", "SWIPE", "SWIPED", "SWIPING", "SCROLL", "SCROLLING",
    "REEL", "REELS", "SHORTS", "STORIES", "INFLUENCER", "INFLUENCERS",
    "SUBSCRIBER", "SUBSCRIBERS", "MOD", "MODS", "MODERATOR", "MODERATORS",
    "PINGPONG", "WORKOUT", "WORKOUTS", "SKINCARE", "SUNSCREEN", "BACKPACK",
    "HEADPHONE", "HEADPHONES", "EARBUDS", "CHARGER", "CHARGERS", "POWERBANK",
    "KEYCAP", "KEYCAPS", "TOUCHSCREEN", "WEBCAM", "WEBCAMS", "MICROPHONE",
    "CHECKOUT", "PAYWALL", "DASHBOARD", "DARKWEB", "PHISHING", "MALWARE",
    "SPYWARE", "RANSOMWARE", "VPN", "VPNS", "HTTPS", "URL", "URLS", "JPEG",
    "PNG", "GIF", "GIFS", "SVG", "JSON", "YAML", "HTML", "CSS",
    "COLOUR", "ZOMBIE", "MARVEL", "ROSTER", "CARROT", "CASTLE", "MONKEY",
    "DRAGON", "ARCHER", "PARCEL", "WALKER", "WORKED", "WARNER",
})

# Standalone in-memory dictionary set for ChainWord
CHAIN_WORDS: Set[str] = set()

# Precomputed indexes for O(1) start-word selection and fast constraint verification
_START_WORDS: List[str] = []
_WORDS_BY_START: Dict[str, List[str]] = {ch: [] for ch in string.ascii_uppercase}

_COMMON_CONSTRAINT_LETTERS: str = "EARIOSTNLCUDPMHGBFYWKV"


def is_valid_chain_word_format(raw: str) -> bool:
    """Returns True only for pure ASCII A-Z words of length 3..22."""
    return (
        CHAIN_MIN_WORD_LEN <= len(raw) <= CHAIN_MAX_WORD_LEN
        and raw.isascii()
        and raw.isalpha()
    )


def _rebuild_indexes() -> None:
    global _START_WORDS
    start_candidates: List[str] = []
    by_start: Dict[str, List[str]] = {ch: [] for ch in string.ascii_uppercase}

    for word in CHAIN_WORDS:
        first_ch = word[0]
        if first_ch in by_start:
            by_start[first_ch].append(word)
        if len(word) in (4, 5) and word[-1] in START_WORD_ENDINGS:
            start_candidates.append(word)

    _START_WORDS = start_candidates
    _WORDS_BY_START.clear()
    _WORDS_BY_START.update(by_start)


def _load_from_file_sync() -> Set[str]:
    words: Set[str] = set()
    with CHAIN_WORDS_FILE.open("r", encoding="utf-8") as fh:
        for line in fh:
            w = line.strip().upper()
            if is_valid_chain_word_format(w):
                words.add(w)
    return words


def _append_words_sync(new_words: List[str]) -> None:
    if not new_words:
        return
    CHAIN_WORDS_FILE.parent.mkdir(parents=True, exist_ok=True)
    needs_leading_newline = False
    if CHAIN_WORDS_FILE.exists() and CHAIN_WORDS_FILE.stat().st_size > 0:
        with CHAIN_WORDS_FILE.open("rb") as rf:
            rf.seek(-1, 2)
            needs_leading_newline = rf.read(1) != b"\n"
    with CHAIN_WORDS_FILE.open("a", encoding="utf-8", newline="\n") as fh:
        if needs_leading_newline:
            fh.write("\n")
        fh.write("\n".join(new_words))
        fh.write("\n")


def _build_and_save_sync(raw_text: str) -> Set[str]:
    words: Set[str] = set()
    for line in raw_text.splitlines():
        w = line.strip().upper()
        if is_valid_chain_word_format(w):
            words.add(w)
    for w in MODERN_COMMON_WORDS:
        if is_valid_chain_word_format(w):
            words.add(w)

    CHAIN_WORDS_FILE.parent.mkdir(parents=True, exist_ok=True)
    sorted_words = sorted(words)
    with CHAIN_WORDS_FILE.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(sorted_words))
        if sorted_words:
            fh.write("\n")
    return words


def _rewrite_file_sync(words_snapshot: Set[str]) -> None:
    CHAIN_WORDS_FILE.parent.mkdir(parents=True, exist_ok=True)
    sorted_words = sorted(words_snapshot)
    tmp_path = CHAIN_WORDS_FILE.with_suffix(".tmp")
    with tmp_path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(sorted_words))
        if sorted_words:
            fh.write("\n")
    tmp_path.replace(CHAIN_WORDS_FILE)


def _load_local_fallback_sync() -> Set[str]:
    """Read-only fallback to local word lists if online fetch fails."""
    words: Set[str] = set()
    if CHAIN_WORDS_FILE.exists() and CHAIN_WORDS_FILE.stat().st_size > 0:
        words.update(_load_from_file_sync())

    for w in MODERN_COMMON_WORDS:
        if is_valid_chain_word_format(w):
            words.add(w)

    # Check sibling ../word/words_*.json files (read-only) if available
    word_dir = Path(__file__).resolve().parents[3] / "word"
    if word_dir.is_dir():
        for json_path in sorted(word_dir.glob("words_*_letter.json")):
            try:
                raw_items = json.loads(json_path.read_text(encoding="utf-8"))
                if isinstance(raw_items, list):
                    for item in raw_items:
                        w = str(item).strip().upper()
                        if is_valid_chain_word_format(w):
                            words.add(w)
            except Exception as exc:
                logger.warning("Could not read fallback word file %s: %s", json_path, exc)
    return words


async def _fetch_words_alpha() -> str:
    timeout = aiohttp.ClientTimeout(total=8)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(WORDS_ALPHA_URL) as resp:
            resp.raise_for_status()
            return await resp.text(encoding="utf-8", errors="ignore")


async def init_chain_dictionary() -> int:
    """
    Loads CHAIN_WORDS from data/words_chain.txt if present (appending any missing
    MODERN_COMMON_WORDS); otherwise fetches dwyl/english-words words_alpha.txt once
    (strict 8s timeout), filters A-Z (len 3..22), merges MODERN_COMMON_WORDS, and saves it.
    Falls back cleanly to local word files if offline.
    """
    global CHAIN_WORDS

    if CHAIN_WORDS_FILE.exists() and CHAIN_WORDS_FILE.stat().st_size > 0:
        loaded = await asyncio.to_thread(_load_from_file_sync)
        missing_modern = sorted(
            w for w in MODERN_COMMON_WORDS
            if is_valid_chain_word_format(w) and w not in loaded
        )
        if missing_modern:
            loaded.update(missing_modern)
            await asyncio.to_thread(_append_words_sync, missing_modern)
            logger.info("Merged %d modern common words into %s.", len(missing_modern), CHAIN_WORDS_FILE)

        CHAIN_WORDS.clear()
        CHAIN_WORDS.update(loaded)
        _rebuild_indexes()
        logger.info("Loaded %d ChainWord words from %s.", len(CHAIN_WORDS), CHAIN_WORDS_FILE)
        return len(CHAIN_WORDS)

    logger.info("data/words_chain.txt not found. Fetching ChainWord dictionary (timeout=8s)...")
    try:
        raw_text = await asyncio.wait_for(_fetch_words_alpha(), timeout=8)
        loaded = await asyncio.to_thread(_build_and_save_sync, raw_text)
        CHAIN_WORDS.clear()
        CHAIN_WORDS.update(loaded)
        _rebuild_indexes()
        logger.info("Built and cached %d ChainWord words to %s.", len(CHAIN_WORDS), CHAIN_WORDS_FILE)
        return len(CHAIN_WORDS)
    except Exception as exc:
        logger.warning("ChainWord dictionary download failed (%s); falling back to local word files.", exc)
        fallback = await asyncio.to_thread(_load_local_fallback_sync)
        if fallback:
            CHAIN_WORDS.clear()
            CHAIN_WORDS.update(fallback)
            _rebuild_indexes()
            logger.info("Loaded %d ChainWord fallback words from local files.", len(CHAIN_WORDS))
        return len(CHAIN_WORDS)


def get_random_start_word() -> Optional[str]:
    """Picks a random 4- or 5-letter word from CHAIN_WORDS ending in S,T,R,E,N,P,C,M,D,L."""
    if _START_WORDS:
        return random.choice(_START_WORDS)
    fallback_45 = [w for w in CHAIN_WORDS if len(w) in (4, 5)]
    if fallback_45:
        return random.choice(fallback_45)
    if CHAIN_WORDS:
        return random.choice(tuple(CHAIN_WORDS))
    return None


def add_chain_word(raw_word: str) -> Tuple[bool, str]:
    """Adds a word to CHAIN_WORDS and data/words_chain.txt."""
    word = raw_word.strip().upper()
    if not is_valid_chain_word_format(word):
        return False, "Word must be pure A-Z letters with length 3 to 22."
    if word in CHAIN_WORDS:
        return False, f"<code>{word}</code> is already in the ChainWord dictionary."

    CHAIN_WORDS.add(word)
    _WORDS_BY_START.setdefault(word[0], []).append(word)
    if len(word) in (4, 5) and word[-1] in START_WORD_ENDINGS:
        _START_WORDS.append(word)

    _append_words_sync([word])
    return True, f"✅ Added <code>{word}</code> to ChainWord dictionary ({len(CHAIN_WORDS):,} words)."


def remove_chain_word(raw_word: str) -> Tuple[bool, str]:
    """Removes a word from CHAIN_WORDS and rewrites data/words_chain.txt."""
    word = raw_word.strip().upper()
    if not is_valid_chain_word_format(word):
        return False, "Word must be pure A-Z letters with length 3 to 22."
    if word not in CHAIN_WORDS:
        return False, f"⚠️ <code>{word}</code> is not in the ChainWord dictionary."

    CHAIN_WORDS.discard(word)
    _rebuild_indexes()
    _rewrite_file_sync(CHAIN_WORDS)
    return True, f"🗑️ Removed <code>{word}</code> from ChainWord dictionary ({len(CHAIN_WORDS):,} words)."


def has_playable_word(
    start_letter: str,
    min_len: int,
    used_words: Set[str],
    banned_letter: Optional[str] = None,
    required_letter: Optional[str] = None,
) -> bool:
    """Returns True if at least one unused valid word matches the given constraints."""
    for w in _WORDS_BY_START.get(start_letter, []):
        if len(w) < min_len or w in used_words:
            continue
        if banned_letter and banned_letter in w:
            continue
        if required_letter and required_letter not in w:
            continue
        return True
    return False


def pick_playable_banned_letter(start_letter: str, min_len: int, used_words: Set[str]) -> Optional[str]:
    """Picks a banned letter (!= start_letter) that leaves valid words in CHAIN_WORDS, or None."""
    pool = [ch for ch in _COMMON_CONSTRAINT_LETTERS if ch != start_letter]
    random.shuffle(pool)
    candidates = _WORDS_BY_START.get(start_letter, [])

    for letter in pool:
        for w in candidates:
            if len(w) >= min_len and letter not in w and w not in used_words:
                return letter

    other = [ch for ch in string.ascii_uppercase if ch != start_letter and ch not in pool]
    random.shuffle(other)
    for letter in other:
        for w in candidates:
            if len(w) >= min_len and letter not in w and w not in used_words:
                return letter

    return None


def pick_playable_required_letter(start_letter: str, min_len: int, used_words: Set[str]) -> Optional[str]:
    """Picks a required letter that has at least one valid word in CHAIN_WORDS, or None."""
    pool = list(_COMMON_CONSTRAINT_LETTERS)
    random.shuffle(pool)
    candidates = _WORDS_BY_START.get(start_letter, [])

    for letter in pool:
        for w in candidates:
            if len(w) >= min_len and letter in w and w not in used_words:
                return letter

    other = [ch for ch in string.ascii_uppercase if ch not in pool]
    random.shuffle(other)
    for letter in other:
        for w in candidates:
            if len(w) >= min_len and letter in w and w not in used_words:
                return letter

    return None
