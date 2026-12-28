import unittest,sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import update as u
class UpdateTests(unittest.TestCase):
 def test_dates(self):
  self.assertEqual(u.parse_date('令和9年2月12日'),'2027-02-12')
  self.assertEqual(u.parse_date('2026年12月25日(金)掲載'),'2026-12-25')
  self.assertEqual(u.parse_date('2026/12/16'),'2026-12-16')
  self.assertEqual(u.parse_date('12.22',2026,True),'2026-12-22')
  self.assertEqual(u.parse_date('2026年13月1日'),'')
 def test_parse_mlit(self):
  s={'parser':'mlit','url':'https://www.mlit.go.jp/report/press/houdou202612.html','org':'国土交通省'}
  t=u.tree(b'<dl><dt>2026/12/28</dt><dd><a href="/report/press/test.html">BIM test release</a></dd><dd><a href="/report/press/test2.html">Civil engineering update</a></dd><dt>2026/12/25</dt><dd><a href="/report/press/test3.html">Safety release</a></dd></dl>',s['url'])
  out=u.parse_list(t,s);self.assertEqual([x['date'] for x in out],['2026-12-28','2026-12-28','2026-12-25'])
 def test_rowspan(self):
  t=u.tree('<table><tr><td rowspan="2">同一</td><td>A</td></tr><tr><td>B</td></tr></table>'.encode(), 'https://example.com')
  # lxml encoding auto-detection for synthetic fragment is not material here
  self.assertEqual(u.expanded_rows(t)[1][1],'B')
  self.assertEqual(u.expanded_rows(t)[0][0],u.expanded_rows(t)[1][0])
 def test_news_dedup(self):
  data={'records':[],'revisions':[]}
  r={'id':'news-test','type':'news','title':'BIM 試験的な技術資料','source':'公式','date':'2026-12-28','url':'https://example.com/n','added':'2026-12-28','updated':'2026-12-28','analysisMode':'自動分類'}
  self.assertEqual(u.merge_news(data,r,'2026-12-28'),(1,0))
  self.assertEqual(u.merge_news(data,r,'2026-12-29'),(0,0))
  self.assertEqual(len(data['records']),1)
 def test_qualification_update(self):
  data={'records':[],'revisions':[]}
  r=u.schedule_record('1級建築施工管理技術検定','第一次',2027,'2027-02-12','2027-02-26','7月18日','国土交通省','https://example.com/q')
  self.assertEqual(u.new_qual(data,r.copy(),'2026-12-28',{2027:'2026-12-15'}),(1,0))
  self.assertEqual(u.new_qual(data,r.copy(),'2026-12-29',{}),(0,0))
  self.assertEqual(u.new_qual(data,{**r,'end':'2027-02-27','after':'申込：2027-02-12 ～ 2027-02-27／試験：7月18日'},'2026-12-29',{}),(0,1))
  self.assertEqual(data['records'][0]['event'],'変更')
  self.assertEqual(data['records'][0]['added'],'2026-12-28')
  self.assertEqual(data['records'][0]['date'],'')
  self.assertEqual(len(data['revisions']),1)
 def test_invalid_period(self):
  with self.assertRaises(ValueError):u.period('未定',2027)
  with self.assertRaises(ValueError):u.period('5月1日〜4月30日',2027)
if __name__=='__main__':unittest.main()
