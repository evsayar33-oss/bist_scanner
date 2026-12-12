import copy
from datetime import datetime
import unittest

from fsi_equity_recovery import SessionEquityLoader, parse_exact

D="2026-12-11"
P="2026-12-10"
SYMBOL="THYAO.IS"
OLD=(78,81,77,80,900)
EXACT=(79,84,78,83,1200)
NOW=datetime.fromisoformat("2026-12-12T10:00:00+03:00")


def fixture(stamp=D+"T18:09:00+03:00"):
    t=int(datetime.fromisoformat(stamp).timestamp())
    return {"chart":{"result":[{"timestamp":[t],"meta":{
        "symbol":SYMBOL,"exchangeTimezoneName":"Europe/Istanbul","dataGranularity":"1d",
        "currency":"TRY","instrumentType":"EQUITY","regularMarketTime":t,"regularMarketPrice":83},
        "indicators":{"quote":[{"open":[79],"high":[84],"low":[78],"close":[83],"volume":[1200]}],
                      "adjclose":[{"adjclose":[83]}]}}]}}


class EquityRecoveryTests(unittest.TestCase):
    def test_exact_and_reject_pre_auction_stale_or_other_instrument(self):
        self.assertEqual(parse_exact(fixture(),SYMBOL,D),EXACT)
        for t in (D+"T17:59:00+03:00",P+"T18:09:00+03:00",D+"T18:11:00+03:00"):
            self.assertIsNone(parse_exact(fixture(t),SYMBOL,D))
        self.assertIsNone(parse_exact(fixture(),"AKBNK.IS",D))

    def test_reject_incomplete_or_adjustment_conflict(self):
        j=fixture();j["chart"]["result"][0]["indicators"]["quote"][0]["close"]=[None]
        self.assertIsNone(parse_exact(j,SYMBOL,D))
        j=fixture();j["chart"]["result"][0]["indicators"]["adjclose"][0]["adjclose"]=[82]
        self.assertIsNone(parse_exact(j,SYMBOL,D))
        j=fixture();j["chart"]["result"][0]["events"]={"splits":{}}
        self.assertIsNone(parse_exact(j,SYMBOL,D))

    def test_primary_authoritative_and_no_duplicate_retry(self):
        calls=[]
        def primary(*args,**kwargs):return {SYMBOL:{P:OLD},"AKBNK.IS":{P:OLD,D:OLD},"FRESH.IS":{},"XU100.IS":{P:OLD}}
        def retry(s,d):calls.append((s,d));return EXACT
        loader=SessionEquityLoader([P,D],NOW,primary=primary,retry=retry)
        names=[SYMBOL,"AKBNK.IS","FRESH.IS","XU100.IS"]
        a=loader(names);b=loader(names)
        self.assertEqual(calls,[(SYMBOL,D)])
        self.assertEqual(a,b);self.assertEqual(a[SYMBOL],{P:OLD,D:EXACT})
        self.assertEqual(a["AKBNK.IS"][D],OLD);self.assertNotIn(D,a["XU100.IS"])

    def test_source_error_and_cap(self):
        names=[f"A{i:03}.IS" for i in range(90)]
        def primary(ss,**kwargs):return {s:{P:OLD} for s in ss}
        loader=SessionEquityLoader([P,D],NOW,primary=primary,retry=lambda *a:EXACT)
        loader(names)
        self.assertEqual(loader.report()["attempted"],72)
        def fail(*a):raise TimeoutError()
        loader=SessionEquityLoader([P,D],NOW,primary=primary,retry=fail)
        rows=loader(names)
        self.assertEqual(loader.report()["attempted"],8)
        self.assertTrue(all(D not in r for r in rows.values()))
