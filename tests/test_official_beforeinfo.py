import unittest
from datetime import datetime, timedelta
from email.message import Message
from types import SimpleNamespace
try:
    from scripts.official_beforeinfo import parse, fetch_many
except ModuleNotFoundError:
    from official_beforeinfo import parse, fetch_many

CUTOFF=datetime.fromisoformat("2026-12-04T09:53:00+09:00")
NAME=["三宅健太","金子賢志","小林愛実","品田直樹","中村尊","門間雄大"]
IDS=[4416,4539,5165,4077,4090,4895]
RACERS={str(i):{"name":n,"number":r} for i,(n,r) in enumerate(zip(NAME,IDS),1)}
VALUES=[6.67,6.69,6.64,6.76,6.76,6.71]
START=["F.03","F.03","F.10",".06",".07","F.07"]

def fixture(order=tuple(range(1,7))):
    a='<table><tr><th>レース</th><th><a href="/owpc/pc/race/beforeinfo?rno=4&amp;jcd=23&amp;hd=20261204">4R</a></th></tr><tr><td>締切予定時刻</td><td>09:53</td></tr></table>'
    b='<table><tr><th>枠</th><th>写真</th><th>ボートレーサー</th><th>体重</th><th>展示<br>タイム</th><th>チルト</th></tr><tr><th>調整重量</th></tr>'
    for i,(n,r,v) in enumerate(zip(NAME,IDS,VALUES),1):
        b+=f'<tbody><tr><td>{i}</td><td></td><td><a href="/owpc/pc/data/racersearch/profile?toban={r}">{"　".join(n)}</a></td><td>52kg</td><td>{v:.2f}</td><td>0.0</td></tr><tr><td>進入</td><td></td></tr></tbody>'
    c='<table><tr><th>スタート展示</th></tr><tr><th>コース</th><th>並び</th><th>ST</th></tr>'
    for lane in order:
        c+=f'<tr><td><div><span class="table1_boatImage1Number is-type{lane}">{lane}</span><span class="table1_boatImage1Line"><img src="boat.png"></span><span class="table1_boatImage1Time"> {START[lane-1]} </span></div></td></tr>'
    return a+b+"</table>"+c+"</table>"

class OfficialTests(unittest.TestCase):
    def parser(self,s):
        return parse(s,race_no=4,venue_code="23",day="20261204",cutoff=CUTOFF,racers=RACERS)["racers"]
    def test_observed_karatsu_layout(self):
        a=self.parser(fixture())
        self.assertEqual([a[str(i)]["exhibition_time"] for i in range(1,7)],VALUES)
        self.assertEqual([a[str(i)]["start_timing"] for i in range(1,7)],[-.03,-.03,-.10,.06,.07,-.07])
    def test_changed_entry_comes_from_row_order_not_lane(self):
        a=self.parser(fixture((2,1,3,4,6,5)))
        self.assertEqual(a["2"]["course_number"],1)
        self.assertEqual(a["6"]["course_number"],5)
    def test_reject_wrong_identity_cutoff_or_missing_measurement(self):
        for a,b in [("20261204","20261203"),("09:53","09:54"),("6.67","--"),("4416","4321"),("F.10","L.10")]:
            with self.subTest(a=a):
                with self.assertRaises(ValueError): self.parser(fixture().replace(a,b))
    def test_no_duplicate(self):
        with self.assertRaises(ValueError):self.parser(fixture((1,1,3,4,5,6)))
    def test_fetch_safety_and_clock(self):
        class Response:
            headers=Message()
            def __enter__(self):return self
            def __exit__(self,*exc):pass
            def geturl(self):return "https://www.boatrace.jp/owpc/pc/race/beforeinfo?hd=20261204&jcd=23&rno=4"
            def read(self,n):return fixture().encode()
        def fetch(req,timeout):
            self.assertTrue(req.full_url.startswith("https://www.boatrace.jp/"))
            return Response()
        t=[("23","4",CUTOFF,{"racers":RACERS})]
        self.assertEqual(fetch_many(t,fetch=fetch,clock=lambda:CUTOFF-timedelta(minutes=7))[0][-1],"OK")
        self.assertEqual(fetch_many(t,fetch=fetch,clock=lambda:CUTOFF-timedelta(minutes=3))[0][-1],"near_cutoff")
        clocks=iter([CUTOFF-timedelta(minutes=7),CUTOFF-timedelta(minutes=2)])
        self.assertEqual(fetch_many(t,fetch=fetch,clock=lambda:next(clocks))[0][-1],"oversize_or_late")
