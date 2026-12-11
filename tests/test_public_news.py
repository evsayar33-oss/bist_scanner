import unittest
from datetime import datetime,timezone,timedelta
from urllib.error import HTTPError
from fsi_public_news import parse,collect,FEEDS
from fsi_engine import key,VERSION

NOW=datetime(2026,12,11,12,tzinfo=timezone.utc)
RAW=b'''<rss version="2.0"><channel>
<item><title>Ornek Sanayi sozlesme imzaladi</title><guid>a</guid><pubDate>Fri, 11 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>Ornek Sanayi teknik analiz</title><guid>b</guid><pubDate>Fri, 11 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>Ornek Sanayi ihale kazandi</title><guid>c</guid><pubDate>Sat, 12 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>Ornek Sanayi ve Diger Sanayi sozlesme imzaladi</title><guid>d</guid><pubDate>Fri, 11 Dec 2026 10:00:00 GMT</pubDate></item>
</channel></rss>'''
NAMES={"AAA.IS":"Ornek Sanayi A.S.","BBB.IS":"Diger Sanayi A.S."}
class PublicNews(unittest.TestCase):
    def test_strict_matches_and_clock(self):
        events=parse(RAW,"TRT_EKONOMI",NOW,NAMES)
        self.assertEqual(len(events),1);e=events[0]
        self.assertEqual(e["symbol"],"AAA.IS");self.assertEqual(e["family"],"contract")
        self.assertEqual(e["tier"],"news_lead");self.assertEqual(e["first_seen"],NOW.isoformat())
        self.assertNotIn("title",e)
        self.assertFalse(parse(RAW,"TRT_EKONOMI",NOW,{**NAMES,"CCC.IS":"Ornek Sanayi"}))
    def test_distinctive_short_name(self):
        self.assertEqual(len(parse(RAW,"TRT_EKONOMI",NOW,{"AAA.IS":"Ornek Sanayi Yatirim A.S.","BBB.IS":"Diger Sanayi A.S."})),1)
        self.assertFalse(parse(RAW,"TRT_EKONOMI",NOW,{"AAA.IS":"Ornek Sanayi Yatirim A.S.","BBB.IS":"Ornek Sanayi Ticaret A.S."}))
    def test_cooldown_and_queue_dedup(self):
        calls=[]
        def load(url):
            calls.append(url)
            if url==FEEDS["AA_EKONOMI"]:raise HTTPError(url,429,"rate",{},None)
            return RAW
        state={"snapshots":{s:{"name":n} for s,n in NAMES.items()}}
        e,h=collect(state,list(NAMES),NOW,load,lambda:NOW)
        self.assertEqual(len(e),len(FEEDS)-1);self.assertEqual(h["errors"]["AA_EKONOMI_HTTP_429"],1)
        state["event_seen"]={key(VERSION,e[0]["symbol"],e[0]["id"]):NOW.isoformat()}
        e,h=collect(state,list(NAMES),NOW+timedelta(hours=1),load,lambda:NOW+timedelta(hours=1))
        self.assertEqual(len(e),len(FEEDS)-2);self.assertEqual(calls.count(FEEDS["AA_EKONOMI"]),1)
if __name__=="__main__":unittest.main()
