import math
import unittest
from datetime import datetime, timedelta, timezone
from scanner import (BAR, COST_BPS, continuous, designs, features, history, key,
                     marks, next_open, passes, qualifies, run, summarize, valid)

D=datetime(2026,12,10,7,tzinfo=timezone.utc)
def state():return {"version":1,"frontier":0,"trials":[],"candidates":{},"pending":{}}

class RadarTests(unittest.TestCase):
    def test_calendar_edges(self):
        day={D.date():(D,D+BAR*28)}
        self.assertFalse(continuous(D,day))
        self.assertTrue(continuous(D+BAR,day))
        self.assertFalse(continuous(D+BAR*27,day))
        self.assertFalse(continuous(D+BAR,{}))

    def test_valid(self):
        self.assertFalse(valid((10,9,8,10,2)))
        self.assertFalse(valid((10,11,8,10,0)))
        self.assertTrue(valid((10,11,8,10,0),True))
        self.assertFalse(valid((10,11,8,10,math.nan),True))

    def test_first_seen(self):
        self.assertGreater(next_open(D),D)
        self.assertEqual(next_open(D+timedelta(minutes=14,seconds=59)),D+BAR)

    def test_frozen_features(self):
        bars={}
        for i in range(10):
            t=D+timedelta(days=i)
            for k in range(3):bars[t+BAR*k]=(10,11,9,10,10000)
        t=max(bars);before=features(bars)[t]
        bars[t+BAR]=(10,11,9,10,10**9)
        self.assertEqual(features(bars)[t],before)
        self.assertEqual(before["turnover_ratio"],1)

    def test_signals_are_separate(self):
        f=dict(turnover_ratio=3,baseline=300_000,previous=1.5,close_location=.8,move=.006,range_break=-.001)
        r=dict(floor=80_000,ceiling=6_000_000,ratio=2,location=.65,persistent=1,
               move=.002,cap=.012,family="EARLY_PRESSURE")
        self.assertTrue(qualifies(f,r))
        self.assertFalse(qualifies(f,dict(r,family="BREAKOUT")))
        self.assertFalse(qualifies(dict(f,previous=.3),r))

    def test_settlement_gaps_and_costs(self):
        rows={D:(100,100,100,100,1),D+BAR:(101,101,101,101,1),D+BAR*2:(102,102,102,102,1)}
        control={t:(100,100,100,100,0) for t in rows}
        self.assertEqual(marks(rows,control,D,D+BAR*2),[200-COST_BPS,130,130])
        del rows[D+BAR]
        self.assertIsNone(marks(rows,control,D,D+BAR*2))

    def test_missing_is_not_zero_and_days_independent_unit(self):
        x=summarize([("a",[10,10,5])]*30,missing=2)
        self.assertEqual(x["days"],1)
        self.assertFalse(passes(x,2,20))
        self.assertIsNone(summarize([],1)["stressed"])

    def test_catalog_permutation(self):
        rules=list(designs());n=len(rules)
        self.assertEqual(math.gcd(7919,n),1)
        self.assertEqual(len({key(r) for r in rules}),n)

    def test_no_data_no_progress(self):
        s=state();r=run({}, {}, D,s)
        self.assertFalse(r["source_ready"]);self.assertEqual(s["frontier"],0)
        self.assertFalse(r["trade_authorized"]);self.assertEqual(r["alerts"],[])

    def test_real_clock_gaps_expire_without_fabrication(self):
        s=state();s["candidates"]["x"]={"rule":{},"first_seen":D.isoformat(),
           "blocks":[{"end":(D+timedelta(days=30)).isoformat(),"rows":[],"missing":0}]}
        s["pending"]["x1"]={"id":"x","symbol":"A.IS","entry":D.isoformat(),
            "exit":(D+BAR).isoformat(),"block":0}
        run({}, {}, D+timedelta(days=4),s)
        self.assertEqual(s["candidates"]["x"]["blocks"][0]["missing"],1)
        self.assertEqual(s["pending"],{})
