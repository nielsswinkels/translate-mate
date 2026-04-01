from datetime import datetime
from pydantic import BaseModel, HttpUrl, field_validator


FAVORITE_LANGUAGES = [
    ("nl", "Dutch"),
    ("en", "English"),
    ("sv", "Swedish"),
]

ALL_LANGUAGES = [
    ("ar", "Arabic"),
    ("bg", "Bulgarian"),
    ("zh", "Chinese"),
    ("cs", "Czech"),
    ("da", "Danish"),
    ("nl", "Dutch"),
    ("en", "English"),
    ("et", "Estonian"),
    ("fi", "Finnish"),
    ("fr", "French"),
    ("de", "German"),
    ("el", "Greek"),
    ("hi", "Hindi"),
    ("hu", "Hungarian"),
    ("id", "Indonesian"),
    ("it", "Italian"),
    ("ja", "Japanese"),
    ("ko", "Korean"),
    ("lv", "Latvian"),
    ("lt", "Lithuanian"),
    ("no", "Norwegian"),
    ("pl", "Polish"),
    ("pt", "Portuguese"),
    ("ro", "Romanian"),
    ("ru", "Russian"),
    ("sk", "Slovak"),
    ("sl", "Slovenian"),
    ("es", "Spanish"),
    ("sv", "Swedish"),
    ("th", "Thai"),
    ("tr", "Turkish"),
    ("uk", "Ukrainian"),
    ("vi", "Vietnamese"),
]

# Dict for quick lookups
LANGUAGE_MAP = {code: name for code, name in ALL_LANGUAGES}


class TranslateRequest(BaseModel):
    url: HttpUrl
    source_lang: str = "nl"
    target_lang: str = "sv"

    @field_validator("url")
    @classmethod
    def validate_url_length(cls, v):
        if len(str(v)) > 2048:
            raise ValueError("URL is too long (max 2048 characters)")
        return v


class TranslateResponse(BaseModel):
    slug: str
    url: str
    original_url: str
    title: str


class TranslationRecord(BaseModel):
    id: int
    slug: str
    original_url: str
    source_lang: str
    target_lang: str
    original_title: str | None
    translated_title: str | None
    translated_html: str
    created_at: datetime
