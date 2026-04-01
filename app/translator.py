import asyncio
import logging
import os

import nh3
from bs4 import BeautifulSoup, NavigableString
from openai import AsyncOpenAI

from app.models import LANGUAGE_MAP

logger = logging.getLogger(__name__)

BERGET_API_KEY = os.getenv("BERGET_API_KEY", "")
BERGET_BASE_URL = os.getenv("BERGET_BASE_URL", "https://api.berget.ai/v1")
PRIMARY_MODEL = os.getenv("BERGET_MODEL", "mistralai/Mistral-Small-4-119B-2603")
FALLBACK_MODEL = os.getenv("BERGET_FALLBACK_MODEL", "meta-llama/Llama-3.3-70B-Instruct")

_client: AsyncOpenAI | None = None
_semaphore = asyncio.Semaphore(3)

LLM_TIMEOUT = 60  # seconds per chunk
MAX_HTML_SIZE = 1_000_000  # 1 MB
MAX_CHUNKS = 100

ALLOWED_TAGS = {
    "p", "br", "strong", "b", "em", "i", "u", "s",
    "h1", "h2", "h3", "h4", "h5", "h6",
    "ul", "ol", "li", "dl", "dt", "dd",
    "blockquote", "pre", "code",
    "a", "img", "figure", "figcaption",
    "table", "thead", "tbody", "tfoot", "tr", "th", "td", "caption",
    "div", "span", "section", "article",
    "sup", "sub", "mark", "small", "abbr", "time",
    "video", "source", "iframe",
}

ALLOWED_ATTRIBUTES = {
    "*": {"class", "id", "lang", "dir", "title", "style"},
    "a": {"href", "target", "rel"},
    "img": {"src", "alt", "width", "height", "loading", "srcset"},
    "iframe": {"src", "width", "height", "frameborder", "allow", "allowfullscreen", "loading", "style"},
    "video": {"src", "controls", "width", "height", "poster", "preload", "style"},
    "source": {"src", "type"},
    "td": {"colspan", "rowspan"},
    "th": {"colspan", "rowspan", "scope"},
    "time": {"datetime"},
    "blockquote": {"cite"},
    "ol": {"start", "type"},
    "abbr": {"title"},
}


def _get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        if not BERGET_API_KEY:
            raise RuntimeError(
                "BERGET_API_KEY environment variable is required. "
                "Copy .env.example to .env and add your key."
            )
        _client = AsyncOpenAI(base_url=BERGET_BASE_URL, api_key=BERGET_API_KEY)
    return _client


def chunk_html(html: str, max_chars: int = 3000) -> list[str]:
    """Split HTML into chunks at element boundaries."""
    soup = BeautifulSoup(html, "html.parser")
    chunks = []
    current_parts = []
    current_len = 0

    for child in soup.children:
        if isinstance(child, NavigableString) and not child.strip():
            continue

        part = str(child)
        part_len = len(part)

        if current_parts and current_len + part_len > max_chars:
            chunks.append("".join(current_parts))
            current_parts = []
            current_len = 0

        current_parts.append(part)
        current_len += part_len

    if current_parts:
        chunks.append("".join(current_parts))

    return [c for c in chunks if c.strip()]


def sanitize_html(html: str) -> str:
    """Sanitize HTML using nh3 allowlist-based cleaner."""
    return nh3.clean(
        html,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener noreferrer",
    )


def _build_system_prompt(source_lang: str, target_lang: str) -> str:
    source_name = LANGUAGE_MAP.get(source_lang, source_lang)
    target_name = LANGUAGE_MAP.get(target_lang, target_lang)
    return (
        f"You are a professional translator specializing in {source_name} to {target_name} translation. "
        f"Translate the HTML content provided by the user.\n\n"
        f"Rules:\n"
        f"- Translate ONLY the human-readable text content between HTML tags\n"
        f"- Preserve ALL HTML tags exactly as they are (<p>, <h1>, <a>, <ul>, <li>, <img>, etc.)\n"
        f"- Preserve all HTML attributes (href, src, class, id, style, etc.) unchanged\n"
        f"- Do not add, remove, or modify any HTML tags or attributes\n"
        f"- Do not translate URLs in href or src attributes\n"
        f"- Do not translate proper nouns, brand names, or technical terms commonly left untranslated\n"
        f"- Maintain the original tone, register, and style\n"
        f"- Return ONLY the translated HTML fragment, with no additional text, explanations, or markdown formatting"
    )


async def translate_chunk(chunk: str, source_lang: str, target_lang: str) -> str:
    """Translate a single HTML chunk via the LLM API."""
    client = _get_client()
    system_prompt = _build_system_prompt(source_lang, target_lang)

    async with _semaphore:
        for model in [PRIMARY_MODEL, FALLBACK_MODEL]:
            try:
                response = await asyncio.wait_for(
                    client.chat.completions.create(
                        model=model,
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": chunk},
                        ],
                        temperature=0.3,
                        max_tokens=4096,
                    ),
                    timeout=LLM_TIMEOUT,
                )
                result = response.choices[0].message.content.strip()
                # Strip markdown code fences if the LLM wraps output
                if result.startswith("```html"):
                    result = result[7:]
                if result.startswith("```"):
                    result = result[3:]
                if result.endswith("```"):
                    result = result[:-3]
                return result.strip()
            except asyncio.TimeoutError:
                logger.warning("Model %s timed out after %ds", model, LLM_TIMEOUT)
                if model == FALLBACK_MODEL:
                    raise RuntimeError("Translation timed out on all models")
            except Exception as e:
                if model == FALLBACK_MODEL:
                    raise
                logger.warning(
                    "Primary model %s failed, trying fallback: %s", model, e
                )

    raise RuntimeError("Translation failed on all models")


async def translate_html(
    html: str, source_lang: str, target_lang: str
) -> tuple[str | None, str]:
    """Translate full HTML content.

    Returns (translated_title, translated_html).
    """
    if len(html) > MAX_HTML_SIZE:
        raise ValueError("Article content is too large to translate")

    chunks = chunk_html(html)
    if not chunks:
        raise ValueError("No content to translate")
    if len(chunks) > MAX_CHUNKS:
        raise ValueError("Article is too long to translate")

    translated_chunks = await asyncio.gather(
        *[translate_chunk(c, source_lang, target_lang) for c in chunks]
    )

    sanitized = [sanitize_html(c) for c in translated_chunks]
    translated_html = "\n".join(sanitized)

    # Extract title from first heading
    soup = BeautifulSoup(translated_html, "html.parser")
    heading = soup.find(["h1", "h2"])
    translated_title = heading.get_text(strip=True) if heading else None

    return translated_title, translated_html
