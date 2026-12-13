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

# Official KAP directory observation; not historical or index membership.
KAP_MARKETS="https://www.kap.org.tr/tr/Pazarlar"
import html
from urllib.request import Request,urlopen
from universe_observations import record,health

def kap_symbols(raw):
    """Use the official market table, not the directory of all KAP issuers.

    The issuer directory also lists brokers and debt-only companies. Their
    company codes are not executable equity tickers. Preserve true equity
    markets and exchange-traded funds; exclude private venture funds, debt
    instruments and other non-equity instruments.
    """
    equity_markets={"YILDIZ PAZAR","ANA PAZAR","ALT PAZAR","YAKIN İZLEME PAZARI",
                    "PİYASA ÖNCESİ İŞLEM PLATFORMU","GİRİŞİM SERMAYESİ PAZARI"}
    fund_market="YAPILANDIRILMIŞ ÜRÜNLER VE FON PAZARI"
    def plain(value):
        return " ".join(html.unescape(re.sub(r"<[^>]+>"," ",value)).split())
    symbols=set()
    market=None
    groups=set()
    for table_row in re.findall(r"<tr(?:\s[^>]*)?>(.*?)</tr>",raw,re.S|re.I):
        cells=re.findall(r"<td(?:\s[^>]*)?>(.*?)</td>",table_row,re.S|re.I)
        if len(cells)==1:
            title=plain(cells[0])
            # Every market header resets state, including unknown/new markets.
            market=next((m for m in equity_markets|{fund_market}
                         if re.fullmatch(re.escape(m)+r" \d+ Şirket / Fon Bulundu",title)),None)
            if market:
                groups.add(market)
        elif market and len(cells)>=3 and plain(cells[0]).isdigit():
            code=plain(cells[1])
            company="/tr/sirket-bilgileri/ozet/" in cells[1]
            fund="/tr/fon-bilgileri/ozet/" in cells[1]
            if not ((market in equity_markets and company)
                    or False):
                continue
            if re.fullmatch(r"[A-Z][A-Z0-9]{1,9}",code):
                symbols.add(code+".IS")
    if not {"YILDIZ PAZAR","ANA PAZAR","ALT PAZAR"}.issubset(groups):
        raise ValueError("KAP equity market headings missing; refusing issuer-directory fallback")
    return symbols


def download_directory():
    with urlopen(Request(KAP_MARKETS,headers={"User-Agent":"BIST Scanner research/1.0"}),timeout=15) as response:
        raw=response.read(4_000_001)
    if len(raw)>4_000_000:raise ValueError("directory response cap")
    return raw.decode("utf-8-sig")

def observe_directory(state,names,now,loader=download_directory):
    day=now.date().isoformat()
    ledger=state.setdefault("kap_directory_observations",{})
    if state.get("kap_directory_checked")==day:
        return {**health(ledger),"status":state.get("kap_directory_status","NOT_OBSERVED")}
    state["kap_directory_checked"]=day
    try:
        symbols=kap_symbols(loader())
        if len(symbols)<300:raise ValueError("partial equity directory")
        status=record(ledger,day,symbols)
        state["kap_directory_status"]=status
        return {**health(ledger),"status":status,"observed_equities":len(symbols),
                "seed_missing_from_directory":len(set(names)-symbols),
                "directory_missing_from_seed":len(symbols-set(names))}
    except (OSError,ValueError,TypeError,KeyError):
        state["kap_directory_status"]="DIRECTORY_UNAVAILABLE"
        return {**health(ledger),"status":"DIRECTORY_UNAVAILABLE"}
