#!/usr/bin/env python3
"""Collect official construction information. Never infer unpublished exam dates."""
from __future__ import annotations
import argparse, concurrent.futures, datetime as dt, hashlib, json, re, time, unicodedata
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo
from lxml import html
from pypdf import PdfReader
from io import BytesIO

ROOT=Path(__file__).resolve().parent.parent
DATA=ROOT/'docs/data/newsdesk.json'
JST=ZoneInfo('Asia/Tokyo')
MLIT_PLAN='https://www.mlit.go.jp/tochi_fudousan_kensetsugyo/const/tochi_fudousan_kensetsugyo_const_fr1_000001_00055.html'
MONTH_RE=re.compile(r'(?:令和\s*(\d+|元)\s*年|((?:19|20)\d{2})\s*(?:年|[./-]))\s*(\d{1,2})\s*(?:月|[./-])\s*(\d{1,2})\s*(?:日)?')
MD_RE=re.compile(r'(?<!\d)(\d{1,2})\s*月\s*(\d{1,2})\s*日')
EXAM_NAMES={'建設機械':'machine','土木':'civil','建築':'build','電気工事':'elec','管工事':'pipe','電気通信工事':'tel','造園':'garden'}
CATS={
'BIM':r'\bBIM\b|\bCIM\b|BIM/CIM|オープンBIM|buildingSMART|建築情報モデル|施工BIM|BIMデータ',
'ICT・DX':r'\bDX\b|\bICT\b|\bAI\b|デジタル|ロボット|自動施工|遠隔操作|遠隔施工|無人化|点群|3D|情報化施工|i-Construction|スマート|センシング|自動化|オートメーション',
'安全衛生':r'労働災害|安全衛生|安全管理|墜落|転落|熱中症|大雪|冠水|危険|災害防止|石綿|アスベスト|安全対策|事故防止|災害対策|労災|保護具',
'制度改正':r'建設業法|建築基準法|改正|制度|告示|省令|施行|ガイドライン|検討会|審議会|規制|法令|予算案|基準|パブリックコメント',
'現場運用':r'施工|工法|現場|工程|品質|工事|施工管理|施工技術|設計|積算|維持管理|作業|工期|働き方',
'人材・働き方':r'人材|技能者|技術者|雇用|労働需給|賃金|処遇|人手不足|担い手|育成|外国人|働き方|労働時間|時間外|週休',
'資材・市場':r'資材|受注|統計|着工|市場|価格|需給|資材調達|材料|公共事業|投資|工事費',
'環境・省エネ':r'省エネ|脱炭素|CO2|GX|環境|リサイクル|廃棄物|再生材|カーボン|木造|循環'
}
ANGLE={
'BIM':('モデル・属性情報の受け渡しや干渉確認、図面と現場データの照合に関係する可能性。','BIMで現場の何が変わる？施工管理のチェックポイント'),
'ICT・DX':('ツールの適用条件、既存業務との連携や作業時間、安全性を確認する材料。','ICT・DXの新技術、施工管理の仕事はどう変わる？'),
'安全衛生':('現場のリスクアセスメント、作業計画・教育・周知に関わる可能性。対象範囲と具体的な対策は公式資料で確認。','現場で確認しておきたい安全対策チェックリスト'),
'制度改正':('適用範囲、施行日、経過措置、元請・下請への影響を確認。検討・案の段階と確定した制度を区別する。','何が変わる？施工管理が確認すべき制度のポイント'),
'現場運用':('工程・品質・安全・原価のどの管理項目に関係するか、現場条件に合わせて確認。','施工管理の現場で活用できる？チェックすべきポイント'),
'人材・働き方':('配置計画、人員確保、教育、処遇や働き方の見直しに関わる可能性。','建設業の働き方・人材育成の最新動向'),
'資材・市場':('工事量、調達・見積り、資材価格や工程計画の判断材料。地域・調査範囲の違いに留意。','数字から見る建設業界、現場への影響は？'),
'環境・省エネ':('仕様、資材選定、環境配慮、施工・維持管理の条件に関係する可能性。','建設現場の省エネ・脱炭素、実務への影響は？'),
'資格・要確認':('申込期間・受験資格・試験日の更新有無を指定試験機関の受検案内で確認。','資格試験を受ける前に確認したい最新のお知らせ')
}
RELEVANT=re.compile(r'建設|施工|建築|土木|建機|現場|技術検定|建設業|BIM|CIM|建物|インフラ|道路工事|労働災害|安全衛生|労働基準|熱中症|建材|公共工事|石綿|大雪|冠水',re.I)
IGNORE=re.compile(r'冬期休業|夏季休業|株主総会|株式分割|決算短信|役員人事|個人情報漏えい|不正アクセス|交通アクセス')
QUAL_TOPIC=re.compile(r'(?:試験|検定|受験|受検|建築士|建築設備士|電気工事士|電気主任技術者|消防設備士).*(?:日程|実施計画|申込|受付|延期|中止|変更|訂正|受[験検]案内|受[験検]要領)|(?:日程|申込|受付|延期|中止|変更|訂正).*(?:試験|検定|受験|受検|建築士|電気工事士|消防設備士)',re.I)
def norm(s):return ' '.join(unicodedata.normalize('NFKC',str(s or '')).split())
def text(e):return norm(e.text_content())
def iso(y,m,d):
 try:return dt.date(int(y),int(m),int(d)).isoformat()
 except (TypeError,ValueError):return ''
def parse_date(s,year=None,short=False):
 s=norm(s);m=MONTH_RE.search(s)
 if m:return iso(2018+(1 if m[1]=='元' else int(m[1])) if m[1] else int(m[2]),m[3],m[4])
 if short and year:
  m=re.fullmatch(r'(\d{1,2})\s*[./月]\s*(\d{1,2})\s*日?',s)
  if m:return iso(year,*m.groups())
 return ''
def canonical(u):
 p=urlsplit(u);return urlunsplit((p.scheme.lower(),p.netloc.lower().removeprefix('www.'),p.path.rstrip('/') or '/',p.query,''))
def digest(s):return hashlib.sha256(s.encode()).hexdigest()[:24]
def get(url):
 with urlopen(Request(url,headers={'User-Agent':'Mozilla/5.0 (compatible; ConstructionNewsDesk/1.0; official public information links)','Accept':'text/html,application/pdf,application/xml;q=0.9,*/*;q=0.5'}),timeout=22) as f:
  b=f.read(8_000_001)
  if len(b)>8_000_000:raise ValueError('取得上限8MBを超過')
  return b
def tree(b,url):return html.fromstring(b,base_url=url)
def valid_url(base,href):
 u=urljoin(base,href or '');p=urlsplit(u)
 if p.scheme!='https' or not p.netloc or href.startswith(('#','mailto:','javascript:')):return ''
 return urlunsplit((p.scheme,p.netloc,p.path,p.query,''))
def source_specs(today,lookback):
 # Month indexes retain actual publication dates; scan overlapping month archives.
 first=dt.date.fromisoformat(today)-dt.timedelta(days=lookback)
 end=dt.date.fromisoformat(today);months=[];m=end.replace(day=1)
 while m>=first.replace(day=1):
  months.append(m);m=(m-dt.timedelta(days=1)).replace(day=1)
 specs=[]
 for m in months:
  y=m.strftime('%Y%m')
  specs += [
   {'name':'国土交通省 報道発表 '+y,'org':'国土交通省','url':f'https://www.mlit.go.jp/report/press/houdou{y}.html','parser':'mlit','year':m.year},
   {'name':'厚生労働省 報道発表 '+y,'org':'厚生労働省','url':f'https://www.mhlw.go.jp/stf/houdou/houdou_list_{y}.html','parser':'mhlw','year':m.year}]
 for y in sorted({m.year for m in months},reverse=True):
  specs.append({'name':f'竹中工務店 {y}年','org':'竹中工務店','url':f'https://www.takenaka.co.jp/info/{y}.html','parser':'takenaka','year':y})
 specs += [
  {'name':'日本建設業連合会','org':'日本建設業連合会','url':'https://www.nikkenren.com/','parser':'generic'},
  {'name':'大林組 ニュース','org':'大林組','url':'https://www.obayashi.co.jp/news/','parser':'generic','company':True},
  {'name':'清水建設 ニュース','org':'清水建設','url':'https://www.shimz.co.jp/company/about/news-release/','parser':'generic','company':True},
  {'name':'国土交通省 建築BIM推進会議','org':'国土交通省','url':'https://www.mlit.go.jp/jutakukentiku/build/jutakukentiku_house_tk_000242.html','parser':'bim'},
  {'name':'国土交通省 BIM環境整備部会','org':'国土交通省','url':'https://www.mlit.go.jp/jutakukentiku/build/jutakukentiku_house_tk_000241.html','parser':'bim'},
  {'name':'国土交通省 施工管理技術検定実施計画','org':'国土交通省','url':MLIT_PLAN,'parser':'mlit_schedule'},
  {'name':'建設業振興基金','org':'建設業振興基金','url':'https://www.fcip-shiken.jp/topics/','parser':'generic','qual':True},
  {'name':'全国建設研修センター 重要なお知らせ','org':'全国建設研修センター','url':'https://www.jctc.jp/exam/important/','parser':'generic','qual':True},
  {'name':'日本建設機械施工協会','org':'日本建設機械施工協会','url':'https://jcmanet-shiken.jp/','parser':'generic','qual':True},
  {'name':'建築技術教育普及センター','org':'建築技術教育普及センター','url':'https://www.jaeic.or.jp/','parser':'generic','qual':True},
  {'name':'消防試験研究センター','org':'消防試験研究センター','url':'https://www.shoubo-shiken.or.jp/','parser':'generic','qual':True},
  {'name':'電気技術者試験センター','org':'電気技術者試験センター','url':'https://www.shiken.or.jp/ecee-overview/news/','parser':'generic','qual':True},
  {'name':'一級建築士試験','org':'建築技術教育普及センター','url':'https://www.jaeic.or.jp/shiken/1k/','parser':'architect','qualification':'一級建築士'},
  {'name':'二級建築士試験','org':'建築技術教育普及センター','url':'https://www.jaeic.or.jp/shiken/2k/','parser':'architect','qualification':'二級建築士'},
  {'name':'建築設備士試験','org':'建築技術教育普及センター','url':'https://www.jaeic.or.jp/shiken/bmee/','parser':'watch','qualification':'建築設備士'},
  {'name':'電気工事士試験','org':'電気技術者試験センター','url':'https://www.shiken.or.jp/construction/','parser':'watch','qualification':'電気工事士'},
  {'name':'電気主任技術者試験','org':'電気技術者試験センター','url':'https://www.shiken.or.jp/chief/','parser':'watch','qualification':'電気主任技術者'},
  {'name':'消防設備士試験','org':'消防試験研究センター','url':'https://www.shoubo-shiken.or.jp/shoubou/','parser':'watch','qualification':'消防設備士'}]
 # Official electrical exam PDF — next year's initial announcement normally appears in autumn.
 target=end.year+(1 if end.month>=10 else 0)
 era=target-2018
 specs.append({'name':f'電気工事士 {target}年度 日程PDF','org':'電気技術者試験センター',
 'url':f'https://www.shiken.or.jp/construction/upload/R{era:02d}denkounittei.pdf','parser':'electric_pdf','year':target})
 # Optional additional dated official indexes; checked-in config may override or add entries.
 config=ROOT/'scripts/sources.extra.json'
 if config.exists():specs+=json.loads(config.read_text())
 return specs

def item(a,spec,date,title=None,event=None):
 title=norm(title if title is not None else text(a)).removesuffix(' NEW').strip()
 u=valid_url(spec['url'],a.get('href',''))
 if not u or not date or len(title)<7 or len(title)>500:return None
 return {'title':title,'date':date,'url':u,'source':spec['org'],'event':event or ('公開' if spec['parser']=='mhlw' else '発表')}
def parse_list(t,spec):
 p=spec['parser'];out=[]
 def put(a,d,title=None,event=None):
  v=item(a,spec,d,title,event)
  if v:out.append(v)
 if p=='mlit':
  for dl in t.xpath('//dl[dt and dd]'):
   d=''
   for el in dl:
    if el.tag=='dt':d=parse_date(text(el))
    elif el.tag=='dd' and d:
     for a in el.xpath('.//a[@href]'):
      if '/report/press/' in urljoin(spec['url'],a.get('href','')):put(a,d)
 elif p=='mhlw':
  # group heading is publication date; only press-list links, not the header menu
  for a in t.xpath('//ul[contains(@class,"m-listNews")]//a[@href]'):
   headings=a.xpath('preceding::h3[contains(@class,"m-hdgLv3__hdg")][1]')
   if headings:put(a,parse_date(text(headings[0])),event='公開')
 elif p=='takenaka':
  for a in t.xpath('//a[dl/dt and dl/dd]'):
   d=parse_date(text(a.xpath('dl/dt')[0]),spec.get('year'),True)
   vals=[text(x) for x in a.xpath('dl/dd[not(contains(@class,"news_label"))]')]
   label=' '.join(text(x) for x in a.xpath('dl/dd[contains(@class,"news_label")]'))
   put(a,d,' '.join(vals),event='更新' if '更新' in label else '発表')
 else:
  # Common dated list patterns (dt/dd, time, class=date, news item).
  for dl in t.xpath('//dl[dt and dd]'):
   d=''
   for el in dl:
    if el.tag=='dt':d=parse_date(text(el))
    elif el.tag=='dd' and d:
     for a in el.xpath('.//a[@href]'):put(a,d)
  for a in t.xpath('//a[@href]'):
   # Date must be in a short explicit date/time element in same item; do not use arbitrary article date mentions.
   nodes=[a]+list(a.iterancestors())[:3];d='';title=None
   tn=a.xpath('.//*[contains(@class,"news__list__title") or contains(@class,"news-title") or contains(@class,"newsTitle")]')
   if tn:title=text(tn[0])
   for n in nodes:
    if n.tag in ('ul','nav','header','body','html','main'):break
    if len(text(n))>650:break
    els=n.xpath('.//time|.//*[contains(translate(@class,"DATE","date"),"date") or contains(@class,"published")] | ./dt')
    for el in els:
     if len(text(el))<35:
      d=parse_date(el.get('datetime') or text(el))
      if d:break
    if d:break
   if d:
    if title is None:
     title=text(a);title=MONTH_RE.sub('',title,count=1).strip() if MONTH_RE.match(title) else title
    put(a,d,title)
 result={}
 for r in out:
  key=canonical(r['url'])
  if key not in result or len(r['title'])>len(result[key]['title']):result[key]=r
 return list(result.values())
def classify(title,spec):
 if spec.get('qual'):
  if not QUAL_TOPIC.search(title):return None
  cats=['資格・要確認'];field='資格日程関連（要確認）'
 else:
  if IGNORE.search(title) or (not spec.get('company') and not RELEVANT.search(title)):return None
  cats=[c for c,pattern in CATS.items() if re.search(pattern,title,re.I)]
  if not cats:
   if not RELEVANT.search(title):return None
   cats=['現場運用']
  field='BIM / 建築' if 'BIM' in cats else ('土木' if re.search(r'土木|トンネル|道路|橋梁|河川|砂防',title) else ('建築' if re.search(r'建築|住宅|建物',title) else '建設全般'))
 return cats,field
def make_news(r,spec,today):
 c=classify(r['title'],spec)
 if not c:return None
 cats,field=c;primary=next((x for x in ['資格・要確認','BIM','安全衛生','制度改正','ICT・DX','人材・働き方','資材・市場','環境・省エネ','現場運用'] if x in cats),'現場運用')
 impact,angle=ANGLE[primary]
 event=r['event'];title=r['title']
 # An official headline is a pointer, not a generated factual assertion.
 if spec.get('qual'):
  event='日程関連・要確認';summary='公式試験機関のお知らせ。実際の新規公表・変更内容を原文で確認する必要があります。自動で日程変更とは判定していません。'
 else:summary='公式の見出しを収集しました。対象範囲・条件・詳細は一次情報をご確認ください。'
 if '開催' in title and ('します' in title or '開催予定' in title):event='開催発表'
 return {**r,'event':event,'summary':summary,'impact':impact,'angle':angle,'id':'news-'+digest(canonical(r['url'])),'type':'news','field':field,'categories':cats,'priority':'高' if primary in ['安全衛生','制度改正','資格・要確認','BIM'] else '中','added':today,'updated':today,'analysisMode':'自動分類・参考案'}
def expanded_rows(table):
 grid={}
 for i,tr in enumerate(table.xpath('.//tr')):
  col=0
  for cell in tr.xpath('./td|./th'):
   while (i,col) in grid:col+=1
   val=text(cell);rs=int(cell.get('rowspan','1'));cs=int(cell.get('colspan','1'))
   if rs>30 or cs>15:raise ValueError('想定外の表構造')
   for j in range(i,i+rs):
    for k in range(col,col+cs):
     if (j,k) in grid:raise ValueError('表セル重複')
     grid[j,k]=val
   col+=cs
 return [[grid.get((i,j),'') for j in range(max(c for r,c in grid if r==i)+1)] for i in range(max(r for r,c in grid)+1)]
def period(s,year):
 s=norm(s);matches=MD_RE.findall(s)
 if len(matches)!=2:raise ValueError('受付期間の日付を2件読めない: '+s)
 a,b=(iso(year,*v) for v in matches)
 if not a or not b or a>b:raise ValueError('受付期間が不正: '+s)
 return a,b
def exam_normal(s):return re.sub(r'[\s()・、,~～]+','',norm(s))
def schedule_record(name,stage,y,start,end,exam,source,url,notes=''):
 return {'id':'q-'+digest('|'.join([name,str(y),stage])),'type':'qualification','title':name+' '+stage,'qualification':name,'stage':stage,'year':f'{y}年度（令和{y-2018}年度）','date':'','field':'施工管理技術検定' if '施工管理' in name else name,'categories':['資格'],'priority':'高','event':'新規公表','start':start,'end':end,'exam':exam,'summary':notes,'before':'既公表情報なし（新規公表）','after':f'申込：{start or "未公表"} ～ {end or "未公表"}／試験：{exam}','source':source,'url':url}
def parse_mlit_schedule(t,spec,today):
 groups={}
 for table in t.xpath('//table'):
  headings=[text(x) for x in table.xpath('preceding::*[self::strong or self::h2 or self::h3 or self::b]') if '技術検定スケジュール' in text(x)]
  if not headings:continue
  m=re.search(r'令和\s*(\d+)\s*年度',headings[-1])
  if not m:continue
  y=int(m[1])+2018
  if y<dt.date.fromisoformat(today).year:continue
  rows=expanded_rows(table)
  if len(rows)<3 or '検定種目' not in rows[0][0]:continue
  groups.setdefault(y,[]).append(rows)
 out=[]
 for y,tables in groups.items():
  if y!=max(groups):continue
  if len(tables)!=3:raise ValueError(f'{y}年度の表構造が想定外（{len(tables)}表）')
  for index,rows in enumerate(tables):
   grade=1 if index==0 else 2
   seen=set()
   for r in rows[2:]:
    name=re.sub(r'[\s※\d]+','',r[0]);slug=EXAM_NAMES.get(name)
    if not slug or len(r)!=7:raise ValueError('検定表の未対応行: '+str(r))
    seen.add(name)
    for offset,stage in [(1,'第一次' if index!=2 else '第一次（前期）'),(4,'第二次' if index!=2 else '第一次（後期）・第二次')]:
     a,b=period(r[offset],y);exam=norm(r[offset+1]);exam=re.sub(r'\s+','',exam)
     if not MD_RE.search(exam):raise ValueError('試験日を読み取れません: '+exam)
     notes=''
     if '※1' in r[offset]:
      m=re.search(r'第一次検定のみの受検者は\s*、?\s*(\d+月\d+日)まで申込可能',text(t))
      if m:notes='第一次のみの申込は'+m[1]+'まで可能。'
     if '※3' in r[offset]:
      m=re.search(r'インターネット申込は[、,]?\s*(\d+月\d+日)から',text(t))
      if m:notes='後期のインターネット申込は'+m[1]+'から。'
     if index==2 and name=='土木' and offset==1:notes='前期の対象は種別「土木」のみ。'
     out.append(schedule_record(f'{grade}級{name}施工管理技術検定',stage,y,a,b,exam,spec['org'],spec['url'],notes))
   expected=set(EXAM_NAMES) if index==0 else ({'建設機械'} if index==1 else set(EXAM_NAMES)-{'建設機械'})
   if seen!=expected:raise ValueError(f'{y}年度 {grade}級の検定区分欠落: {expected-seen}')
 if not out:raise ValueError('現年度以降の日程表を取得できません')
 return out
def parse_electric_pdf(b,spec):
 reader=PdfReader(BytesIO(b));alltext="\n".join(page.extract_text(extraction_mode="layout") for page in reader.pages)
 first=norm(alltext[:350]);m=re.search(r"令和\s*(\d+)\s*年度電気工事士試験",first)
 if not m or int(m[1])+2018!=spec["year"]:raise ValueError("PDFの対象年度を照合できません")
 if "CBT" not in alltext:raise ValueError("未対応のPDF試験形式")
 lines=alltext.splitlines()
 def dates(line):return MD_RE.findall(norm(line))
 def locate(pattern):
  return next((i for i,l in enumerate(lines) if re.search(pattern,norm(l))),-1)
 app=locate(r"受験申込み受付期間")
 cbt=next((i for i,l in enumerate(lines) if i>app+2 and re.search(r"CBT\s*方式",norm(l)) and len(dates(l))==4 and i>0 and len(dates(lines[i-1]))==4 and re.search(r"学",norm(lines[i-1]))),-1)
 skill=next((i for i,l in enumerate(lines) if "技能試験" in l and len(dates(l))==4),-1)
 if min(app,cbt,skill)<0:raise ValueError("PDFの受付・学科・技能行を特定できません")
 a,e,cs,ce,sk=[dates(lines[i]) for i in [app,app+1,cbt-1,cbt,skill]]
 if any(len(x)!=4 for x in [a,e,cs,ce,sk]):raise ValueError("4期の試験日付を一意に抽出できません")
 alternate=dates(lines[skill+2]) if skill+2<len(lines) and "又は" in lines[skill+1] else []
 if len(alternate)!=2:raise ValueError("第二種技能試験の候補日を読み取れません")
 def jp(v):return f"{int(v[0])}月{int(v[1])}日"
 y=spec["year"];out=[]
 for i,(name,stage) in enumerate([("第一種電気工事士","上期"),("第一種電気工事士","下期"),("第二種電気工事士","上期"),("第二種電気工事士","下期")]):
  start,end=iso(y,*a[i]),iso(y,*e[i])
  if not start or not end or start>end:raise ValueError("受付期間が不正")
  exam=f"学科{jp(cs[i])}～{jp(ce[i])}、技能{jp(sk[i])}"
  if i>=2:
   v=alternate[i-2];exam+="又は"+(f"{int(v[1])}日" if sk[i][0]==v[0] else jp(v))
  r=schedule_record(name,stage,y,start,end,exam,spec["org"],spec["url"],"学科試験はCBT方式。会場予約・試験地別の日程は公式案内をご確認ください。")
  r["field"]="電気工事士";out.append(r)
 return out

def extract_architect(t,spec,today):
 # The official page has headings for internet application and exam dates.
 # Work only when 2 dates in the application section and both labeled exams are unambiguous.
 blocks=t.xpath('//h4[contains(.,"受験申込") and contains(.,"受付期間")]|//h3[contains(.,"受験申込") and contains(.,"受付期間")]')
 if not blocks:raise ValueError('申込受付期間の見出しを確認できません')
 def following(h):
  vals=[]
  for e in h.itersiblings():
   if e.tag in ['h2','h3','h4']:break
   vals.append(text(e))
  return ' '.join(vals)
 app=following(blocks[0]);exh=t.xpath('//h4[normalize-space(.)="試験日"]|//h3[normalize-space(.)="試験日"]')
 if not app or not exh:raise ValueError('申込または試験日セクションを解釈できません')
 exam=following(exh[0]);ms=list(MONTH_RE.finditer(app));dates=[parse_date(m[0]) for m in ms]
 if len(dates)!=2 or not all(dates):raise ValueError('申込受付期間を一意に読み取れません')
 year=int(dates[0][:4])
 if year<dt.date.fromisoformat(today).year:return []
 if dates[0]>dates[1]:raise ValueError('申込日付の順序が不正')
 acad=re.search(r'学科の試験\s*(.{0,80})',exam);design=re.search(r'設計製図の試験\s*(.{0,80})',exam)
 if not acad or not design:raise ValueError('学科・設計製図の区分を解釈できません')
 out=[]
 for stage,match in [('学科',acad),('設計製図',design)]:
  d=parse_date(match[1])
  if not d or not d.startswith(str(year)):raise ValueError('試験年の照合に失敗')
  out.append(schedule_record(spec['qualification'],stage,year,*dates, f'{int(d[5:7])}月{int(d[8:10])}日',spec['org'],spec['url'],'指定試験機関の受験要領を確認してください。'))
 return out
def watch_text(t):
 # Extract only source's main content; never publish raw text. Hash is kept in state.
 node=(t.xpath('//main|//*[@id="main"]|//*[@id="contents"]|//*[@role="main"]') or [t])[0]
 for e in node.xpath('.//script|.//style|.//nav|.//header|.//footer'):
  e.drop_tree()
 lines=[norm(s) for s in node.itertext() if len(norm(s))>3]
 # Dates and schedule headings only; navigation changes outside schedule not relevant.
 selected=[s for s in lines if re.search(r'試験日程|申込受付|受付期間|試験日|令和\d+年度|延期|中止|変更',s) or MONTH_RE.search(s)]
 return '\n'.join(selected)[:40000]
def load_source(s):
 try:return s,get(s['url']),None
 except Exception as e:return s,None,f'{type(e).__name__}: {str(e)[:170]}'
def merge_news(data,record,today):
 old=next((x for x in data['records'] if x['type']=='news' and canonical(x['url'])==canonical(record['url'])),None)
 if old:
  # Same source with a revised headline: update only if explicit dated listing advanced or headline differs
  if old.get('analysisMode') and (old['date']!=record['date'] or old['title']!=record['title']):
   prev=old.copy();old.update(record,id=old['id'],added=old['added'],updated=today)
   data['revisions'].insert(0,{'id':digest(old['id']+today+record['title']),'record_id':old['id'],'at':now_str(),'title':old['title'],'before':prev['title'],'after':old['title']});return (0,1)
  return (0,0)
 data['records'].append(record);return (1,0)
def now_str():return dt.datetime.now(JST).isoformat(timespec='seconds')[:19]
def valid_schedule(r):
 return bool(r.get('start') and r.get('end') and r.get('exam') and r['start']<=r['end'])
def new_qual(data,r,today,notice_dates):
 if not valid_schedule(r):raise ValueError('不完全な日程レコード')
 old=next((x for x in data['records'] if x['type']=='qualification' and x.get('qualification')==r['qualification'] and x.get('year')==r['year'] and x.get('stage')==r['stage']),None)
 year=int(r['year'][:4])
 if old:
  if old.get('start')==r['start'] and old.get('end')==r['end'] and exam_normal(old.get('exam'))==exam_normal(r['exam']):return (0,0)
  before=f'申込：{old.get("start")} ～ {old.get("end")}／試験：{old.get("exam")}'
  old.update({**r,'id':old['id'],'added':old['added'],'updated':today,'date':'','event':'変更','before':before,'summary':(r.get('summary') or '')+' 公表日が資料から確認できないため空欄。検出日：'+today})
  data['revisions'].insert(0,{'id':digest(old['id']+today+r['after']),'record_id':old['id'],'at':now_str(),'title':old['title'],'before':before,'after':old['after']});return (0,1)
 r['date']=notice_dates.get(year,'') if '施工管理' in r['qualification'] else ''
 if not r['date']:r['summary']=(r.get('summary') or '')+' 公表日が特定できないため空欄。検出日：'+today
 r.update(added=today,updated=today);data['records'].append(r);return (1,0)

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--today',default=dt.datetime.now(JST).date().isoformat());parser.add_argument('--lookback',type=int,default=21);parser.add_argument('--data',type=Path,default=DATA);parser.add_argument('--fixtures',type=Path,help='テスト用の保存済みHTML。ファイル名はURLのsha256先頭24文字.html');parser.add_argument('--dry-run',action='store_true');args=parser.parse_args()
 today=args.today;date=dt.date.fromisoformat(today);data=json.loads(args.data.read_text());data.setdefault('revisions',[]);data.setdefault('runs',[]);data.setdefault('sourceState',{})
 lookback=max(1,min(90,args.lookback));start=(date-dt.timedelta(days=lookback)).isoformat();specs=source_specs(today,lookback)
 if args.fixtures:
  fetched=[(s,(args.fixtures/(digest(s['url'])+'.html')).read_bytes(),None) if (args.fixtures/(digest(s['url'])+'.html')).exists() else (s,None,'テスト用HTMLなし') for s in specs]
 else:
  with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:fetched=list(ex.map(load_source,specs))
 statuses=[];added=changed=0;notice_dates={};pending_schedules=[]
 def status(s,state,note):statuses.append({'name':s['name'],'url':s['url'],'at':now_str(),'status':state,'note':note})
 for s,b,error in fetched:
  if error:status(s,'error',error);continue
  try:
   p=s['parser']
   if p=='electric_pdf':
    out=parse_electric_pdf(b,s);pending_schedules.extend(out);status(s,'ok',f'{len(out)}期の受付・試験日程をPDFから比較');continue
   t=tree(b,s['url'])
   if p=='mlit_schedule':
    out=parse_mlit_schedule(t,s,today);pending_schedules.extend(out);status(s,'ok',f'{len(out)}区分を解析、既存日程と照合')
   elif p=='architect':
    try:
     out=extract_architect(t,s,today);pending_schedules.extend(out);status(s,'ok',f'{len(out)}区分を解析（旧年度のみなら0）')
    except ValueError as e:
     # A change candidate is generated only after a prior successful snapshot.
     watch(s,t,data,today,lambda x,y:status(s,x,y),str(e))
   elif p=='watch':
    watch(s,t,data,today,lambda x,y:status(s,x,y),'日程の構造が一定でないため原文確認方式')
   elif p=='bim':
    headings=t.xpath('//h2|//h3');h=next((text(n) for n in headings if 'BIM' in text(n) and parse_date(text(n))), '')
    if not h:raise ValueError('会議名・開催日を確認できません')
    d=parse_date(h);materials=t.xpath('//a[contains(@href,".pdf")]')
    # meeting date is not necessarily publication date
    if start<=d<=today and materials:
     raw={'title':re.sub(r'\s+',' ',h)+'（会議資料）','date':d,'source':s['org'],'url':s['url'],'event':'開催日（資料掲載確認）'}
     r=make_news(raw,s,today)
     if r:
      r['summary']='公式会議ページで資料掲載を確認。表示日は開催日であり資料公開日とは限りません。'
      # some meeting pages reused at same URL; derive meeting-specific key and skip older record by title
      old=next((x for x in data['records'] if x['id']==r['id'] and x['date']==d),None)
      if not old:
       r['id']='bim-'+digest(s['url']+'|'+d)
       if not any(x['id']==r['id'] for x in data['records']):data['records'].append(r);added+=1
    status(s,'ok',f'開催日 {d}／PDF資料 {len(materials)}件確認')
   else:
    items=parse_list(t,s)
    if not items:raise ValueError('日付付き記事リンクを読み取れません（ページ構造変更・動的表示等）')
    found=0
    for x in items:
     if s['parser']=='mlit':
      m=re.search(r'令和\s*(\d+)\s*年度.*技術検定.*(?:スケジュール|実施計画).*公表',x['title'])
      if m:notice_dates[int(m[1])+2018]=x['date']
     if not start<=x['date']<=today:continue
     r=make_news(x,s,today)
     if r:
      a,c=merge_news(data,r,today);added+=a;changed+=c;found+=1
    status(s,'ok',f'日付付きリンク {len(items)}件／対象期間の候補 {found}件')
  except Exception as e:status(s,'error',f'{type(e).__name__}: {str(e)[:200]}')
 for r in pending_schedules:
  a,c=new_qual(data,r,today,notice_dates);added+=a;changed+=c
 # watch records are added separately and only when content changed
 watched_added=sum(1 for x in data['records'] if x.pop('_watch_new',False));added+=watched_added
 errs=sum(x['status']=='error' for x in statuses);partial=sum(x['status']=='partial' for x in statuses)
 data['sourceStatus']=statuses
 data['runs'].insert(0,{'id':'run-'+digest(now_str()+today+str(len(data['runs']))),'at':now_str(),'added':added,'changed':changed,'note':f'{start}〜{today}（JST）の公式ソース確認。取得成功 {len(statuses)-errs-partial}、要確認 {partial}、取得失敗 {errs}。失敗・要確認は日次履歴の取得状況を参照。未取得の情報は推測していません。'})
 data['records'].sort(key=lambda x:(x.get('date',''),x.get('updated',''),x['id']),reverse=True)
 data['runs']=data['runs'][:730];data['revisions']=data['revisions'][:5000]
 print(json.dumps({'added':added,'changed':changed,'errors':errs,'partial':partial,'sources':len(statuses),'records':len(data['records'])},ensure_ascii=False))
 for x in statuses:print(f"{x['status']:7} {x['name']}: {x['note']}")
 if not args.dry_run:
  dest=args.data.with_suffix('.tmp');dest.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n');dest.replace(args.data)
 return 0
def watch(s,t,data,today,emit,reason):
 snapshot=watch_text(t)
 if len(snapshot)<25:raise ValueError('日程関連テキストが取得できない')
 key=digest(s['url']);h=digest(snapshot);prev=data['sourceState'].get(key)
 data['sourceState'][key]={'fingerprint':h,'checked':today}
 if prev and prev.get('fingerprint')!=h:
  id='watch-'+digest(key+h)
  if not any(x['id']==id for x in data['records']):
   name=s.get('qualification',s['name']);impact,angle=ANGLE['資格・要確認']
   data['records'].append({'id':id,'type':'news','title':name+'の公式日程関連ページに更新を検出（要確認）','date':'','field':'資格日程関連（要確認）','categories':['資格・要確認'],'priority':'高','event':'更新検出','summary':'前回取得時と日程関連テキストが異なります。日程そのものの変更とは限りません。公表日は特定できないため、追加日および原文を確認してください。','impact':impact,'angle':angle,'source':s['org'],'url':s['url'],'added':today,'updated':today,'analysisMode':'原文確認候補','_watch_new':True})
 emit('partial',reason+'。'+('前回との差分あり。確認候補を追加' if prev and prev.get('fingerprint')!=h else ('前回との差分なし' if prev else '初回スナップショットを保存')))
if __name__=='__main__':raise SystemExit(main())
