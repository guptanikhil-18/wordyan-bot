import asyncio
import json
from pathlib import Path
from database.connection import init_db, get_db_pool

WORD_DIR = Path(__file__).resolve().parent.parent / "word"
FILES = {
    4: WORD_DIR / "words_4_letter.json",
    5: WORD_DIR / "words_5_letter.json",
    6: WORD_DIR / "words_6_letter.json",
}

async def main():
    await init_db()
    pool = await get_db_pool() if asyncio.iscoroutinefunction(get_db_pool) else get_db_pool()

    rows = []
    for length, path in FILES.items():
        if not path.exists():
            print(f"Missing file: {path}")
            continue
        words = json.loads(path.read_text(encoding="utf-8"))
        seen = set()
        for raw in words:
            w = str(raw).strip().upper()
            if len(w) == length and w.isalpha() and w.isascii() and w not in seen:
                seen.add(w)
                rows.append((w, length, True, True))
        print(f"{length}-letter loaded: {len(seen)} words")

    async with pool.acquire() as conn:
        await conn.executemany(
            """
            INSERT INTO playword_words (word, word_length, is_guess_allowed, is_target_allowed)
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (word) DO NOTHING
            """,
            rows,
        )
        total = await conn.fetchval("SELECT COUNT(*) FROM playword_words")
        print(f"Done! Total words in Neon DB: {total}")

    await pool.close()

if __name__ == "__main__":
    asyncio.run(main())