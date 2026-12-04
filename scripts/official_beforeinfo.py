"""Read the three public, date-addressed BOAT RACE before-info tables only."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from html.parser import HTMLParser
import re
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen

HOST = "www.boatrace.jp"
PATH = "/owpc/pc/race/beforeinfo"
def compact(s):
    return "".join(str(s).split())

class Tables(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.stack = [], []
        self.table = self.row = self.cell = None
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table":
            self.stack.append((self.table,self.row,self.cell))
            self.table, self.row, self.cell = [], None, None
        elif self.table is not None and tag == "tr":
            self.row = []
        elif self.row is not None and tag in ("td","th"):
            self.cell = {"text":[], "attrs":{}, "spans":{}}
        elif self.cell is not None and tag == "a":
            self.cell["attrs"]["href"] = attrs.get("href","")
        elif self.cell is not None and tag == "span":
            names = (attrs.get("class") or "").split()
            for name in ("table1_boatImage1Number","table1_boatImage1Time"):
                if name in names:
                    self.cell["spans"][name] = len(self.cell["text"])
    def handle_data(self, data):
        if self.cell is not None:
            self.cell["text"].append(data)
    def handle_endtag(self, tag):
        if tag in ("td","th") and self.cell is not None and self.row is not None:
            self.row.append(self.cell)
            self.cell = None
        elif tag == "tr" and self.row is not None and self.table is not None:
            self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.stack:
            self.tables.append(self.table)
            self.table,self.row,self.cell = self.stack.pop()

def tx(cell):
    return compact("".join(cell["text"]))

def q(url):
    return parse_qs(urlsplit(url).query)

def parse(html, *, race_no, venue_code, day, cutoff, racers):
    p=Tables()
    p.feed(html)
    ident = {"rno":[str(race_no)],"jcd":[f"{int(venue_code):02}"],"hd":[day]}
    proven = False
    times, start = {}, {}
    for t in p.tables:
        if len(t) < 2 or not t[0]:
            continue
        lead = tx(t[0][0])
        if lead == "レース" and t[1] and tx(t[1][0]) == "締切予定時刻":
            matching = [i for i,c in enumerate(t[0]) if tx(c) == f"{race_no}R" and
                        urlsplit(c["attrs"].get("href","")).path == PATH and
                        q(c["attrs"].get("href","")) == ident]
            if len(matching) == 1 and len(t[0])==len(t[1]):
                proven = tx(t[1][matching[0]]) == cutoff.strftime("%H:%M")
        if lead == "枠":
            headers = [tx(c) for c in t[0]]
            if headers[:6] != ["枠","写真","ボートレーサー","体重","展示タイム","チルト"]:
                continue
            for row in t[2:]:
                if len(row)<6 or not re.fullmatch("[1-6]", tx(row[0])):
                    continue
                lane=tx(row[0]); person=racers.get(lane) or {}
                href=row[2]["attrs"].get("href","")
                pid=q(href).get("toban",[""])[0]
                if (lane in times or not person.get("name") or tx(row[2]) != compact(person["name"])
                    or not re.fullmatch(r"\d{4}",pid)
                    or (person.get("number") and pid != str(person["number"]))):
                    raise ValueError("racer_identity_mismatch")
                a,b=tx(row[4]),tx(row[5])
                if not re.fullmatch(r"[5-9]\.\d{2}",a):
                    raise ValueError("missing_or_invalid_exhibition_time")
                times[lane]={"entry_number":int(lane),"exhibition_time":float(a)}
                if re.fullmatch(r"-?\d\.\d",b) and -1<=float(b)<=3:
                    times[lane]["tilt_adjustment"]=float(b)
        if lead == "スタート展示" and [tx(c) for c in t[1]] == ["コース","並び","ST"]:
            for course,row in enumerate(t[2:],1):
                if len(row)!=1: raise ValueError("invalid_start_rows")
                c=row[0]; sts=c["spans"]; txt=c["text"]
                a,b=sts.get("table1_boatImage1Number"),sts.get("table1_boatImage1Time")
                if a is None or b is None or b<=a:
                    raise ValueError("missing_start")
                lane=compact("".join(txt[a:b])); st=compact("".join(txt[b:]))
                if (not re.fullmatch("[1-6]",lane) or lane in start
                    or not re.fullmatch(r"(?:F|0)?\.\d{2}",st)):
                    raise ValueError("invalid_or_duplicate_start")
                start[lane]=(course,(-1 if st.startswith("F") else 1)*int(st[-2:])/100)
    if not proven or set(times)!=set("123456") or set(start)!=set("123456"):
        raise ValueError("official_race_or_six_boat_proof_missing")
    for lane,(course,st) in start.items():
        times[lane].update(course_number=course,start_timing=st)
    return {"racers":times}

def fetch_many(targets, *, fetch=urlopen, clock=lambda:datetime.now(timezone.utc)):
    """At most six imminent public requests, in parallel, no redirects off source."""
    def one(target):
        code,n,cutoff,race=target
        url=f"https://{HOST}{PATH}?hd={cutoff:%Y%m%d}&jcd={int(code):02}&rno={n}"
        key=f"{code}-{n}"
        try:
            if clock() >= cutoff-timedelta(minutes=3):
                raise ValueError("near_cutoff")
            with fetch(Request(url,headers={"User-Agent":"BOAT-LAB-research/0.2 (read-only)","Cache-Control":"no-cache"}),timeout=5) as response:
                final = urlsplit(response.geturl())
                if final.scheme!="https" or final.netloc!=HOST or final.path!=PATH or q(response.geturl())!=q(url):
                    raise ValueError("wrong_source_identity")
                raw=response.read(600001)
                encoding=response.headers.get_content_charset() or "utf-8"
            received=clock()
            if len(raw)>600000 or received>=cutoff-timedelta(minutes=3):
                raise ValueError("oversize_or_late")
            data=parse(raw.decode(encoding),race_no=int(n),venue_code=code,day=f"{cutoff:%Y%m%d}",cutoff=cutoff,racers=race["racers"])
            now=clock()
            if now>=cutoff-timedelta(minutes=3):
                raise ValueError("late_parse")
            return key,url,data,received.isoformat(),sha256(raw).hexdigest(),"OK"
        except (OSError,ValueError,KeyError,UnicodeError,TypeError,LookupError) as exc:
            return key,url,None,None,None,(str(exc) if isinstance(exc,ValueError) else type(exc).__name__)[:120]
    targets=sorted(targets,key=lambda x:(x[2],x[1]!="1",int(x[0])))[:6]
    with ThreadPoolExecutor(max_workers=6) as pool:
        return list(pool.map(one,targets))
