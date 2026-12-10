"""Fair bounded rotation. Dated symbols are candidates, not current exchange membership."""
import re
from pathlib import Path

BATCH = 24
SWEEP = 16
MIN_PRIORITY = 80_000
MAX_PRIORITY = 6_000_000


def roster(path="universe.txt"):
    out=[]
    for line in Path(path).read_text().splitlines():
        s=line.strip()
        if not s or s.startswith("#"):continue
        if not re.fullmatch(r"[A-Z0-9]{3,8}",s):raise ValueError("invalid symbol")
        out.append(s+".IS")
    if len(set(out))!=len(out) or not out:raise ValueError("invalid universe")
    return out


def plan(symbols, cursor, seen, pending=(), catalyst=(), cap=BATCH):
    if cap<1 or cap>BATCH or not symbols:raise ValueError("invalid scan cap/universe")
    stride=min(SWEEP,cap,len(symbols))
    sweep=[symbols[(cursor+i)%len(symbols)] for i in range(stride)]
    result=list(sweep); allowed=set(symbols)
    # Reserve the fair sweep before due outcomes and fresh relevant catalysts.
    for pool in (pending,catalyst):
        room=min(4,cap-len(result))
        for s in pool:
            if room<=0:break
            if s in allowed and s not in result:result.append(s);room-=1
    def priority(s):
        x=seen.get(s,{})
        depth=x.get("median_tl")
        small=isinstance(depth,(int,float)) and MIN_PRIORITY<=depth<=MAX_PRIORITY
        return (not small,x.get("checked",""),depth if small else 0,s)
    for s in sorted(allowed-set(result),key=priority):
        if len(result)==cap:break
        result.append(s)
    return result,cursor+stride
