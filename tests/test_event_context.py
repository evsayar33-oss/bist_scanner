import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import event_context as e


def bar(op, vol=100):
    return (op,op+1,op-1,op,vol)


class EventContextTests(unittest.TestCase):
    def setUp(self):
        self.t=datetime(2026,12,10,10,tzinfo=timezone.utc)

    def test_disclosure_requires_causal_clocks_and_exact_vetted_origin(self):
        item={"ticker":"VAKBN.IS","event_id":"123","category":"CAPITAL_INCREASE",
              "published_at":(self.t-e.BAR).isoformat(),"observed_at":self.t.isoformat(),
              "source_url":"https://www.kap.org.tr/tr/Bildirim/123"}
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"events.json"
            def load(rows, asof=self.t):
                p.write_text(json.dumps(rows))
                return e.load_disclosures(p,asof=asof)
            self.assertEqual(e.load_disclosures(None,asof=self.t),{})
            frozen=load([item,item])["VAKBN.IS"]
            self.assertEqual(len(frozen),1)
            self.assertEqual(frozen[0]["attribution"],"NOT_ESTABLISHED")
            self.assertNotIn("headline",frozen[0])
            with self.assertRaises(ValueError):load([item],self.t-timedelta(seconds=1))
            for bad in [
                {"published_at":"2026-12-10"},
                {"first_seen":(self.t+e.BAR).isoformat()},
                {"ticker":"VAKBN"},
                {"source_url":"https://www.kap.org.tr@malicious.example/tr/Bildirim/123"},
                {"source_url":"https://www.kap.org.tr:123/tr/Bildirim/123"},
                {"source_url":"https://kap.org.tr/tr/Bildirim/123?redir=external"},
            ]:
                with self.subTest(bad=bad), self.assertRaises(ValueError):load([{**item,**bad}])
            with self.assertRaises(ValueError):load([item,{**item,"category":"EARNINGS"}])

    def test_price_features_are_current_complete_and_not_disclosure_cause(self):
        bars={self.t-timedelta(days=i):bar(100) for i in range(1,9)}
        bars.update({self.t-e.BAR:bar(100), self.t:bar(102,400), self.t+e.BAR:bar(200,1000)})
        context=e.price_context(bars,asof=self.t+e.BAR)
        self.assertEqual([x["pattern"] for x in context],list(e.PATTERNS))
        self.assertTrue(all(x["attribution"]=="NOT_ESTABLISHED" for x in context))
        self.assertEqual(context[0]["value"],200.)
        self.assertEqual(context[1]["value"],4.08)
        self.assertEqual(e.price_context(bars,asof=self.t+e.BAR-timedelta(seconds=1)),[])
        self.assertEqual(e.price_context({self.t:bar(102,400)},asof=self.t+2*e.BAR),[])

    def test_event_settles_after_first_seen_only_without_fabricated_benchmark(self):
        signal=self.t
        seen=signal+e.BAR
        p={"pattern":e.PATTERNS[0],"signal_bar":signal.isoformat(),"value":200}
        r=e.register_price_event("VAKBN.IS",p,first_seen=seen)
        self.assertEqual(r["id"],e.register_price_event("VAKBN.IS",p,first_seen=seen+timedelta(seconds=5))["id"])
        with self.assertRaises(ValueError):e.register_price_event("VAKBN.IS",p,first_seen=seen+e.BAR)
        # Exact observation-time bar and preceding bars must not be used.
        stock={seen+i*e.BAR:bar(100+i) for i in range(-1,5)}
        bench={t:bar(120,0) for t in stock}
        outcome=e.settle_price_event(r,stock,bench,asof=seen+5*e.BAR,horizon_bars=3)
        self.assertEqual(outcome["entry"],(seen+e.BAR).isoformat())
        self.assertEqual(outcome["exit"],(seen+4*e.BAR).isoformat())
        self.assertEqual(outcome["status"],"SETTLED_MARK_ONLY")
        self.assertFalse(outcome["trade_authorized"])
        self.assertEqual(outcome["excess_bps"],297.03)
        del bench[seen+2*e.BAR]
        unknown=e.settle_price_event(r,stock,bench,asof=seen+5*e.BAR,horizon_bars=3)
        self.assertEqual(unknown["benchmark_status"],"UNKNOWN")
        self.assertIsNone(unknown["excess_bps"])
        del stock[seen+2*e.BAR]
        pending=e.settle_price_event(r,stock,None,asof=seen+5*e.BAR,horizon_bars=3)
        self.assertEqual(pending["status"],"PENDING_STOCK_BAR_GAP")
        expired=e.settle_price_event(r,stock,None,asof=seen+timedelta(days=1),horizon_bars=3)
        self.assertEqual(expired["status"],"INCOMPLETE_STOCK_WINDOW")


if __name__=="__main__":
    unittest.main()
