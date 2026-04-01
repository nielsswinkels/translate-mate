# Translate Mate

A self-hosted web app that translates articles/webpages and provides shareable URLs for the translated version. Powered by LLM translation via [Berget.ai](https://berget.ai).

## Quick Start

1. **Clone and configure:**
   ```bash
   git clone https://github.com/nielsswinkels/translate-mate.git
   cd translate-mate
   cp .env.example .env
   ```

2. **Add your Berget.ai API key** to `.env`:
   ```
   BERGET_API_KEY=your-api-key-here
   ```

3. **Run with Docker:**
   ```bash
   docker compose up --build
   ```

4. **Open** http://localhost:8000

## How It Works

1. Paste an article URL and select source/target languages
2. The app extracts the article content (text, images, videos)
3. Content is translated via Berget.ai's LLM API
4. You get a shareable link (`/t/<slug>`) anyone can visit

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `BERGET_API_KEY` | *(required)* | Your Berget.ai API key |
| `BERGET_BASE_URL` | `https://api.berget.ai/v1` | API base URL |
| `BERGET_MODEL` | `mistralai/Mistral-Small-4-119B-2603` | Primary translation model |
| `BERGET_FALLBACK_MODEL` | `meta-llama/Llama-3.3-70B-Instruct` | Fallback model |
| `DATABASE_PATH` | `data/translations.db` | SQLite database path |
| `BASE_URL` | `http://localhost:8000` | Base URL for shareable links |

## Local Development

```bash
python -m venv .venv
.venv\Scripts\activate       # Windows
# source .venv/bin/activate  # Linux/Mac
pip install -r requirements.txt
cp .env.example .env
# Edit .env with your API key
uvicorn app.main:app --reload
```

## API

```bash
curl -X POST http://localhost:8000/translate \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com/article", "source_lang": "nl", "target_lang": "sv"}'
```

Response:
```json
{
  "slug": "abc123XY",
  "url": "http://localhost:8000/t/abc123XY",
  "original_url": "https://example.com/article",
  "title": "Translated Article Title"
}
```
