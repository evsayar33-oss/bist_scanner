"""Authorized normalized KAP feed adapter; not an undocumented KAP scraper."""
import json
import os
import tempfile
import time
from datetime import datetime, timezone
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from pathlib import Path
from event_context import MAX_INPUT, MAX_EVENTS
from fsi_sources import authorized

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def fetch_authorized(url,token,now,opener=None,sleep=time.sleep):
    p=urlsplit(url)
    if p.scheme!="https" or not p.hostname or p.username or p.password or p.fragment:
        raise ValueError("invalid HTTPS feed endpoint")
    if not token or len(token)>4096 or "\n" in token or "\r" in token:
        raise ValueError("missing or malformed feed token")
    request=Request(url,headers={"Authorization":"Bearer "+token,"Accept":"application/json","User-Agent":"BIST-FSI authorized feed/1"})
    opener=opener or build_opener(NoRedirect())
    for attempt in range(2):
        try:
            with opener.open(request,timeout=20) as response:
                raw=response.read(MAX_INPUT+1)
            break
        except HTTPError as exc:
            if exc.code not in (429,500,502,503,504) or attempt:raise
            sleep(5)
        except (URLError,TimeoutError):
            if attempt:raise
            sleep(5)
    if len(raw)>MAX_INPUT:raise ValueError("feed capacity exceeded")
    rows=json.loads(raw)
    if not isinstance(rows,list) or len(rows)>MAX_EVENTS:raise ValueError("feed schema")
    # Source-provided clocks are retained for archival input only. Automatic live
    # ingestion must use the actual system observation time, not an old timestamp.
    captured=datetime.now(timezone.utc)
    if captured<now:captured=now
    for row in rows:
        if not isinstance(row,dict):raise ValueError("feed row")
        row["first_seen"]=captured.isoformat()
        row.pop("observed_at",None)
    with tempfile.TemporaryDirectory() as directory:
        path=Path(directory)/"feed.json";path.write_text(json.dumps(rows))
        return authorized(path,captured.isoformat())

def configured_feed(now,env=None):
    env=os.environ if env is None else env
    url=env.get("BIST_DISCLOSURES_FEED_URL","");token=env.get("BIST_DISCLOSURES_FEED_TOKEN","")
    if not url and not token:return [],"AUTHORIZED_FEED_NOT_CONFIGURED"
    if not url or not token:return [],"AUTHORIZED_FEED_CONFIG_INCOMPLETE"
    try:
        rows=fetch_authorized(url,token,now)
        return rows,"AUTHORIZED_FEED_READY" if rows else "AUTHORIZED_FEED_EMPTY"
    except (ValueError,OSError,TypeError):
        return [],"AUTHORIZED_FEED_UNAVAILABLE"
