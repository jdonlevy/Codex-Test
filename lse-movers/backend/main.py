import os
import datetime as dt
from typing import Dict, List, Optional, Tuple

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from dotenv import load_dotenv

load_dotenv()

MARKETSTACK_BASE_URL = os.getenv("MARKETSTACK_BASE_URL", "https://api.marketstack.com/v2")
MARKETSTACK_ACCESS_KEY = os.getenv("MARKETSTACK_ACCESS_KEY")
MAX_SYMBOLS = int(os.getenv("MARKETSTACK_MAX_SYMBOLS", "500"))

DEFAULT_EXCHANGE = "XLON"  # LSE MIC

CACHE: Dict[str, object] = {
    "as_of": None,
    "latest_date": None,
    "previous_date": None,
    "exchange": None,
    "threshold": None,
    "symbols_used": None,
    "universe_size": None,
    "items": [],
}

app = FastAPI(title="LSE Movers")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _require_key() -> str:
    if not MARKETSTACK_ACCESS_KEY:
        raise HTTPException(status_code=500, detail="MARKETSTACK_ACCESS_KEY is not set")
    return MARKETSTACK_ACCESS_KEY


def _parse_date(value: str) -> dt.date:
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00")).date()


def _previous_trading_date(latest_date: dt.date) -> Optional[dt.date]:
    # Try walking back up to 7 days to find the last trading date.
    for i in range(1, 8):
        candidate = latest_date - dt.timedelta(days=i)
        if candidate.weekday() < 5:
            return candidate
    return None


def _fetch_exchange_tickers(client: httpx.Client, exchange: str) -> List[str]:
    endpoint = f"/exchanges/{exchange}/tickers"
    params = {"access_key": _require_key()}
    tickers: List[str] = []
    limit = 1000
    offset = 0

    while True:
        params.update({"limit": limit, "offset": offset})
        resp = client.get(f"{MARKETSTACK_BASE_URL}{endpoint}", params=params, timeout=60)
        if resp.status_code >= 400:
            _raise_marketstack_error(resp)
        data = resp.json()
        page = data.get("data", [])
        for row in page:
            if isinstance(row, str):
                tickers.append(row)
                continue
            if isinstance(row, dict):
                symbol = row.get("symbol")
                if symbol:
                    tickers.append(symbol)

        pagination = data.get("pagination") or {}
        count = pagination.get("count", len(page))
        total = pagination.get("total", len(tickers))
        offset = pagination.get("offset", 0) + count
        if offset >= total or not page:
            break

    return tickers


def _fetch_eod_for_symbols(
    client: httpx.Client,
    symbols: List[str],
    date: Optional[dt.date] = None,
    latest: bool = False,
) -> List[Dict[str, object]]:
    if latest:
        endpoint = "/eod/latest"
    else:
        if not date:
            raise ValueError("date is required when latest=False")
        endpoint = f"/eod/{date.isoformat()}"

    params = {
        "access_key": _require_key(),
        "symbols": ",".join(symbols),
    }

    resp = client.get(f"{MARKETSTACK_BASE_URL}{endpoint}", params=params, timeout=60)
    if resp.status_code >= 400:
        _raise_marketstack_error(resp)
    data = resp.json()
    return data.get("data", [])


def _raise_marketstack_error(resp: httpx.Response) -> None:
    detail = resp.text
    try:
        payload = resp.json()
        error = payload.get("error") if isinstance(payload, dict) else None
        if error:
            message = error.get("message") or "Marketstack request failed"
            context = error.get("context")
            if context:
                detail = f"{message}. Context: {context}"
            else:
                detail = message
    except ValueError:
        pass
    raise HTTPException(status_code=502, detail=f"Marketstack error ({resp.status_code}): {detail}")


def _build_movers(
    exchange: str,
    threshold: float,
) -> Tuple[List[Dict[str, object]], dt.date, dt.date, int, int]:
    with httpx.Client() as client:
        tickers = _fetch_exchange_tickers(client, exchange)
        universe_size = len(tickers)
        if not tickers:
            raise HTTPException(status_code=502, detail="No tickers returned for exchange")
        if MAX_SYMBOLS > 0:
            tickers = tickers[:MAX_SYMBOLS]
        symbols_used = len(tickers)

        latest_rows: List[Dict[str, object]] = []
        for i in range(0, symbols_used, 100):
            batch = tickers[i : i + 100]
            latest_rows.extend(_fetch_eod_for_symbols(client, batch, latest=True))

        if not latest_rows:
            raise HTTPException(status_code=502, detail="No latest EOD data returned")

        latest_date = _parse_date(latest_rows[0]["date"])
        previous_date = _previous_trading_date(latest_date)
        if not previous_date:
            raise HTTPException(status_code=502, detail="Could not resolve previous trading date")
        previous_rows: List[Dict[str, object]] = []
        for i in range(0, symbols_used, 100):
            batch = tickers[i : i + 100]
            previous_rows.extend(_fetch_eod_for_symbols(client, batch, date=previous_date))

    latest_by_symbol = {row["symbol"]: row for row in latest_rows}
    previous_by_symbol = {row["symbol"]: row for row in previous_rows}

    movers: List[Dict[str, object]] = []
    for symbol, latest in latest_by_symbol.items():
        previous = previous_by_symbol.get(symbol)
        if not previous:
            continue
        prev_close = previous.get("close")
        latest_close = latest.get("close")
        if prev_close in (None, 0) or latest_close is None:
            continue
        change_pct = ((latest_close - prev_close) / prev_close) * 100
        if abs(change_pct) < threshold:
            continue
        movers.append(
            {
                "symbol": symbol,
                "name": latest.get("name"),
                "exchange": exchange,
                "latest_close": latest_close,
                "previous_close": prev_close,
                "change_pct": change_pct,
                "latest_date": latest_date.isoformat(),
                "previous_date": previous_date.isoformat(),
            }
        )

    movers.sort(key=lambda item: abs(item["change_pct"]), reverse=True)
    return movers, latest_date, previous_date, symbols_used, universe_size


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/refresh")
def refresh(
    exchange: str = Query(DEFAULT_EXCHANGE),
    threshold: float = Query(10.0),
):
    movers, latest_date, previous_date, symbols_used, universe_size = _build_movers(
        exchange, threshold
    )
    CACHE.update(
        {
            "as_of": dt.datetime.utcnow().isoformat() + "Z",
            "latest_date": latest_date.isoformat(),
            "previous_date": previous_date.isoformat(),
            "exchange": exchange,
            "threshold": threshold,
            "symbols_used": symbols_used,
            "universe_size": universe_size,
            "items": movers,
        }
    )
    return {
        "status": "refreshed",
        "count": len(movers),
        "symbols_used": symbols_used,
        "universe_size": universe_size,
    }


@app.get("/api/movers")
def movers(
    exchange: str = Query(DEFAULT_EXCHANGE),
    threshold: float = Query(10.0),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    refresh: bool = Query(False),
):
    cache_match = (
        CACHE.get("items")
        and CACHE.get("exchange") == exchange
        and CACHE.get("threshold") == threshold
    )

    if refresh or not cache_match:
        movers_list, latest_date, previous_date, symbols_used, universe_size = _build_movers(
            exchange, threshold
        )
        CACHE.update(
            {
                "as_of": dt.datetime.utcnow().isoformat() + "Z",
                "latest_date": latest_date.isoformat(),
                "previous_date": previous_date.isoformat(),
                "exchange": exchange,
                "threshold": threshold,
                "symbols_used": symbols_used,
                "universe_size": universe_size,
                "items": movers_list,
            }
        )

    items: List[Dict[str, object]] = CACHE.get("items", [])
    total = len(items)
    start = (page - 1) * page_size
    end = start + page_size

    return JSONResponse(
        {
            "as_of": CACHE.get("as_of"),
            "exchange": exchange,
            "threshold": threshold,
            "latest_date": CACHE.get("latest_date"),
            "previous_date": CACHE.get("previous_date"),
            "symbols_used": CACHE.get("symbols_used"),
            "universe_size": CACHE.get("universe_size"),
            "page": page,
            "page_size": page_size,
            "total": total,
            "items": items[start:end],
        }
    )
