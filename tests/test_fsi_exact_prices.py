import copy
from datetime import datetime
import unittest

from fsi import run_cycle, fresh_state
from fsi_engine import INDEX
from fsi_sources import chart_benchmark_rows, _session_bounds


class ExactPrices(unittest.TestCase):
    def setUp(self):
        self.target = "2026-12-11"
        stamps = [int(datetime.fromisoformat(d+"T11:30:00+03:00").timestamp())
                  for d in ("2026-12-10",self.target,"2026-12-14")]
        self.data = {"meta":{"symbol":INDEX,"exchangeTimezoneName":"Europe/Istanbul","dataGranularity":"1d"},
                     "timestamp":stamps,"indicators":{
                         "quote":[{"open":[100,104,999],"high":[105,110,999],"low":[98,103,999],
                                   "close":[102,108,999],"volume":[1,2,3]}],
                         "adjclose":[{"adjclose":[51,54,999]}]}}

    def parse(self,data):
        return chart_benchmark_rows({"chart":{"result":[data]}},"2026-12-10",self.target)

    def test_exact_bounds_and_yahoo_adjustment(self):
        self.assertEqual(_session_bounds(self.target,30)[1].isoformat(),"2026-12-12")
        self.assertEqual(self.parse(self.data)[self.target],(52,55,51.5,54,2))
        self.assertNotIn("2026-12-14",self.parse(self.data))

    def test_no_substitute_duplicate_or_missing_close(self):
        foreign=copy.deepcopy(self.data);foreign["meta"]["symbol"]="XU030.IS"
        duplicate=copy.deepcopy(self.data);duplicate["timestamp"][0]=duplicate["timestamp"][1]
        missing=copy.deepcopy(self.data);missing["indicators"]["quote"][0]["close"][1]=None
        self.assertFalse(self.parse(foreign))
        self.assertFalse(self.parse(duplicate))
        self.assertNotIn(self.target,self.parse(missing))

    def test_benchmark_rejects_empty_or_multiple_indicator_arrays(self):
        for field in ("quote","adjclose"):
            for count in (0,2):
                with self.subTest(field=field,count=count):
                    data=copy.deepcopy(self.data)
                    entries=data["indicators"][field]
                    data["indicators"][field]=entries*count
                    self.assertEqual(self.parse(data),{})

    def test_benchmark_recovery_does_not_make_missing_equities_green(self):
        now=datetime.fromisoformat("2026-12-12T10:00:00+03:00")
        names=["FOO.IS","BAR.IS"]
        stale={"2026-12-10":(100,105,98,102,1)}
        opts=dict(price_loader=lambda syms:{s:stale for s in syms},ownership_extra=[],
                  snapshot_loader=lambda _:({"metrics":{},"structure":{},"name":""},None),
                  news_loader=lambda *args:[], fallback_loader=lambda *args:[],clock_now=lambda:now,
                  breadth_loader=lambda _:self.fail("Do not widen when the core has no exact prices"))
        report,_=run_cycle(fresh_state("2026-12-12"),names,now,["2026-12-10",self.target],
                           benchmark_retries=(("TICKER",lambda d:stale),("CHART",lambda d:self.parse(self.data))),**opts)
        self.assertTrue(report["benchmark_ready"])
        self.assertEqual(report["benchmark_path"],"CHART")
        self.assertEqual(report["status"],"PARTIAL_OR_STALE")
        self.assertEqual(report["price_coverage"]["core_verified"],0)
        self.assertEqual(report["price_coverage"]["wider_status"],"CORE_COVERAGE_LOW")
