"""Bounded local disclosure input and causal-neutral 15-minute price research.

No fetcher, scraped data, attribution, trade fills, or trading decisions.
"""
import json
import math
import re
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from statistics import median
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

UTC = timezone.utc
TR = ZoneInfo("Europe/Istanbul")
BAR = timedelta(minutes=15)
VERSION = "BIST_EVENT_CONTEXT_V1"
TICKER = re.compile(r"[A-Z][A-Z0-9]{1,9}\.IS")
TOKEN = re.compile(r"[A-Za-z0-9_.:-]{1,100}")
KAP_PATH = re.compile(r"/(?:tr|en)/[Bb]ildirim/[0-9]+")
PATTERNS = ("INTRADAY_OPEN_GAP", "SAME_SLOT_TURNOVER_SHOCK")
MAX_INPUT = 512 * 1024
MAX_EVENTS = 1000


def _clock(value):
    dt = datetime.fromisoformat(value) if isinstance(value, str) else value
    if not isinstance(dt, datetime) or dt.utcoffset() is None:
        raise ValueError("timezone-aware timestamp required")
    return dt.astimezone(UTC)


def _day(t):
    return t.astimezone(TR).date()


def _hash(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def load_disclosures(path, *, asof):
    """Validate an explicitly supplied local file; never backdate ingestion.

    JSON array records contain ticker, event_id, category, published_at,
    first_seen (or observed_at), source_url. A malformed record quarantines the
    snapshot. Results are internal: do not publish IDs or URLs by default.
    """
    asof = _clock(asof)
    if path is None:
        return {}
    with Path(path).open("rb") as f:
        raw = f.read(MAX_INPUT + 1)
    if len(raw) > MAX_INPUT:
        raise ValueError("disclosure input capacity")
    rows = json.loads(raw)
    if not isinstance(rows, list) or len(rows) > MAX_EVENTS:
        raise ValueError("disclosure input must be a bounded JSON array")
    result, known = {}, {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("invalid disclosure record")
        ticker, event_id, category = (row.get(k) for k in ("ticker", "event_id", "category"))
        if any(not isinstance(x, str) for x in (ticker, event_id, category)) or not (
            TICKER.fullmatch(ticker) and TOKEN.fullmatch(event_id) and TOKEN.fullmatch(category)
        ):
            raise ValueError("invalid disclosure identity")
        published = _clock(row.get("published_at"))
        seen = _clock(row.get("first_seen", row.get("observed_at")))
        if "first_seen" in row and "observed_at" in row and _clock(row["observed_at"]) != seen:
            raise ValueError("conflicting disclosure observation clocks")
        if not published <= seen <= asof:
            raise ValueError("invalid or future disclosure clock")
        src = row.get("source_url")
        if not isinstance(src, str):
            raise ValueError("invalid KAP disclosure URL")
        url = urlsplit(src)
        if (
            url.scheme != "https" or url.netloc not in ("www.kap.org.tr", "kap.org.tr")
            or url.query or url.fragment or not KAP_PATH.fullmatch(url.path)
        ):
            raise ValueError("invalid KAP disclosure URL")
        canonical = {"ticker": ticker, "event_id": event_id, "category": category,
                     "published_at": published.isoformat(), "first_seen": seen.isoformat(),
                     "source_url": src, "attribution": "NOT_ESTABLISHED"}
        identity = (ticker, event_id)
        if identity in known:
            if known[identity] != canonical:
                raise ValueError("conflicting disclosure identity")
            continue
        known[identity] = canonical
        result.setdefault(ticker, []).append(canonical)
    for events in result.values():
        events.sort(key=lambda e: (e["first_seen"], e["event_id"]))
    return result


def _valid(row, allow_zero_volume=False):
    if not isinstance(row, (tuple, list)) or len(row) != 5:
        return False
    o, h, l, c, v = row
    return (all(type(x) in (int, float) and math.isfinite(x) for x in row) and
            0 < l <= min(o,c) <= max(o,c) <= h and (v >= 0 if allow_zero_volume else v > 0))


def price_context(bars, *, asof):
    """Latest confirmed 15m bar only; descriptive and not linked to disclosures."""
    asof = _clock(asof)
    completed = [(t, r) for t, r in sorted(bars.items())
                 if t + BAR <= asof and _valid(r)]
    if not completed:
        return []
    t, r = completed[-1]
    if _day(t) != _day(asof) or asof-(t+BAR) >= BAR:
        return []
    patterns = []
    prev = bars.get(t-BAR)
    if _day(t-BAR)==_day(t) and _valid(prev):
        gap_bps = 10_000 * (r[0] / prev[3] - 1)
        if abs(gap_bps) >= 100:
            patterns.append(("INTRADAY_OPEN_GAP", gap_bps))
    clock = t.astimezone(TR).time()
    prior = [row[3]*row[4] for ts,row in completed[:-1]
             if _day(ts) < _day(t) and ts.astimezone(TR).time() == clock]
    if len(prior) >= 8:
        multiple = r[3]*r[4] / median(prior[-15:])
        if multiple >= 3:
            patterns.append(("SAME_SLOT_TURNOVER_SHOCK",multiple))
    return [{"pattern": name, "signal_bar": t.astimezone(UTC).isoformat(),
             "value": round(value,6), "attribution": "NOT_ESTABLISHED"}
            for name,value in patterns]


def register_price_event(ticker, pattern, *, first_seen):
    """Freeze first observation. Re-scans of the same symbol/pattern/bar share ID."""
    seen = _clock(first_seen)
    signal = _clock(pattern.get("signal_bar"))
    name = pattern.get("pattern")
    value = pattern.get("value")
    if (not isinstance(ticker,str) or not TICKER.fullmatch(ticker) or name not in PATTERNS
        or type(value) not in (int,float) or not math.isfinite(value)
        or not timedelta(0) <= seen-(signal+BAR) < BAR):
        raise ValueError("invalid or stale price event")
    return {"id": _hash([VERSION,ticker,name,signal.isoformat()])[:20],
            "ticker":ticker,"pattern":name,"signal_bar":signal.isoformat(),"value":value,
            "first_seen":seen.isoformat(),"attribution":"NOT_ESTABLISHED"}


def settle_price_event(registration, bars, benchmark=None, *, asof, horizon_bars=4):
    """Long-direction price marks, not fills. Never backfill an earlier entry."""
    seen, asof = _clock(registration["first_seen"]), _clock(asof)
    if asof < seen or type(horizon_bars) is not int or not 1 <= horizon_bars <= 8:
        raise ValueError("invalid event settlement clock or horizon")
    # Earliest observed eligible open must strictly follow actual capture, and
    # a missing intermediate stock bar never gets shortened or bridged.
    entry = next((t for t,r in sorted(bars.items())
                  if seen < t and t+BAR <= asof and _day(t)==_day(seen) and _valid(r)),None)
    base = {"id": registration["id"], "benchmark": "XU100.IS",
            "attribution":"NOT_ESTABLISHED", "trade_authorized":False}
    if entry is None:
        return {**base,"status":"PENDING" if _day(asof)==_day(seen) else "NO_INTRADAY_WINDOW"}
    exit_at = entry+horizon_bars*BAR
    window = {**base,"entry":_clock(entry).isoformat(),"exit":_clock(exit_at).isoformat()}
    if _day(exit_at)!=_day(entry):
        return {**window,"status":"NO_INTRADAY_WINDOW"}
    if exit_at+BAR > asof:
        return {**window,"status":"PENDING"}
    times = [entry+i*BAR for i in range(horizon_bars+1)]
    if not all(_valid(bars.get(t)) for t in times):
        return {**window,"status":"PENDING_STOCK_BAR_GAP" if _day(asof)==_day(seen) else "INCOMPLETE_STOCK_WINDOW"}
    gross = 10_000*(bars[exit_at][0]/bars[entry][0]-1)
    control = None
    if benchmark and all(_valid(benchmark.get(t), allow_zero_volume=True) for t in times):
        control = 10_000*(benchmark[exit_at][0]/benchmark[entry][0]-1)
    return {**window, "status":"SETTLED_MARK_ONLY", "gross_bps":round(gross,3),
            "benchmark_status":"OBSERVED" if control is not None else "UNKNOWN",
            "benchmark_bps":round(control,3) if control is not None else None,
            "excess_bps":round(gross-control,3) if control is not None else None}
