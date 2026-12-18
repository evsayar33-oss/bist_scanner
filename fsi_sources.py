"""Bounded provider adapters. No KAP scraping; no raw provider documents persisted."""
from datetime import date, datetime, time, timezone, timedelta
import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo
import re
import unicodedata
from fsi_engine import INDEX, finite, relative, materiality, key, clock, valid
from event_context import load_disclosures

METRICS = {
    "revenue": ("Total Revenue",), "net_income": ("Net Income", "Net Income Common Stockholders"),
    "ebitda": ("EBITDA", "Normalized EBITDA"), "operating_income": ("Operating Income",),
    "debt": ("Total Debt",), "cash": ("Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments"),
    "equity": ("Stockholders Equity",), "free_cash_flow": ("Free Cash Flow",)}
WORDS = {
    "contract": ("sozlesme","ihale","siparis","anlasma","contract","order","award","agreement","acquisition","birlesme","satin alma"),
    "financial": ("bilanco","kar","zarar","hasilat","earnings","revenue","profit","financial","finansal"),
    "ownership": ("geri alim","sermaye","ortak","buyback","shareholder","offering","dilution","split"),
    "regulatory": ("tesvik","lisans","izin","patent","approval","license","regulation","regulatory","fda"),
    "macro": ("faiz","enflasyon","doviz","interest rate","inflation","commodity"),
    "valuation": ("degerleme","valuation","target price","hedef fiyat"),
    "liquidity": ("likidite","liquidity","short squeeze"),
    "technical": ("teknik","technical","breakout"),
    "attention": ("spekulasyon","rumor","soylenti","viral")}

def normalize(v):
    return " ".join(re.sub(r"[^a-z0-9 ]"," ",unicodedata.normalize("NFKD",str(v).casefold().replace("ı","i")).encode("ascii","ignore").decode()).split())

def classify(text):
    normalized=" "+normalize(text)+" "
    return next((fam for fam,terms in WORDS.items() if any(" "+term+" " in normalized for term in terms)), "other")

def numeric(v):
    try:
        x=float(v)
        return x if finite(x) else None
    except (ValueError,TypeError,OverflowError):return None

def _daily_rows(sub):
    if sub.index.has_duplicates or sub.columns.has_duplicates:return {}
    rows={}
    for ts,r in sub.iterrows():
        values=tuple(numeric(r.get(c)) for c in ("Open","High","Low","Close","Volume"))
        if all(v is not None for v in values):rows[ts.date().isoformat()]=values
    return rows

def _session_bounds(session, days):
    target=date.fromisoformat(session)
    return target-timedelta(days=days),target+timedelta(days=1)

def daily(symbols, days=850, through=None):
    import yfinance as yf
    bounds=({"start":(datetime.now(timezone.utc)-timedelta(days=days)).date().isoformat()} if through is None
            else dict(zip(("start","end"), map(date.isoformat,_session_bounds(through,days)))))
    frame=yf.download(symbols,**bounds,interval="1d",auto_adjust=True,actions=False,
                      progress=False,threads=4 if len(symbols)>1 else False,timeout=12,group_by="ticker")
    return _download_rows(frame,symbols,through)

def _download_rows(frame,symbols,through=None):
    """Flat OHLCV is attributable only to a single requested instrument."""
    import pandas as pd
    result={}
    if frame is None or frame.empty:return result
    if not isinstance(frame.columns,pd.MultiIndex):
        if len(symbols)!=1:return result
        candidates=[(symbols[0],frame)]
    else:
        candidates=[(s,frame[s]) for s in symbols if s in frame.columns.get_level_values(0)]
    for s,sub in candidates:
        rows=_daily_rows(sub)
        if through is not None:rows={d:r for d,r in rows.items() if d<=through}
        if rows:result[s]=rows
    return result

def benchmark_history(session):
    import yfinance as yf
    start,end=_session_bounds(session,850)
    frame=yf.Ticker(INDEX).history(start=start.isoformat(),end=end.isoformat(),interval="1d",
                                  auto_adjust=True,actions=False,timeout=12,raise_errors=True)
    return {d:r for d,r in _daily_rows(frame).items() if d<=session}

def chart_benchmark_rows(payload, start, session):
    """Same Yahoo index and adjustment convention; reject cross-symbol or ambiguous bars."""
    chart=payload["chart"]
    if chart.get("error") or len(chart.get("result") or [])!=1:return {}
    data=chart["result"][0]
    meta=data["meta"]
    if (meta.get("symbol"),meta.get("exchangeTimezoneName"),meta.get("dataGranularity"))!=(INDEX,"Europe/Istanbul","1d"):
        return {}
    tz=ZoneInfo("Europe/Istanbul")
    stamps=data["timestamp"]
    quote=data["indicators"]["quote"]
    adjclose=data["indicators"]["adjclose"]
    if len(quote)!=1 or len(adjclose)!=1:return {}
    q=quote[0]
    adjusted=adjclose[0]["adjclose"]
    arrays=[q[c] for c in ("open","high","low","close","volume")]+[adjusted]
    if not stamps or len(stamps)>900 or any(len(xs)!=len(stamps) for xs in arrays):return {}
    rows={};seen=set()
    for stamp, raw in zip(stamps,zip(*arrays)):
        if type(stamp) is not int:return {}
        d=datetime.fromtimestamp(stamp,tz).date().isoformat()
        if not start<=d<=session:continue
        if d in seen:return {}
        seen.add(d)
        o,h,l,c,v,adj=map(numeric,raw)
        if None in (o,h,l,c,v,adj) or c<=0 or adj<=0:continue
        ratio=adj/c
        row=(o*ratio,h*ratio,l*ratio,adj,v)
        if valid(row):rows[d]=row
    return rows

def benchmark_chart(session):
    tz=ZoneInfo("Europe/Istanbul")
    start,end=_session_bounds(session,850)
    query=urlencode({"period1":int(datetime.combine(start,time.min,tz).timestamp()),
                     "period2":int(datetime.combine(end,time.min,tz).timestamp()),
                     "interval":"1d","includeAdjustedClose":"true"})
    request=Request(f"https://query1.finance.yahoo.com/v8/finance/chart/{INDEX}?{query}",
                    headers={"User-Agent":"Mozilla/5.0","Accept":"application/json"})
    with urlopen(request,timeout=10) as response:
        payload=response.read(524289)
    if len(payload)>524288:return {}
    return chart_benchmark_rows(json.loads(payload),start.isoformat(),session)

def frame_values(frame, names, col):
    for name in names:
        if name in frame.index:
            v=numeric(frame.loc[name,col])
            if v is not None:return v
    return None

def snapshot(ticker):
    """Only latest actually retrieved statements; fiscal date is NOT publication time."""
    import yfinance as yf
    t=yf.Ticker(ticker)
    frames=[]
    for name in ("quarterly_income_stmt","quarterly_balance_sheet","quarterly_cashflow"):
        try:frames.append(getattr(t,name))
        except Exception:continue
    metrics={}
    for frame in frames:
        if frame is None or frame.empty:continue
        cols=sorted(frame.columns,reverse=True)
        for name,aliases in METRICS.items():
            v=frame_values(frame,aliases,cols[0])
            if v is None:continue
            period=cols[0].date().isoformat()
            previous=frame_values(frame,aliases,cols[1]) if len(cols)>1 else None
            yearcol=next((x for x in cols[1:] if 330<=(cols[0]-x).days<=400),None)
            yoy=frame_values(frame,aliases,yearcol) if yearcol is not None else None
            metrics[name]={"period":period,"value":v,"qoq":relative(v,previous),"yoy":relative(v,yoy)}
    # Failures of one adapter must not discard statement observations.
    try: info=t.get_info() or {}
    except Exception:info={}
    float_data={k:numeric(info.get(k)) for k in ("floatShares","sharesOutstanding","heldPercentInsiders","heldPercentInstitutions","marketCap","trailingPE","priceToBook","enterpriseToEbitda")}
    name=info.get("longName") or info.get("shortName") or ""
    return {"metrics":metrics,"structure":float_data,"name":str(name)[:160]}, t

def snapshot_events(sym,old,new,now):
    events=[]
    # Baseline isn't an event; only a new reported period or material revision is new evidence.
    if not old:return events
    for k,current in new["metrics"].items():
        prior=old.get("metrics",{}).get(k)
        if not prior or current["period"]<prior["period"]:continue
        if current["period"]==prior["period"] and current["value"]==prior["value"]:continue
        move=current.get("yoy")
        if not finite(move):move=relative(current["value"],prior["value"])
        size=abs(move) if finite(move) else None
        events.append({"id":key("statement",k,current["period"],current["value"]),"symbol":sym,"family":"financial","tier":"reported_snapshot",
                       "published_at":now,"first_seen":now,"materiality":size,"detail":k,
                       "revision":current["period"]==prior["period"],"publication_known":False,"directional_change":move})
    for k in ("floatShares","sharesOutstanding"):
        a,b=new["structure"].get(k),old.get("structure",{}).get(k)
        move=relative(a,b)
        if move is not None and abs(move)>=.02:
            events.append({"id":key("ownership",k,a,b,now[:10]),"symbol":sym,"family":"ownership","tier":"reported_snapshot",
                           "published_at":now,"first_seen":now,"materiality":abs(move),"directional_change":move,"detail":k})
    return events

def news_events(sym, ticker, name, now):
    # Yahoo news is an unverified lead; require exact company identity words in title
    # or tagged ticker. No raw article text or URL is stored.
    rows=ticker.get_news(count=10) or []
    found=[]; n=normalize(name)
    for row in rows:
        c=row.get("content",row); title=c.get("title",""); pub=c.get("pubDate") or c.get("displayTime")
        if not pub:continue
        try: t=clock(pub.replace("Z","+00:00"))
        except (ValueError,TypeError,AttributeError):continue
        if not clock(now)-timedelta(days=7)<=t<=clock(now):continue
        tickers=list(row.get("relatedTickers",[]) or [])
        finance=((c.get("finance") or {}).get("stockTickers") or [])
        tickers+= [x.get("symbol") for x in finance if isinstance(x,dict)]
        if sym not in tickers and (len(n)<8 or " "+n+" " not in " "+normalize(title)+" "):continue
        ident=c.get("id") or row.get("id") or key(title,pub)
        found.append({"id":key("news",ident),"symbol":sym,"family":classify(title),"tier":"news_lead",
                      "published_at":t.isoformat(),"first_seen":now,"materiality":None})
    # Duplicate category stories are grouped by the caller before scoring.
    return found

def authorized(path,now):
    import json
    from pathlib import Path
    result=[]
    validated=load_disclosures(path,asof=clock(now))
    raw=json.loads(Path(path).read_text())
    extra={(r["ticker"],r["event_id"]):r for r in raw}
    for sym,rows in validated.items():
        for r in rows:
            metadata=extra[(sym,r["event_id"])]
            # Only explicitly supplied same-currency comparable values, no invented amounts.
            size=None
            if metadata.get("amount_currency") and metadata.get("amount_currency")==metadata.get("denominator_currency"):
                size=materiality(metadata.get("amount"),metadata.get("denominator"))
            result.append({"id":key("kap",r["event_id"]),"symbol":sym,"family":classify(r["category"]),"tier":"authorized_disclosure",
                           "published_at":r["published_at"],"first_seen":r["first_seen"],"materiality":size})
    return result

def gdelt_news(sym,name,now):
    """Public news index fallback, not an official issuer disclosure."""
    import json
    from urllib.parse import urlencode
    from urllib.request import Request,urlopen
    n=normalize(name)
    if len(n)<12 or len(n.split())<2:return []
    query='"'+str(name).replace('"','')[:120]+'"'
    url="https://api.gdeltproject.org/api/v2/doc/doc?"+urlencode({
        "query":query,"mode":"artlist","format":"json","maxrecords":20,"timespan":"7d"})
    with urlopen(Request(url,headers={"User-Agent":"BIST-FSI research/1.0"}),timeout=10) as response:
        payload=json.loads(response.read(512*1024))
    found=[]
    for a in payload.get("articles",[]):
        title=a.get("title","")
        if " "+n+" " not in " "+normalize(title)+" ":continue
        try: seen=datetime.strptime(a["seendate"],"%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        except (KeyError,ValueError,TypeError):continue
        if not clock(now)-timedelta(days=7)<=seen<=clock(now):continue
        found.append({"id":key("gdelt",a.get("url",title)),"symbol":sym,"family":classify(title),"tier":"news_lead",
                      "published_at":seen.isoformat(),"first_seen":now,"materiality":None,"publication_known":False})
    return found
