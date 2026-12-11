import unittest
from datetime import datetime, timezone

from fsi import expand_price_coverage, fresh_state, run_cycle, INDEX

DAY = "2026-12-10"
ROW = (10, 11, 9, 10, 100000)

def ready(names):
    return {s: {DAY: ROW} for s in names}

class BreadthTests(unittest.TestCase):
    def test_expands_in_bounded_batches_without_repeat_or_overwrite(self):
        names = [f"S{i:03d}.IS" for i in range(565)]
        core = names[:50]
        series = ready(core)
        coverage = {names[50]: {"last_price": DAY}, names[51]: {"price_attempt_session": DAY},
                    names[52]: {"price_attempt_session": "2026-12-09"}}
        calls = []
        def load(batch):
            calls.append(batch)
            return ready(batch) | {core[0]: {}}
        asked, status = expand_price_coverage(names, core, series, coverage, DAY, load)
        self.assertEqual(status, "MEASURED")
        self.assertEqual([len(x) for x in calls], [24] * 5)
        self.assertEqual(len(set(asked)), 120)
        self.assertFalse(set(names[:53]) & set(asked))
        self.assertEqual(series[core[0]][DAY], ROW)

    def test_source_pacing_preserves_core_and_partial_batch(self):
        names = [f"S{i:03d}.IS" for i in range(200)]
        core = names[:50]
        series = ready(core)
        calls = []
        def load(batch):
            calls.append(batch)
            return ready(batch[:5])
        asked, status = expand_price_coverage(names, core, series, {}, DAY, load)
        self.assertEqual(status, "BATCH_COVERAGE_LOW")
        self.assertEqual(len(asked), 24)
        self.assertEqual(sum(s in series for s in asked), 5)
        self.assertTrue(all(s in series for s in core))
        self.assertEqual(expand_price_coverage(names, core, {}, {}, DAY, load),
                         ([], "CORE_COVERAGE_LOW"))
        self.assertEqual(len(calls), 1)

    def test_time_budget_stops_additional_batches(self):
        names = [f"S{i:03d}.IS" for i in range(200)]
        core = names[:50]
        clock = iter([0, 0, 121])
        asked, status = expand_price_coverage(names, core, ready(core), {}, DAY, ready,
                                              monotonic=lambda: next(clock))
        self.assertEqual((len(asked), status), (24, "TIME_BUDGET"))

    def test_cycle_reports_unique_session_coverage_separate_from_fundamentals(self):
        names = [f"S{i:03d}.IS" for i in range(565)]
        now = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)
        state = fresh_state("2026-12-10")
        state["coverage"][names[-1]] = {"last_price": DAY}  # pre-upgrade verified row
        snaps = []
        def snapshot(s):
            snaps.append(s)
            return {"metrics": {}, "structure": {}, "name": ""}, None
        def cycle():
            return run_cycle(state,names,now,[DAY],price_loader=ready,snapshot_loader=snapshot,
                news_loader=lambda *a:[],clock_now=lambda:now,breadth_loader=ready)[0]
        first, second=cycle(),cycle()
        self.assertEqual(first["price_coverage"]["wider_verified"],120)
        self.assertEqual(first["price_coverage"]["session_unique_verified"],161)
        self.assertEqual(second["price_coverage"]["session_unique_verified"],281
                         )
        self.assertEqual(second["price_coverage"]["session_unique_requested"],281)
        self.assertEqual(len(snaps),20)
        self.assertEqual(state["cursor"],80)
        self.assertEqual(second["research_scope"],"FUNDAMENTAL_ONLY")
        self.assertFalse(second["trade_authorized"])

if __name__ == "__main__":
    unittest.main()
