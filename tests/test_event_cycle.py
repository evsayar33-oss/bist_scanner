import json
import unittest
from datetime import datetime, timezone
from scanner import BAR, INDEX, event_cycle

D=datetime(2026,12,10,7,tzinfo=timezone.utc)

class EventCycle(unittest.TestCase):
    def test_disclosure_reaction_only_after_real_scan_and_one_registration(self):
        t=D+2*BAR;now=t+BAR
        s={}; sym="A1CAP.IS"; sessions={D.date():(D,D+28*BAR)}
        meta={sym:[{"published_at":D.isoformat(),"event_id":"private-identifier-never-publish",
                    "source_url":"https://kap.org.tr/tr/Bildirim/321"}]}
        bars={sym:{t:(100,100,100,100,100)}}
        f={sym:{t:{"baseline":110_000}}};fresh={sym:t}
        reg,done=event_cycle(bars,f,fresh,sessions,now,s,meta,True)
        self.assertEqual(len(reg),1);self.assertEqual(done,[])
        x=reg[0];self.assertEqual(x["kind"],"AUTHORIZED_DISCLOSURE")
        self.assertEqual(datetime.fromisoformat(x["entry"]),now+BAR)
        self.assertNotIn("private-identifier",json.dumps(s))
        self.assertNotIn("kap.org",json.dumps(s))
        self.assertEqual(event_cycle(bars,f,fresh,sessions,now,s,meta,True),([],[]))
        e=datetime.fromisoformat(x["entry"])
        close=datetime.fromisoformat(x["exit"])
        for i in range(5):bars[sym][e+i*BAR]=(100+i,100+i,100+i,100+i,100)
        bars[INDEX]={e+i*BAR:(100,100,100,100,0) for i in range(5)}
        _,done=event_cycle(bars,{}, {},sessions,close+BAR,s,{},False)
        self.assertEqual(done[0]["status"],"MARKED")
        self.assertEqual(done[0]["net_stress_index_bps"],[365,330,330])
        self.assertEqual(done[0]["attribution"],"NOT_ESTABLISHED")

    def test_no_fake_measurement_when_online_source_not_ready(self):
        self.assertEqual(event_cycle({}, {}, {}, {}, D, {}, {}, False), ([],[]))
