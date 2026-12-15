import sys,json
sys.path.insert(0,'D:/Vietnamese_Fact_Checking')
import urllib.request
from src.web_retriever import published_date
from importlib.util import spec_from_file_location,module_from_spec
s=spec_from_file_location('qe','D:/vfc_dev/src/query_enrichment.py'); q=module_from_spec(s); s.loader.exec_module(q)
U=set()
for f in('realdev_web_snapshot_v2','realworld_web_snapshot_v2'):
    for l in open(f'D:/Vietnamese_Fact_Checking/.cache/{f}.jsonl',encoding='utf-8'):
        d=json.loads(l)
        if q.recency_class(d['claim']): U|={x['evidence']['url'] for x in d['results']}
o={}
for u in sorted(U):
    try: o[u]=published_date(urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'Mozilla/5.0'}),timeout=15).read().decode('utf-8','ignore'))
    except Exception as e: o[u]=None; print(u,e)
json.dump(o,open('D:/vfc_exp/out/web_dates.json','w',encoding='utf-8'),indent=1); print(o)
