# LSE Movers (Marketstack)

Read-only local visualization of LSE stocks moving more than a threshold (default 10%) based on Marketstack EOD close data.

## Prerequisites
- Python 3.10+
- Node 18+
- Marketstack API key

## Backend
```bash
cd /Users/james.donlevy/Codex/Codex-Test/lse-movers/backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env and add your MARKETSTACK_ACCESS_KEY
uvicorn main:app --reload --port 8000
```

## Frontend
```bash
cd /Users/james.donlevy/Codex/Codex-Test/lse-movers/frontend
npm install
npm run dev
```

Then open `http://localhost:5173`.

## Notes
- Uses Marketstack EOD close data for the latest trading day and the previous trading day. This is not real-time intraday data.
- Manual refresh is required to pull fresh data.
- No trading endpoints are used or exposed.
- Marketstack endpoints are limited to 100 symbols per request. The backend paginates tickers and caps usage with `MARKETSTACK_MAX_SYMBOLS` (default 500) to reduce API usage.
