import logging
import os
import secrets
from datetime import datetime
from pathlib import Path

import aiosqlite

from app.models import TranslationRecord

logger = logging.getLogger(__name__)

DATABASE_PATH = os.getenv("DATABASE_PATH", str(Path(__file__).parent.parent / "data" / "translations.db"))


async def init_db():
    db_dir = os.path.dirname(DATABASE_PATH)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    async with aiosqlite.connect(DATABASE_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS translations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT UNIQUE NOT NULL,
                original_url TEXT NOT NULL,
                source_lang TEXT NOT NULL,
                target_lang TEXT NOT NULL,
                original_title TEXT,
                translated_title TEXT,
                translated_html TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_slug ON translations(slug)"
        )
        await db.commit()


async def generate_slug() -> str:
    for _ in range(10):
        slug = secrets.token_urlsafe(6)
        async with aiosqlite.connect(DATABASE_PATH) as db:
            cursor = await db.execute(
                "SELECT 1 FROM translations WHERE slug = ?", (slug,)
            )
            if await cursor.fetchone() is None:
                return slug
    raise RuntimeError("Could not generate unique slug")


async def save_translation(
    slug: str,
    original_url: str,
    source_lang: str,
    target_lang: str,
    original_title: str | None,
    translated_title: str | None,
    translated_html: str,
) -> None:
    async with aiosqlite.connect(DATABASE_PATH) as db:
        await db.execute(
            """
            INSERT INTO translations
                (slug, original_url, source_lang, target_lang,
                 original_title, translated_title, translated_html)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (slug, original_url, source_lang, target_lang,
             original_title, translated_title, translated_html),
        )
        await db.commit()


async def get_translation(slug: str) -> TranslationRecord | None:
    async with aiosqlite.connect(DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM translations WHERE slug = ?", (slug,)
        )
        row = await cursor.fetchone()
        if row is None:
            return None
        return TranslationRecord(
            id=row["id"],
            slug=row["slug"],
            original_url=row["original_url"],
            source_lang=row["source_lang"],
            target_lang=row["target_lang"],
            original_title=row["original_title"],
            translated_title=row["translated_title"],
            translated_html=row["translated_html"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )
