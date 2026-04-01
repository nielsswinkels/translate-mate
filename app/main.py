import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

load_dotenv()

from app import database, extractor, translator
from app.models import (
    FAVORITE_LANGUAGES,
    ALL_LANGUAGES,
    LANGUAGE_MAP,
    TranslateRequest,
    TranslateResponse,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

BASE_URL = os.getenv("BASE_URL", "http://localhost:8000").rstrip("/")

limiter = Limiter(key_func=get_remote_address)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: https:; "
            "frame-src https://www.youtube.com https://www.youtube-nocookie.com "
            "https://player.vimeo.com https://www.dailymotion.com; "
            "object-src 'none'; "
            "base-uri 'self'"
        )
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not os.getenv("BERGET_API_KEY"):
        logger.error("BERGET_API_KEY is not set. Translation will fail.")
    await database.init_db()
    yield


app = FastAPI(title="Translate Mate", lifespan=lifespan)
app.state.limiter = limiter
app.add_middleware(SecurityHeadersMiddleware)

templates_dir = Path(__file__).parent / "templates"
templates = Jinja2Templates(directory=str(templates_dir))


@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(request: Request, exc: RateLimitExceeded):
    return JSONResponse(
        status_code=429,
        content={"detail": "Too many requests. Please wait before trying again."},
    )


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "favorite_languages": FAVORITE_LANGUAGES,
            "all_languages": ALL_LANGUAGES,
        },
    )


@app.post("/translate", response_model=TranslateResponse)
@limiter.limit("10/minute")
async def translate(request: Request, req: TranslateRequest):
    url = str(req.url)

    if req.source_lang not in LANGUAGE_MAP:
        raise HTTPException(status_code=422, detail="Invalid source language selected")
    if req.target_lang not in LANGUAGE_MAP:
        raise HTTPException(status_code=422, detail="Invalid target language selected")
    if req.source_lang == req.target_lang:
        raise HTTPException(status_code=422, detail="Source and target language must be different")

    try:
        title, html_content = await extractor.fetch_and_extract(url)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    try:
        translated_title, translated_html = await translator.translate_html(
            html_content, req.source_lang, req.target_lang
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception:
        logger.exception("Translation failed")
        raise HTTPException(
            status_code=502,
            detail="Translation service is temporarily unavailable. Please try again later.",
        )

    slug = await database.generate_slug()
    await database.save_translation(
        slug=slug,
        original_url=url,
        source_lang=req.source_lang,
        target_lang=req.target_lang,
        original_title=title,
        translated_title=translated_title,
        translated_html=translated_html,
    )

    return TranslateResponse(
        slug=slug,
        url=f"{BASE_URL}/t/{slug}",
        original_url=url,
        title=translated_title or title or "Translated article",
    )


@app.get("/t/{slug}", response_class=HTMLResponse)
async def view_translation(request: Request, slug: str):
    record = await database.get_translation(slug)
    if record is None:
        raise HTTPException(status_code=404, detail="Translation not found")

    source_name = LANGUAGE_MAP.get(record.source_lang, record.source_lang)
    target_name = LANGUAGE_MAP.get(record.target_lang, record.target_lang)

    return templates.TemplateResponse(
        "translated.html",
        {
            "request": request,
            "record": record,
            "source_name": source_name,
            "target_name": target_name,
        },
    )
