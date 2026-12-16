import io,json,unittest
from datetime import datetime,timezone,date,timedelta
from urllib.error import HTTPError
from fsi_engine import add,summary
from fsi_validation import pbo_dsr,ml_evaluation,POLICY
from fsi_feed import fetch_authorized,configured_feed
from fsi_notify import notification

class V2(unittest.TestCase):
    def test_feasible_calendar_block_asymmetric_returns(self):
        item={"days":{},"issuers":{},"missing":0}
        for i in range(12):
            for j in range(6):
                add({"r":{"forward_0001":item}},"r","forward_0001",str(j),str(i),{"gross":2000 if i<4 else -100,"index":0})
        out=summary(item,"forward_0001")
        self.assertEqual(out["policy"],POLICY)
        self.assertEqual(out["status"],"BROAD_SAMPLE_POSITIVE_SCREEN_ONLY")
        self.assertLess(out["positive_day_fraction_stress"],.55)
    def test_cost_stress_is_not_baseline_veto(self):
        item={"days":{str(i):[2,240.,240.] for i in range(20)},"issuers":{str(i):5 for i in range(8)},"missing":0}
        self.assertEqual(summary(item)["status"],"BROAD_SAMPLE_POSITIVE_SCREEN_ONLY")
        self.assertFalse(summary(item)["stress_positive"])
    def test_low_breadth_stays_insufficient(self):
        item={"days":{str(i):[2,900.,900.] for i in range(30)},"issuers":{"a":60},"missing":0}
        self.assertEqual(summary(item)["status"],"INSUFFICIENT")
    def test_pbo_missing_not_zero_and_ml_no_fake(self):
        r=pbo_dsr({},[{"horizon":1,"id":"x"}])
        self.assertEqual(r["1"]["status"],"INSUFFICIENT_ALIGNED_RULES")
        self.assertEqual(ml_evaluation({})["status"],"INSUFFICIENT_MATURED_EVENTS")
    def test_feed_actual_clock_and_bounded_retries(self):
        now=datetime.now(timezone.utc); pub=(now-timedelta(days=1)).isoformat()
        row={"ticker":"ABC.IS","event_id":"123","category":"contract","published_at":pub,"first_seen":pub,"source_url":"https://www.kap.org.tr/tr/Bildirim/123"}
        class Opener:
            calls=0
            def open(self,request,timeout):
                self.calls+=1
                if self.calls==1:raise HTTPError(request.full_url,503,"temporary",{},None)
                self.headers=dict(request.header_items())
                return io.BytesIO(json.dumps([row]).encode())
        op=Opener(); out=fetch_authorized("https://authorized.example/feed","test",now,opener=op,sleep=lambda _:None)
        self.assertEqual(op.calls,2);self.assertEqual(op.headers["Authorization"],"Bearer test")
        self.assertGreaterEqual(datetime.fromisoformat(out[0]["first_seen"]),now)
        self.assertEqual(configured_feed(now,{})[1],"AUTHORIZED_FEED_NOT_CONFIGURED")
        with self.assertRaises(ValueError):fetch_authorized("http://example.com","test",now)
    def test_notification_dedup_and_two_failures(self):
        state={};r={"status":"PARTIAL_OR_STALE"}
        self.assertIsNone(notification(r,state))
        x=notification(r,state);self.assertIsNotNone(x)
        state["notice"]["sent"]=x[0]
        self.assertIsNone(notification(r,state))
        self.assertIsNone(notification({"status":"PRICE_COHORT_READY"},state))

    def test_partial_price_diagnostics_do_not_reopen_existing_incident(self):
        state={}
        r={"status":"PARTIAL_OR_STALE","benchmark_ready":False,
           "price_coverage":{"core_requested":65,"core_verified":63}}
        self.assertIsNone(notification(r,state))
        digest,message=notification(r,state)
        self.assertIn("Referans endeks kapanışı doğrulanamadı",message)
        self.assertIn("63/65",message)
        self.assertIn("negatif araştırma sonucu değildir",message)
        state["notice"]["sent"]=digest
        r["price_coverage"]["core_verified"]=64
        self.assertIsNone(notification(r,state))

    def test_daily_flat_frame_attribution_exact_session(self):
        import pandas as pd
        from fsi_sources import _download_rows
        from fsi_engine import INDEX
        frame=pd.DataFrame({"Open":[100.,101.],"High":[102.,103.],
            "Low":[99.,100.],"Close":[101.,102.],"Volume":[200.,300.]},
            index=pd.to_datetime(["2026-12-15","2026-12-16"]))
        rows=_download_rows(frame,[INDEX],"2026-12-15")
        self.assertEqual(rows,{INDEX:{"2026-12-15":(100.,102.,99.,101.,200.)}})
        self.assertEqual(_download_rows(frame,[INDEX,"AKBNK.IS"]),{})
        self.assertEqual(_download_rows(pd.concat({INDEX:frame},axis=1),[INDEX],"2026-12-15"),rows)
        self.assertEqual(_download_rows(pd.concat([frame,frame]),[INDEX]),{})

if __name__=="__main__":unittest.main()
