"""(1) 300 + 70 phát biểu thực tế qua pipeline RT-V2 cuối (chưa từng chấm tập này), web phát lại từ snapshot, 0 credit.
(2) Neo thời gian trên 61 phát biểu dev ViFactCheck có mốc tương đối, kho local v2."""
import sys, json, re, time, concurrent.futures as cf
from pathlib import Path
from datetime import date
sys.path.insert(0, 'D:/vfc_dev')
import pandas as pd, yaml, urllib.request
from sklearn.metrics import f1_score, accuracy_score, confusion_matrix
from src.system_builder import build_system, SystemOptions, load_config
from src.phobert_fact_checker import PhoBERTFactChecker
from src.query_enrichment import recency_class
from src.schemas import Evidence, RetrievedEvidence
OUT = Path('D:/vfc_exp/out'); DEV = Path('D:/vfc_dev'); M = 'D:/Vietnamese_Fact_Checking/'
LAB = ["SUPPORTED", "REFUTED", "NOT_ENOUGH_INFO"]
G = dict(recent_real="SUPPORTED", paraphrase="SUPPORTED", perturbed="REFUTED", fabricated="NOT_ENOUGH_INFO")
cfg = load_config(DEV); v = cfg['verification']
checker = PhoBERTFactChecker(M+v['model_path'], M+v['vncorenlp_dir'], v['max_length'], v['temperature'], v['decisive_min_confidence'], v['retrieval_rank_bias'], evidence_view=v['evidence_view'])

class Snap:
    def __init__(s, path, dates):
        s.d = {}
        for l in open(path, encoding='utf-8'):
            r = json.loads(l); s.d[re.sub(r'\s+', ' ', r['claim']).strip()] = r
        s.dates = dates
    def search(s, q, top_k=3):
        q = re.sub(r' ngày \d\d/\d\d/\d{4}$', '', q) if q not in s.d else q
        out = []
        for x in s.d[re.sub(r'\s+', ' ', q).strip()]['results'][:top_k]:
            e = dict(x['evidence']); e['published_at'] = s.dates.get(e['url']) or e.get('published_at')
            out.append(RetrievedEvidence(Evidence(**e), x['score']))
        return out

def score(d):
    return dict(n=len(d), acc=round(accuracy_score(d.gold, d.pred)*100, 1), macro_f1=round(f1_score(d.gold, d.pred, labels=LAB, average='macro', zero_division=0)*100, 1),
                f1=[round(x*100, 1) for x in f1_score(d.gold, d.pred, labels=LAB, average=None, zero_division=0)], cm=confusion_matrix(d.gold, d.pred, labels=LAB).tolist())
def run(opts, rows, web=None, tag=''):
    s = build_system(opts, config=cfg, root=DEV, web_retriever=web, verifier=checker); o = []
    for i, c, g, extra in rows:
        r = s.check(c); t = r['diagnostics'].get('temporal_gate') or {}
        o.append(dict(id=i, claim=c, gold=g, pred=r['verdict']['label'], extra=extra, gate=bool(t), kept=t.get('kept'), stale=t.get('dropped_stale'), undated=t.get('dropped_undated'), cited=[x['url'] for x in r['citations']], cited_dates=[x['published_at'] for x in r['citations']], n_ev=len(r['retrieval']['evidence']), web_error=r['diagnostics'].get('web_error')))
    d = pd.DataFrame(o); d.to_json(OUT/f'{tag}.json', orient='records', force_ascii=False, indent=1); m = score(d); m['web_errors'] = int(d.web_error.notna().sum())
    print(tag, json.dumps(m), flush=True); return d

if __name__ == '__main__':
    part = sys.argv[1]
    if part in ('web', 'all'):
        dates = json.loads((OUT/'web_dates.json').read_text(encoding='utf-8')) if (OUT/'web_dates.json').exists() else {}
        for f, s, sheet in (('dev70', 'realdev_web_snapshot_v2', 'PHIEU_DEV_THUC_TE'), ('real300', 'realworld_web_snapshot_v2', 'PHIEU_GAN_NHAN_NGUON_V1')):
            x = pd.read_excel(f'{M}data/evaluation/{sheet}.xlsx', sheet_name='Gán nhãn', header=3); x = x[x.claim.notna()]
            rows = [(a.claim_id, a.claim, G[a.group], a.group) for a in x.itertuples()]; web = Snap(f'{M}.cache/{s}.jsonl', dates); day = date(2026, 11, 26)
            for tag, o, w in ((f'{f}_local', SystemOptions(mode='local'), None), (f'{f}_web_nogate', SystemOptions(mode='hybrid', as_of=day, temporal_gate=False, time_enrich=False), web), (f'{f}_web_gate', SystemOptions(mode='hybrid', as_of=day), web)):
                d = run(o, rows, w, tag); print(d.groupby('extra').pred.value_counts().to_dict(), 'gate', int(d.gate.sum()), flush=True)
    if part in ('time', 'all'):
        x = pd.read_parquet(DEV/'data/processed/vifactcheck_group_split/dev.parquet'); x['c'] = x.Statement.map(recency_class); x = x[x.c.notna()]
        rows = [(int(i), r.Statement, LAB[int(r.labels)], r.c) for i, r in x.iterrows()]
        for day, dn in ((date(2023, 5, 1), '2023'), (date(2026, 12, 15), '2026')):
            for g, gn in ((False, 'off'), (True, 'on')):
                if not g and dn == '2026': continue     # gate tắt thì ngày tham chiếu không đổi gì ở kho local
                for ku in ((False, True) if g else (False,)):
                    d = run(SystemOptions(mode='hybrid', use_web=False, as_of=day, temporal_gate=g, keep_undated=ku), rows, None, f'time_{dn}_{gn}' + ('_keepundated' if ku else ''))
                    print('kết luận S/R:', int((d.pred != 'NOT_ENOUGH_INFO').sum()), 'còn bằng chứng:', int((d.n_ev > 0).sum()), 'stale', d.stale.sum(), 'undated', d.undated.sum(), flush=True)
