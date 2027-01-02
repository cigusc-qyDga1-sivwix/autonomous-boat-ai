"""Read explicit official race conditions, with pre-cutoff provenance.

No inference from wind speed, race result, or missing labels. Direction icon
codes are kept verbatim; they are not a bearing or a course advantage.
"""
import re
from datetime import timedelta
from html import unescape
from urllib.parse import urlsplit, parse_qs
from zoneinfo import ZoneInfo

JST = ZoneInfo("Asia/Tokyo")

def parse_conditions(page, *, venue, race, cutoff, captured, source_url):
    if not isinstance(race, int) or not 1 <= race <= 12:
        return None
    if cutoff.tzinfo is None or captured.tzinfo is None:
        return None
    if not timedelta(minutes=5) <= cutoff-captured <= timedelta(minutes=15):
        return None
    local = cutoff.astimezone(JST)
    day = local.strftime("%Y%m%d")
    u = urlsplit(source_url)
    expected = {"jcd":[f"{int(venue):02d}"], "rno":[str(race)], "hd":[day]}
    if (u.scheme, u.netloc, u.path) != ("https","www.boatrace.jp","/owpc/pc/race/beforeinfo") or parse_qs(u.query)!=expected:
        return None
    # The selected header (not the other 11 race links) and the schedule must
    # agree with the requested card. A redirected or stale card fails closed.
    headers = re.findall(r'<th([^>]*)>\s*<a href="([^"]*?/beforeinfo\?[^"]+)">\s*(\d+)R</a>\s*</th>', page)
    chosen = [(a,h,n) for a,h,n in headers if "is-thColor2" not in a]
    if len(chosen)!=1 or int(chosen[0][2])!=race or parse_qs(urlsplit(unescape(chosen[0][1])).query)!=expected:
        return None
    schedule = re.search(r'締切予定時刻</td>(.*?)</tr>', page, re.S)
    times = re.findall(r'<td[^>]*>\s*(\d{1,2}:\d{2})\s*</td>', schedule[1]) if schedule else []
    if len(times)!=12 or times[race-1]!=local.strftime("%H:%M"):
        return None
    title = re.search(r'<div class="title16__add2020">\s*<h3[^>]*>(.*?)</h3>(.*?)</div>\s*</div>', page, re.S)
    if not title:
        return None
    distance = re.search(r'<span>\s*(\d{3,4})m\s*</span>', title[1])
    label = re.search(r'<div class="title16_titleLabels__add2020">(.*)', title[2], re.S)
    labels = re.findall(r'<span[^>]*>\s*([^<]+?)\s*</span>', label[1]) if label else []
    board = "used" if "安定板使用" in labels else "not_indicated"
    return {
      "event_date":local.date().isoformat(),"venue_code":int(venue),"race":race,
      "cutoff_at":cutoff.isoformat(),"captured_at":captured.isoformat(),
      "source_url":source_url,"source_kind":"official_pre_cutoff_beforeinfo_label",
      "stabilizer_status":board,"distance_m":int(distance[1]) if distance else None,
      "labels":labels,
    }
