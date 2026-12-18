"""Bounded Yahoo single-session recovery for a null daily equity close."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta
import json
from math import isclose
import re
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from fsi_engine import INDEX, valid
from fsi_sources import daily, numeric

TR=ZoneInfo("Europe/Istanbul")
BUDGET=72
WORKERS=8
TIME_BUDGET=60
BODY_LIMIT=32768
SYMBOL=re.compile(r"[A-Z0-9]{2,12}\.IS")
AUCTION_START=time(18,5)
SESSION_END=time(18,10)


def parse_exact(payload,symbol,session):
    chart=payload["chart"]
    if chart.get("error") or len(chart.get("result") or [])!=1:return None
    data=chart["result"][0]
    meta=data["meta"]
    if tuple(meta.get(x) for x in ("symbol","exchangeTimezoneName","dataGranularity","currency","instrumentType"))!=(
        symbol,"Europe/Istanbul","1d","TRY","EQUITY"):
        return None
    stamps=data["timestamp"]
    if len(stamps)!=1 or type(stamps[0]) is not int or stamps[0]!=meta.get("regularMarketTime"):return None
    t=datetime.fromtimestamp(stamps[0],TR)
    if t.date().isoformat()!=session or not AUCTION_START<=t.time()<=SESSION_END:return None
    q=data["indicators"]["quote"]
    a=data["indicators"]["adjclose"]
    if len(q)!=1 or len(a)!=1 or data.get("events"):return None
    arrays=[q[0][k] for k in ("open","high","low","close","volume")]+[a[0]["adjclose"]]
    if any(len(x)!=1 for x in arrays):return None
    o,h,l,c,v,adj=(numeric(x[0]) for x in arrays)
    ref=numeric(meta.get("regularMarketPrice"))
    if not valid((o,h,l,c,v)) or v<=0 or adj is None or ref is None:return None
    # The latest session is on the current price basis. Disagreeing raw, adjusted
    # or quoted close means this narrow tail repair cannot establish continuity.
    if not all(isclose(c,p,rel_tol=1e-6,abs_tol=1e-6) for p in (adj,ref)):return None
    return (o,h,l,c,v)


def fetch_exact(symbol,session):
    if not SYMBOL.fullmatch(symbol):return None
    d=date.fromisoformat(session)
    start=datetime.combine(d,time.min,TR)
    end=datetime.combine(d+timedelta(days=1),time.min,TR)
    query=urlencode({"period1":int(start.timestamp()),"period2":int(end.timestamp()),"interval":"1d",
                     "includeAdjustedClose":"true","events":"div,splits"})
    url=f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?{query}"
    req=Request(url,headers={"User-Agent":"Mozilla/5.0","Accept":"application/json"})
    with urlopen(req,timeout=7) as response:
        body=response.read(BODY_LIMIT+1)
    if len(body)>BODY_LIMIT:return None
    return parse_exact(json.loads(body),symbol,session)


def _failure(exc):
    # A missing/malformed chart for one equity is not evidence the host is down.
    if isinstance(exc,HTTPError):
        return f"HTTP_{exc.code}", ("HARD_STOP" if exc.code in (401,403,429)
                                    else "TRANSPORT" if 500<=exc.code<=599 else None)
    if isinstance(exc,(URLError,TimeoutError,ConnectionError)):
        return type(exc).__name__,"TRANSPORT"
    if isinstance(exc,(KeyError,TypeError,IndexError,ValueError,OverflowError)):
        return "INVALID_SYMBOL_RESPONSE",None
    return type(exc).__name__,None


class SessionEquityLoader:
    """Normal multi-day data first; one bounded retry per missing known equity."""
    def __init__(self,sessions,now,*,primary=daily,retry=fetch_exact,clock=monotonic):
        self.target=sessions[-1] if sessions else None
        self.previous=sessions[-2] if len(sessions)>1 else None
        self.primary=primary
        self.retry=retry
        self.clock=clock
        self.tried=set()
        self.recovered={}
        self.diagnostics=Counter()
        self.started=None
        self.stopped=False
        self.eligible=False
        if self.target and self.previous and self.target<now.astimezone(TR).date().isoformat():
            import exchange_calendars as xc
            # XIST calendar represents 18:00 continuous close on normal days.
            # Do not infer the auction clock on shortened or unknown days.
            self.eligible=xc.get_calendar("XIST").session_close(self.target).tz_convert(TR).time()==time(18)

    def report(self):
        return {"source":"YAHOO_EXACT_SESSION_AUCTION","attempted":len(self.tried),
                "recovered":len(self.recovered),"cap":BUDGET,"eligible":self.eligible,
                "diagnostics":dict(self.diagnostics)}

    def __call__(self,symbols,days=850):
        rows=self.primary(symbols,days=days,through=self.target)
        if not self.eligible:return rows
        for s in symbols:
            if s in self.recovered and not valid(rows.get(s,{}).get(self.target)) and valid(rows.get(s,{}).get(self.previous)):
                rows[s][self.target]=self.recovered[s]
        if self.stopped:return rows
        targets=[s for s in dict.fromkeys(symbols) if s!=INDEX and SYMBOL.fullmatch(s) and s not in self.tried
                 and not valid(rows.get(s,{}).get(self.target)) and valid(rows.get(s,{}).get(self.previous))]
        targets=targets[:BUDGET-len(self.tried)]
        if not targets:return rows
        if self.started is None:self.started=self.clock()
        def load(symbol):
            try:return symbol,self.retry(symbol,self.target),None,None
            except Exception as exc:return (symbol,None,*_failure(exc))
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            for i in range(0,len(targets),WORKERS):
                if self.clock()-self.started>=TIME_BUDGET:
                    self.diagnostics["TIME_BUDGET"]+=1
                    self.stopped=True
                    break
                group=targets[i:i+WORKERS]
                self.tried.update(group)
                transport=0
                hard_stop=False
                for s,row,error,kind in pool.map(load,group):
                    if valid(row) and row[4]>0:
                        rows[s][self.target]=row
                        self.recovered[s]=row
                    else:
                        self.diagnostics[error or "MISSING_OR_UNVERIFIED"]+=1
                        transport+=kind=="TRANSPORT"
                        hard_stop|=kind=="HARD_STOP"
                if hard_stop or (len(group)>=4 and transport==len(group)):
                    self.diagnostics["SOURCE_COOLDOWN"]+=1
                    self.stopped=True
                    break
        return rows
