"""Public publisher RSS leads; no KAP proxy, no articles or titles persisted."""
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from xml.etree import ElementTree as ET
from collections import Counter
import re
from fsi_sources import normalize,classify
from fsi_engine import key,clock,FUNDAMENTAL_FAMILIES

FEEDS={
    "TRT_EKONOMI":"https://www.trthaber.com/ekonomi_articles.rss",
    "AA_EKONOMI":"https://www.aa.com.tr/tr/rss/default?cat=ekonomi",
    "IDHA_IS_DUNYASI":"https://www.idha.com.tr/haberler/is-dunyasi/feed/",
    "TICARET_HABER_SIRKET":"https://ticarethaber.com/rss/holding",
    "TURKHA_BORSA":"https://turkha.com/rss/borsa.xml",
}
LIMIT=1_000_000
MAX_QUEUE=300
MAX_PRIORITY=12

def download(url):
    with urlopen(Request(url,headers={"User-Agent":"BIST-FSI research; public RSS reader","Accept":"application/rss+xml, application/xml, text/xml"}),timeout=10) as res:
        raw=res.read(LIMIT+1)
    if len(raw)>LIMIT:raise ValueError("RSS capacity")
    return raw

def alias(name):
    n=normalize(name)
    # Strip legal company suffixes only; two words and a long exact identity
    # are required. No fuzzy match or bare ticker assignment.
    n=re.sub(r"\s+(?:anonim sirketi|anonim sirket|a s|as|a s i|limited sirketi|ltd sti)$","",n).strip()
    return n if len(n)>=10 and len(n.split())>=2 else ""

def parse(raw,source,now,names):
    if not isinstance(raw,bytes) or len(raw)>LIMIT or b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():raise ValueError("invalid RSS")
    root=ET.fromstring(raw)
    channel=root.find("channel")
    if channel is None:raise ValueError("RSS channel missing")
    seen=clock(now);aliases={}
    for sym,name in names.items():
        n=alias(name)
        if n:
            # Public headlines often shorten legal names. Use only exact
            # distinctive multiword prefixes; collisions stay ambiguous.
            words=n.split()
            candidates={n}
            generic={"turkiye","turk","anadolu","istanbul","sanayi","ticaret","yatirim","holding","enerji","grubu","bankasi"}
            if len(words)>=3:
                short=" ".join(words[:2])
                if len(short)>=10 and not all(w in generic for w in words[:2]):candidates.add(short)
            for a in candidates:aliases.setdefault(a,[]).append(sym)
    result=[]
    for item in channel.findall("item")[:150]:
        title=item.findtext("title") or "";normalized=" "+normalize(title)+" "
        matched={s for n,ss in aliases.items() if " "+n+" " in normalized for s in ss}
        # Multiple named companies are ambiguous for this simple attribution.
        if len(matched)!=1:continue
        sym=next(iter(matched));family=classify(title)
        if family not in FUNDAMENTAL_FAMILIES:continue
        try:
            pub=parsedate_to_datetime(item.findtext("pubDate") or "")
            pub=clock(pub)
        except (ValueError,TypeError,AttributeError):continue
        if not seen-timedelta(days=7)<=pub<=seen:continue
        ident=item.findtext("guid") or item.findtext("link") or title
        result.append({"id":key("public-rss",source,ident),"symbol":sym,"family":family,"tier":"news_lead",
            "published_at":pub.isoformat(),"first_seen":seen.isoformat(),"materiality":None,"source":source})
    return result

def collect(state,roster,now,loader=download,clock_now=lambda:datetime.now(timezone.utc)):
    now=clock(now);known={s:v.get("name","") for s,v in state.get("snapshots",{}).items() if s in roster}
    queue=state.setdefault("public_news_queue",{});health=state.setdefault("public_news_cooldowns",{})
    counts=Counter();errors=Counter()
    for source,url in FEEDS.items():
        until=health.get(source)
        if until and clock(until)>now:counts[source+"_cooldown"]+=1;continue
        try:
            raw=loader(url)
            # Capture the reception clock after the request. No raw feed in state.
            found=parse(raw,source,clock_now(),known)
            counts[source+"_ok"]+=1;counts[source+"_matched"]+=len(found)
            for e in found:
                eid=key("rss-queue",e["symbol"],e["id"])
                if eid not in queue:queue[eid]=e
        except Exception as exc:
            code=exc.code if isinstance(exc,HTTPError) else None
            errors[source+("_HTTP_"+str(code) if code else "_"+type(exc).__name__)]+=1
            health[source]=(now+timedelta(hours=24 if code in (403,429) else 4)).isoformat()
    event_seen=state.get("event_seen",{})
    from fsi_engine import VERSION
    for ident,e in list(queue.items()):
        if clock(e["published_at"])<now-timedelta(days=7) or key(VERSION,e["symbol"],e["id"]) in event_seen:del queue[ident]
    if len(queue)>MAX_QUEUE:
        for ident in sorted(queue,key=lambda i:queue[i]["published_at"])[:-MAX_QUEUE]:
            del queue[ident];counts["queue_capacity_expired"]+=1
    # Small bounded batch; prioritise oldest unmeasured lead, so newer
    # articles do not indefinitely starve older entries.
    ordered=sorted(queue.values(),key=lambda e:(e["first_seen"],e["id"]))
    batch=ordered[:MAX_PRIORITY]
    return batch,{"counts":dict(counts),"errors":dict(errors),"known_company_names":sum(bool(alias(v)) for v in known.values()),"queue":len(queue),"selected":len(batch)}
