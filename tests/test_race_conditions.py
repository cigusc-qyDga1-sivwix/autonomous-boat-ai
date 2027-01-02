from datetime import datetime,timedelta
import unittest
from weather_lab.race_conditions import parse_conditions

CUT=datetime.fromisoformat("2027-01-02T22:41:00+09:00")
URL="https://www.boatrace.jp/owpc/pc/race/beforeinfo?rno=12&jcd=24&hd=20270102"
def fixture(label="安定板使用"):
    header='<th><a href="/owpc/pc/race/beforeinfo?rno=12&amp;jcd=24&amp;hd=20270102">12R</a></th>'
    schedule='<td>締切予定時刻</td>'+'<td>20:00</td>'*11+'<td>22:41</td></tr>'
    title='<div class="title16__add2020"><h3>予選特選<span>1200m</span></h3><div class="title16_titleLabels__add2020"><span>'+label+'</span></div></div>'
    return header+schedule+title
def parse(page,**kw):
    kwargs=dict(venue=24,race=12,cutoff=CUT,captured=CUT-timedelta(minutes=8),source_url=URL)
    kwargs.update(kw)
    return parse_conditions(page,**kwargs)
class TestConditions(unittest.TestCase):
    def test_board(self):
        x=parse(fixture());self.assertEqual(x["stabilizer_status"],"used");self.assertEqual(x["distance_m"],1200)
    def test_missing_label_not_false(self):
        self.assertEqual(parse(fixture(""))["stabilizer_status"],"not_indicated")
    def test_wrong_race(self):
        self.assertIsNone(parse(fixture().replace("12R","11R")))
    def test_wrong_date(self):
        self.assertIsNone(parse(fixture().replace("20270102","20270101")))
    def test_changed_cutoff(self):
        self.assertIsNone(parse(fixture().replace("22:41","22:42")))
    def test_after_cutoff(self):
        self.assertIsNone(parse(fixture(),captured=CUT+timedelta(minutes=1)))
    def test_stale(self):
        self.assertIsNone(parse(fixture(),captured=CUT-timedelta(minutes=16)))
    def test_wrong_url(self):
        self.assertIsNone(parse(fixture(),source_url=URL.replace("jcd=24","jcd=23")))
if __name__=="__main__":unittest.main()
