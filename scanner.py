"""BIST research-only 15-minute price/turnover radar. No orders."""
import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from itertools import product
import json
import math
import os
from pathlib import Path
from statistics import median, mean
from zoneinfo import ZoneInfo
from universe import plan, roster, MIN_PRIORITY, MAX_PRIORITY
from event_context import load_disclosures, price_context, register_price_event

UTC = timezone.utc
TR = ZoneInfo("Europe/Istanbul")
BAR = timedelta(minutes=15)
INDEX = "XU100.IS"
SOURCE = "YAHOO_15M_PRICE_VOLUME_PROXY_V1"
COST_BPS, STRESS_BPS = 35, 70  # assumed round trip, not executable fills
VERSION = 1
MAX_ACTIVE = 16
MIN_COVERAGE = 0.75
GATE = {"min_days": 10, "min_marks": 20, "coverage": 0.9, "block_days": 30, "blocks": 3}


def key(x): return sha256(json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()[:20]
def stamp(t): return t.astimezone(UTC).isoformat()
def local_day(t): return t.astimezone(TR).date()
def at(s): return datetime.fromisoformat(s)
def slot(t): return t.astimezone(TR).time()


def calendar(now):
    import exchange_calendars as xc
    cal = xc.get_calendar("XIST")
    result = {}
    for d in cal.sessions_in_range(local_day(now)-timedelta(days=38), local_day(now)):
        result[d.date()] = (cal.session_open(d).to_pydatetime(), cal.session_close(d).to_pydatetime())
    return result


def continuous(t, sessions):
    pair = sessions.get(local_day(t))
    # Exclude first/last interval and any calendar-missing session. No halt feed.
    return bool(pair and pair[0]+BAR <= t and t+BAR <= pair[1]-BAR)


def valid(row, benchmark=False):
    o,h,l,c,v = row
    return all(map(math.isfinite,row)) and min(o,h,l,c)>0 and (v>=0 if benchmark else v>0) and l<=min(o,c)<=max(o,c)<=h


def load(symbols, now, sessions):
    import yfinance as yf
    frame = yf.download(symbols, period="30d", interval="15m", auto_adjust=False,
                        progress=False, threads=4, timeout=9, group_by="ticker")
    out = {}
    for sym in symbols:
        if sym not in frame.columns.get_level_values(0): continue
        part=frame[sym]
        if part.index.tz is None or part.index.has_duplicates: continue
        bars = {}
        for ts,v in part[["Open","High","Low","Close","Volume"]].iterrows():
            t=ts.to_pydatetime().astimezone(UTC)
            if t.minute%15 or t.second or t+BAR>now or not continuous(t,sessions):continue
            row=tuple(map(float,v))
            if valid(row, sym==INDEX):bars[t]=row
        if bars:out[sym]=bars
    return out


def features(bars):
    clocks=defaultdict(list)
    result={}
    for t,b in sorted(bars.items()):
        o,h,l,c,v=b; n=c*v
        p=bars.get(t-BAR); p2=bars.get(t-2*BAR)
        hist=clocks[slot(t)]
        if len(hist)>=8 and p and p2 and local_day(t-2*BAR)==local_day(t):
            base=median(hist[-15:])
            result[t]={"turnover_ratio":n/base,"baseline":base,
                "move":c/p[3]-1,"range_break":c/max(p[1],p2[1])-1,
                "previous":p[3]*p[4]/median(clocks[slot(t-BAR)][-16:-1])
                    if len(clocks[slot(t-BAR)])>=9 else 0,
                "close_location":(c-l)/(h-l) if h>l else 0}
        hist.append(n)
    return result


def qualifies(f,r):
    # Low historical traded TL is a liquidity proxy, NOT displayed depth.
    common=(r["floor"]<=f["baseline"]<=r["ceiling"] and f["turnover_ratio"]>=r["ratio"]
            and f["close_location"]>=r["location"] and f["previous"]>=r["persistent"])
    if r["family"]=="EARLY_PRESSURE":
        return common and r["move"]<=f["move"]<=r["cap"]
    return common and f["range_break"]>=r["move"] and f["move"]<=r["cap"]


def designs():
    for fam, ratio, lo, hi, location, persist, horizon, move in product(
            ("EARLY_PRESSURE","BREAKOUT"),(1.6,2.1,2.7,3.4,4.2),
            (80_000,150_000,300_000),(1_500_000,3_000_000,6_000_000),
            (.55,.7,.85),(.9,1.15,1.5),(2,4,6),(.001,.002,.0035,.005)):
        yield dict(family=fam,ratio=ratio,floor=lo,ceiling=hi,location=location,
                   persistent=persist,horizon=horizon,move=move,
                   cap=.012 if fam=="EARLY_PRESSURE" else .042)


def marks(b,m,entry,exit):
    if any(t not in b or t not in m for t in (entry,exit)):return None
    if local_day(entry)!=local_day(exit):return None
    # A missing intermediate bar (pause, sparse trading, provider gap) invalidates the window.
    t=entry
    while t<=exit:
        if t not in b or t not in m:return None
        t+=BAR
    gross=10_000*(b[exit][0]/b[entry][0]-1)
    control=10_000*(m[exit][0]/m[entry][0]-1)
    return [round(gross-COST_BPS,3),round(gross-STRESS_BPS,3),round(gross-STRESS_BPS-control,3)]


def summarize(rows, missing=0):
    days=defaultdict(list)
    for d,v in rows:days[d].append(v)
    # Equal weight by session so correlated same-day names cannot inflate the n.
    x=[[mean(v[i] for v in group) for i in range(3)] for group in days.values()]
    n=len(rows)
    return dict(marks=n,days=len(days),missing=missing,
                coverage=round(n/(n+missing),4) if n+missing else 0,
                net=round(mean(v[0] for v in x),3) if x else None,
                stressed=round(mean(v[1] for v in x),3) if x else None,
                excess=round(mean(v[2] for v in x),3) if x else None,
                positive_days=sum(v[2]>0 and v[1]>0 for v in x))


def history(rule, fs, bars, sessions, split):
    sets=[[],[]]; misses=[0,0]
    for sym,times in fs.items():
        until=None
        for t,f in times.items():
            if (until and t<until) or not qualifies(f,rule):continue
            entry=t+BAR*2;end=entry+BAR*rule["horizon"]
            if not continuous(end,sessions) or local_day(t)!=local_day(end):continue
            until=end
            group=int(local_day(t)>=split)
            v=marks(bars[sym],bars[INDEX],entry,end)
            if v is None:misses[group]+=1
            else:sets[group].append((str(local_day(t)),v))
    return [summarize(rows,misses[i]) for i,rows in enumerate(sets)]


def block_summary(b):
    days=b.get("days",{})
    cooked=[[x[1]/x[0],x[2]/x[0],x[3]/x[0]] for x in days.values()]
    n=sum(x[0] for x in days.values())
    missing=b["missing"]
    return dict(marks=n,days=len(cooked),missing=missing,
                coverage=round(n/(n+missing),4) if n+missing else 0,
                net=round(mean(x[0] for x in cooked),3) if cooked else None,
                stressed=round(mean(x[1] for x in cooked),3) if cooked else None,
                excess=round(mean(x[2] for x in cooked),3) if cooked else None,
                positive_days=sum(x[1]>0 and x[2]>0 for x in cooked))


def passes(x, days, n):
    return (x["days"]>=days and x["marks"]>=n and x["coverage"]>=GATE["coverage"]
            and x["stressed"]>0 and x["excess"]>0 and 5*x["positive_days"]>=3*x["days"])


def next_open(now):
    floor=now.replace(minute=now.minute//15*15,second=0,microsecond=0)
    return floor+BAR  # strictly after actual first-seen timestamp


def event_cycle(bars, fs, fresh, sessions, now, state, disclosures, ready):
    """Separate measured event windows from the strategy queue and trading."""
    pending=state.setdefault("event_pending",{})
    seen=state.setdefault("event_seen",{})
    counts=state.setdefault("event_counts",{})
    regs=[]; receipts=[]
    for eid,p in list(pending.items()):
        end,entry=at(p["exit"]),at(p["entry"])
        if now<end+BAR:continue
        obs=marks(bars.get(p["symbol"],{}),bars.get(INDEX,{}),entry,end)
        if obs is None and now<end+timedelta(days=5):continue
        receipts.append({**p,"id":eid,"net_stress_index_bps":obs,
                         "status":"MARKED" if obs else "UNVERIFIED_WINDOW"})
        counts["matched"]=counts.get("matched",0)+int(obs is not None)
        counts["unverified"]=counts.get("unverified",0)+int(obs is None)
        del pending[eid]
    for eid,t in list(seen.items()):
        if now-at(t)>timedelta(days=8) and eid not in pending:del seen[eid]
    if not ready:return regs,receipts
    entry=next_open(now);end=entry+BAR*4
    if local_day(entry)!=local_day(end) or not continuous(entry,sessions) or not continuous(end,sessions):
        return regs,receipts
    for s,t in fresh.items():
        f=fs.get(s,{}).get(t)
        if not f or not MIN_PRIORITY <= f["baseline"] <= MAX_PRIORITY:continue
        plans=[]
        for ev in price_context(bars[s],asof=now):
            e=register_price_event(s,ev,first_seen=now)
            plans.append((e["id"],e["pattern"]))
        # An authorized event is distinct from a price anomaly. It may be
        # marked after a late/after-hours disclosure but never backdated.
        for ev in disclosures.get(s,[]):
            if timedelta(0)<=now-at(ev["published_at"])<=timedelta(days=4):
                eid=key(["authorized_disclosure",s,ev["event_id"]])
                plans.append((eid,"AUTHORIZED_DISCLOSURE"))
        for eid,kind in plans:
            if len(pending)>=120 or len(seen)>=1200 or eid in seen:continue
            if any(p["symbol"]==s and p["kind"]==kind and at(p["exit"])>now for p in pending.values()):continue
            r={"symbol":s,"first_seen":stamp(now),"entry":stamp(entry),"exit":stamp(end),
               "kind":kind,"attribution":"NOT_ESTABLISHED","cost_bps":[COST_BPS,STRESS_BPS]}
            pending[eid]=r;seen[eid]=stamp(now);regs.append({**r,"id":eid})
            counts["registered"]=counts.get("registered",0)+1
    return regs,receipts


def run(bars,sessions,now,state,budget=24,minimum_fresh=8,history_only=False,disclosures=None):
    fs={s:features(v) for s,v in bars.items() if s!=INDEX}
    fresh={s:max(bars[s]) for s in fs
           if bars[s] and timedelta(0)<=now-(max(bars[s])+BAR)<=BAR*2
           and local_day(max(bars[s]))==local_day(now)}
    candidates=state["candidates"]; pending=state["pending"]; ledger=state["trials"]
    settled=[]
    # Settle immutable registrations before searching from newer observations.
    for pid,p in list(pending.items()):
        end=at(p["exit"])
        if now<end+BAR:continue
        obs=marks(bars.get(p["symbol"],{}),bars.get(INDEX,{}),at(p["entry"]),end)
        if obs is None and now<end+timedelta(days=3):continue
        c=candidates[p["id"]]; b=c["blocks"][p["block"]]
        if obs is None:b["missing"]+=1
        else:
            totals=b.setdefault("days",{}).setdefault(str(local_day(end)),[0,0.,0.,0.])
            for i,v in enumerate([1,*obs]):totals[i]+=v
        settled.append({**p,"idempotence_key":pid,"outcome_bps":obs})
        del pending[pid]
    for id,c in candidates.items():
        if c.get("final"):continue
        for n,b in enumerate(c["blocks"]):
            if "result" not in b and now>=at(b["end"])+timedelta(days=3) and not any(p["id"]==id and p["block"]==n for p in pending.values()):
                b["result"]=block_summary(b)
                b.pop("days",None);b.pop("missing")
                if not passes(b["result"],GATE["min_days"],GATE["min_marks"]):
                    c["final"]="FORWARD_NOT_CONFIRMED";break
        if all("result" in b for b in c["blocks"]) and not c.get("final"):
            c["final"]="DURABLE_CANDIDATE_RESEARCH_ONLY"
    # Independent history freshness proof; never treat an empty provider as a failed strategy.
    observed_days=sorted({local_day(t) for t in bars.get(INDEX,{})})
    split=observed_days[-5] if len(observed_days)>=12 else None
    source_ready=len(fresh)>=minimum_fresh and INDEX in bars and any(
        timedelta(0)<=now-(t+BAR)<=BAR*2 and local_day(t)==local_day(now) for t in bars[INDEX])
    event_regs,event_marks=([],[]) if history_only else event_cycle(
        bars,fs,fresh,sessions,now,state,disclosures or {},source_ready)
    found=[]; tested=[]
    if (source_ready or history_only) and split and len(fs)>=8 and sum(bool(v) for v in fs.values())>=8:
        allr=list(designs())
        # Deterministic permutation; no repeated exact rule. At most one registration each cycle.
        for _ in range(min(budget,len(allr)-state["frontier"])):
            i=state["frontier"];rule=allr[(i*7919)%len(allr)];state["frontier"]+=1
            rid=key([VERSION,SOURCE,rule,COST_BPS,STRESS_BPS,GATE])
            d,v=history(rule,fs,bars,sessions,split)
            ok=passes(d,5,12) and passes(v,3,7)
            label="SCREEN_PASS" if ok else ("SCREEN_NO_PASS" if d["marks"] and v["marks"] else "NO_MEASURED_CROSS_SPLIT")
            ledger.append([rid,label,i])
            tested.append({"id":rid,"index":i,"rule":rule,"status":label,"discovery":d,"validation":v})
            state["screened_with_marks"]=state.get("screened_with_marks",0)+int(bool(d["marks"] and v["marks"]))
            if ok:found.append((v["excess"],rid,rule,d,v))
        if found and sum(not c.get("final") for c in candidates.values())<MAX_ACTIVE:
            _,rid,r,d,v=max(found,key=lambda z:z[0])
            candidates[rid]={"rule":r,"first_seen":stamp(now),"discovery":d,"validation":v,
                "blocks":[{"end":stamp(now+timedelta(days=30*(i+1))),"days":{},"missing":0} for i in range(3)]}
    alerts=[]
    # Stable watch presets label observations, not entries or validated strategies.
    for s,t in (fresh.items() if source_ready and not history_only else ()):
        f=fs[s].get(t)
        if not f:continue
        for fam in ("EARLY_PRESSURE","BREAKOUT"):
            p=dict(family=fam,floor=80_000,ceiling=6_000_000,ratio=2.1,location=.65,
                   persistent=1.15,move=.002 if fam=="EARLY_PRESSURE" else 0.0,cap=.012 if fam=="EARLY_PRESSURE" else .042)
            if qualifies(f,p):alerts.append({"symbol":s,"bar":stamp(t),"type":fam,
                                             "relative_turnover":round(f["turnover_ratio"],2)})
        for id,c in candidates.items():
            if c.get("final") or t+BAR<=at(c["first_seen"]) or not qualifies(f,c["rule"]):continue
            entry=max(next_open(now),t+BAR*2);end=entry+BAR*c["rule"]["horizon"]
            if not continuous(end,sessions) or local_day(entry)!=local_day(t):continue
            block=next((i for i,b in enumerate(c["blocks"]) if now<at(b["end"])),None)
            if block is None or end>=at(c["blocks"][block]["end"]):continue
            if any(p["symbol"]==s and p["id"]==id and at(p["exit"])>t for p in pending.values()):continue
            pid=key([id,s,stamp(t)])
            pending.setdefault(pid,dict(id=id,symbol=s,signal=stamp(t),registered=stamp(now),entry=stamp(entry),exit=stamp(end),block=block))
    finished=[k for k,c in candidates.items() if c.get("final") and
              not any(p["id"]==k for p in pending.values())]
    for k in finished[:-32]:del candidates[k] # earlier records remain in Git research history
    if len(ledger)>500:del ledger[:-500] # frontier is permanent; archives historical commits.
    return {"schema":VERSION,"observed_utc":stamp(now),"source":SOURCE,"fresh_symbols":len(fresh),
            "complete_symbol_histories":len(fs),"benchmark_available":INDEX in bars,
            "alerts":sorted(alerts,key=lambda a:(-a["relative_turnover"],a["symbol"]))[:20],
            "source_ready":source_ready,"screened_variants":state["frontier"],
            "screened_with_marks_both_splits":state.get("screened_with_marks",0),"catalog_size":len(list(designs())),
            "active":sum(not c.get("final") for c in candidates.values()),"pending":len(pending),
            "forward_status":{k:c.get("final","IN_PROGRESS") for k,c in candidates.items()},
            "screen_receipts":tested,"settlement_receipts":settled,
            "event_registrations":event_regs,"event_marks":event_marks,"paper_approved":False,"trade_authorized":False,"not_executable_returns":True}


def main():
    p=argparse.ArgumentParser();p.add_argument("--dir",default="out");p.add_argument("--budget",type=int,default=24)
    p.add_argument("--history-only",action="store_true",help="Local read-only source smoke outside session")
    p.add_argument("--authorized-disclosures",default=os.getenv("BIST_DISCLOSURES_FILE"))
    p.add_argument("--rotation-offset",type=int,default=None,help="read-only smoke cohort offset")
    a=p.parse_args();now=datetime.now(UTC);sessions=calendar(now);today=sessions.get(local_day(now))
    if not a.history_only and (not today or not today[0]+BAR<=now<=today[1]+timedelta(minutes=30)):
        print("OUTSIDE_BIST_SESSION: no writes or provider calls");return
    names=roster()
    out=Path(a.dir);sp=out/"state.json"
    state=json.loads(sp.read_text()) if sp.exists() else {"version":VERSION,"frontier":0,"trials":[],"candidates":{},"pending":{}}
    if state["version"]!=VERSION:raise ValueError("state version mismatch")
    disclosures={}
    disclosure_status="AUTHORIZED_FEED_NOT_CONFIGURED"
    if a.authorized_disclosures:
        try:
            disclosures=load_disclosures(a.authorized_disclosures,asof=now)
            disclosure_status="AUTHORIZED_INPUT_AVAILABLE" if disclosures else "AUTHORIZED_INPUT_NO_EVENTS"
        except (OSError,ValueError,TypeError):
            disclosure_status="AUTHORIZED_INPUT_REJECTED"
    seen=state.setdefault("universe_seen",{})
    scheduled=list(state["pending"].values())+list(state.get("event_pending",{}).values())
    due=[p["symbol"] for p in sorted(scheduled,key=lambda p:p["exit"]) if at(p["exit"])+BAR<=now]
    hot=[s for s,rows in disclosures.items() if any(now-at(e["published_at"])<=timedelta(days=4) for e in rows)]
    if a.rotation_offset is not None and not a.history_only:p.error("rotation-offset requires history-only")
    start=a.rotation_offset if a.rotation_offset is not None else state.get("universe_cursor",0)
    symbols,cursor=plan(names,start,seen,due,hot)
    bars=load(symbols+[INDEX],now,sessions)
    observed=datetime.now(UTC)  # real post-download first-seen clock, not the scheduled/request clock
    report=run(bars,sessions,observed,state,budget=min(max(a.budget,0),48),
               minimum_fresh=math.ceil(MIN_COVERAGE*len(symbols)),history_only=a.history_only,disclosures=disclosures)
    if INDEX in bars:
        state["universe_cursor"]=cursor
    for sym in symbols:
        meta=seen.setdefault(sym,{})
        meta["checked"]=stamp(observed)
        if sym in bars:
            recent=features(bars[sym])
            if recent:meta["median_tl"]=round(recent[max(recent)]["baseline"])
            latest=max(bars[sym])
            if local_day(latest)==local_day(observed) and timedelta(0)<=observed-(latest+BAR)<=BAR*2:
                meta["last_fresh"]=stamp(latest)
    report["universe_candidates"]=len(names)
    report["asked_this_cycle"]=len(symbols)
    report["ever_fresh_symbols"]=sum(bool(v.get("last_fresh")) for v in seen.values())
    report["fresh_today_distinct"]=sum(bool(v.get("last_fresh") and local_day(at(v["last_fresh"]))==local_day(observed)) for v in seen.values())
    report["expected_symbols"]=len(symbols)
    report["disclosure_status"]=disclosure_status
    report["event_counts"]=state.get("event_counts",{})
    report["event_pending"]=len(state.get("event_pending",{}))
    report["status"]="SOURCE_READY" if report["source_ready"] else "SOURCE_PARTIAL_OR_STALE"
    if a.history_only:
        print(json.dumps(report,indent=2));return
    if report["status"]!="SOURCE_READY":
        report["alerts"]=[]
    out.mkdir(parents=True,exist_ok=True)
    trials=report.pop("screen_receipts"); settled=report.pop("settlement_receipts")
    event_regs=report.pop("event_registrations"); event_marks=report.pop("event_marks")
    if trials or settled or event_regs or event_marks:
        receipt={"observed_utc":report["observed_utc"],"source":SOURCE,"cost_bps":[COST_BPS,STRESS_BPS],
                 "catalog_version":VERSION,"trials":trials,"settled":settled,
                 "event_registrations":event_regs,"event_marks":event_marks,"research_only":True}
        (out/"screen-receipt.json").write_text(json.dumps(receipt,sort_keys=True,allow_nan=False,separators=(",",":"))+"\n")
    for path,obj in [(sp,state),(out/"latest.json",report)]:
        raw=json.dumps(obj,sort_keys=True,allow_nan=False,separators=(",",":"))+"\n"
        if len(raw.encode())>1_000_000:raise ValueError("research state budget")
        tmp=path.with_suffix(".tmp");tmp.write_text(raw);tmp.replace(path)
    print(json.dumps(report,indent=2))

if __name__=="__main__":main()
