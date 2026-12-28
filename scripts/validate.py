import json,re
from pathlib import Path
from urllib.parse import urlsplit
d=json.loads((Path(__file__).resolve().parents[1]/'docs/data/newsdesk.json').read_text())
ids=set()
for r in d['records']:
 assert r['id'] not in ids, 'Duplicate ID: '+r['id']
 ids.add(r['id'])
 assert r['type'] in ['news','qualification']
 assert r.get('title') and r.get('source') and urlsplit(r['url']).scheme=='https'
 assert isinstance(r['categories'],list) and r['categories']
 for k in ['date','added','updated']:
  assert (k=='date' and r[k]=='') or re.fullmatch(r'\d{4}-\d{2}-\d{2}',r[k]),(k,r)
 if r['type']=='qualification':
  for k in ['qualification','stage','year','start','end','exam','before','after']:
   assert k in r,(k,r)
  assert r['start']<=r['end']
  assert r['event'] in ['新規公表','変更']
assert all(x['status'] in ['ok','partial','error'] for x in d.get('sourceStatus',[]))
print(f"Validated {len(d['records'])} records; {len(d['runs'])} run logs")
