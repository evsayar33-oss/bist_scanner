"""Public, read-only bulk float table; no authentication or access-control bypass."""
from html.parser import HTMLParser
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from datetime import timedelta
from fsi_engine import clock
from fsi_ownership import ingest, MAX_AGE

URL="https://www.isyatirim.com.tr/tr-tr/analiz/hisse/Sayfalar/Temel-Degerler-Ve-oranlar.aspx"

class Table(HTMLParser):
    def __init__(self):
        super().__init__();self.rows=[];self.row=None;self.cell=None
    def handle_starttag(self,tag,attrs):
        if tag=="tr":self.row=[]
        elif tag in ("td","th") and self.row is not None:self.cell=[]
    def handle_data(self,data):
        if self.cell is not None:self.cell.append(data)
    def handle_endtag(self,tag):
        if tag in ("td","th") and self.cell is not None and self.row is not None:
            self.row.append(" ".join("".join(self.cell).split()));self.cell=None
        elif tag=="tr" and self.row is not None:self.rows.append(self.row);self.row=None;self.cell=None

def parse(html,names):
    p=Table();p.feed(html);index=None;found={}
    symbols={s.removesuffix(".IS"):s for s in names}
    for row in p.rows:
        if row and any("Halka Açıklık" in v for v in row):
            index=next(i for i,v in enumerate(row) if "Halka Açıklık" in v);continue
        if index is None or len(row)<=index or row[0] not in symbols:continue
        try:val=float(row[index].replace("%","").strip().replace(",","."))
        except ValueError:continue
        if 0<=val<=100:found[symbols[row[0]]]=1-val/100
    if len(found)<min(100,max(1,len(names)//2)):raise ValueError("FLOAT_TABLE_INCOMPLETE")
    return found

def collect(state,names,now,loader=None):
    status=state.setdefault("ownership_public_source",{})
    when=clock(now);last=status.get("attempt_at")
    if last and when-clock(last)<timedelta(days=1):return status
    status["attempt_at"]=when.isoformat()
    try:
        if loader:html=loader(URL)
        else:
            with urlopen(Request(URL,headers={"User-Agent":"BIST public research/1.0"}),timeout=15) as r:
                raw=r.read(4_000_001)
            if len(raw)>4_000_000:raise ValueError("CAPACITY")
            html=raw.decode("utf-8")
        values=parse(html,names)
        for sym,v in values.items():
            vals={"nonfloat_proxy":v}
            previous=state.get("ownership_research",{}).get("snapshots",{}).get(sym,{}).get("BIST_PUBLIC_FLOAT",{})
            old=previous.get("values",{}).get("nonfloat_proxy")
            if old is not None and old<1 and clock(when)-clock(previous["observed_at"])<=timedelta(days=MAX_AGE):
                change=(old-v)/(1-old)
                if change<0:vals["float_contraction"]=-change
                elif change>0:vals["float_expansion"]=change
            ingest(state,sym,"BIST_PUBLIC_FLOAT",vals,when)
        status.pop("error",None);status.update(status="READY",issuers=len(values),verified_at=when.isoformat())
    except Exception as e:
        status.update(status="UNAVAILABLE",error=("HTTP_"+str(e.code) if isinstance(e,HTTPError) else type(e).__name__))
    return status
