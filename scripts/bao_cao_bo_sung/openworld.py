"""Đo BM25 + pipeline RT-V2 cuối (dev) khi trộn N đoạn báo ngoài ViFactCheck (BKAINewsCorpus) vào kho."""
import sys, json, re, time, random, argparse, os
from pathlib import Path
sys.path.insert(0, 'D:/vfc_dev'); sys.path.insert(0, 'D:/vfc_dev/scripts')
import numpy as np, pandas as pd, pyarrow.parquet as pq, yaml
from scipy import sparse
from sklearn.metrics import f1_score, accuracy_score, confusion_matrix
from src.io_utils import load_evidence_jsonl
from src.preprocessing import tokenize_for_retrieval, normalize_text
from src.schemas import Evidence, RetrievedEvidence
from build_vifactcheck_evidence import split_passages
OUT = Path('D:/vfc_exp/out'); DEV = 'D:/vfc_dev/'
LAB = ["SUPPORTED", "REFUTED", "NOT_ENOUGH_INFO"]

class SparseBM25:
    """Cùng công thức rank_bm25.BM25Okapi (k1=1.5,b=0.75,epsilon=0.25), ma trận thưa để chạy nhanh."""
    def __init__(self, items):
        self.evidence_items = items; vocab = {}; R=[]; C=[]; V=[]; dl=[]
        for i, it in enumerate(items):
            toks = tokenize_for_retrieval(it.content); dl.append(len(toks)); f = {}
            for t in toks: f[t] = f.get(t, 0) + 1
            for t, n in f.items(): R.append(i); C.append(vocab.setdefault(t, len(vocab))); V.append(n)
        dl = np.array(dl, float); N = len(items); R=np.array(R); C=np.array(C); V=np.array(V, float)
        df = np.bincount(C, minlength=len(vocab)); idf = np.log(N-df+.5) - np.log(df+.5)
        idf[idf < 0] = .25 * idf.mean()
        w = idf[C] * V * 2.5 / (V + 1.5*(1-.75+.75*dl[R]/dl.mean()))
        self.m = sparse.csc_matrix((w, (R, C)), shape=(N, len(vocab))); self.vocab = vocab
    def search(self, claim, top_k=3):
        s = np.zeros(self.m.shape[0])
        for t in tokenize_for_retrieval(claim):
            j = self.vocab.get(t)
            if j is not None:
                a, b = self.m.indptr[j], self.m.indptr[j+1]; s[self.m.indices[a:b]] += self.m.data[a:b]
        o = np.argsort(-s, kind='stable')[:top_k]
        return [RetrievedEvidence(self.evidence_items[i], float(s[i])) for i in o]

def shingles(t, n=8):
    w = tokenize_for_retrieval(t); return {hash(tuple(w[i:i+n])) for i in range(len(w)-n+1)}

def distractors(base, target, seed=42):
    cache = OUT / 'distractors.jsonl'
    if cache.exists(): return load_evidence_jsonl(cache)
    seen = set()
    for e in base: seen |= shingles(e.content)
    t = pq.read_table('D:/vfc_exp/s0.parquet'); pub = t.column('publish').to_pylist()
    idx = [i for i, p in enumerate(pub) if ((p or {}).get('$date') or '')[:4] in ('2021', '2022', '2023')]
    random.Random(seed).shuffle(idx); recs = []; st = dict(articles=0, near_dup_removed=0, too_short=0, years={})
    txt, link = t.column('text'), t.column('link')
    for i in idx:
        s = normalize_text(txt[i].as_py() or '')
        if len(s) < 400: st['too_short'] += 1; continue
        if len(shingles(s) & seen) >= 3: st['near_dup_removed'] += 1; continue
        st['articles'] += 1; d = pub[i]['$date']; st['years'][d[:4]] = st['years'].get(d[:4], 0) + 1
        for k, c in enumerate(split_passages(s, 700), 1):
            recs.append(dict(document_id=f'bkai_{i}', passage_id=f'bkai_{i}_p{k:03d}', content=c, source='BKAINewsCorpus', url='bkai:'+link[i].as_py(), published_at=d[:10]))
        if len(recs) >= target: break
    recs = recs[:target]; st['passages'] = len(recs)
    cache.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in recs), encoding='utf-8')
    (OUT/'distractors_stats.json').write_text(json.dumps(st, indent=1)); print(st, flush=True)
    return load_evidence_jsonl(cache)

def main():
    a = argparse.ArgumentParser(); a.add_argument('--levels', default='0,10000,50000,200000'); a.add_argument('--e2e', default=''); a = a.parse_args()
    base = load_evidence_jsonl(DEV+'data/evidence/vifactcheck_passages.jsonl'); extra = distractors(base, 200000)
    dev = pd.read_parquet(DEV+'data/processed/vifactcheck_group_split/dev.parquet'); checker = None
    e2e = {int(x) for x in a.e2e.split(',') if x}
    for n in map(int, a.levels.split(',')):
        t0 = time.time(); r = SparseBM25(base + extra[:n])
        if n == 0:
            from src.retriever import BM25Retriever
            ref = BM25Retriever(base); bad = 0
            for q in dev.Statement[:60]:
                x, y = ref.search(q, 5), r.search(q, 5); bad += [i.evidence.passage_id for i in x] != [i.evidence.passage_id for i in y]
            print('khác BM25 gốc:', bad, '/60', flush=True)
        rk = []; lat = []; ns = 0
        for q, u in zip(dev.Statement, dev.Url):
            t1 = time.perf_counter(); h = r.search(normalize_text(q), 10); lat.append((time.perf_counter()-t1)*1e3)
            urls = [x.evidence.url for x in h]; rk.append(urls.index(u)+1 if u in urls else 99); ns += any(z.startswith('bkai') for z in urls[:3])
        rk = np.array(rk); res = dict(extra=n, total=len(r.evidence_items), **{f'R@{k}': round(float((rk<=k).mean())*100, 2) for k in (1, 3, 5, 10)}, MRR10=round(float(np.where(rk<=10, 1/rk, 0).mean()), 4), p95_ms=round(float(np.percentile(lat, 95)), 1), claims_with_outside_passage_top3=int(ns))
        print(json.dumps(res), round(time.time()-t0), 's', flush=True)
        if n in e2e:
            from src.pipeline import FactCheckingPipeline
            from src.phobert_fact_checker import PhoBERTFactChecker
            v = yaml.safe_load(open(DEV+'configs/config.yaml', encoding='utf-8'))['verification']; M='D:/Vietnamese_Fact_Checking/'
            checker = checker or PhoBERTFactChecker(M+v['model_path'], M+v['vncorenlp_dir'], v['max_length'], v['temperature'], v['decisive_min_confidence'], v['retrieval_rank_bias'], evidence_view=v['evidence_view'])
            p = FactCheckingPipeline(retriever=r, checker=checker, top_k=3, minimal_pair=v['minimal_pair'], guard=v['guard']); rows = []
            for k, row in enumerate(dev.itertuples()):
                o, h = p.run(row.Statement)
                rows.append(dict(id=row.Index, gold=LAB[int(row.labels)], pred=o.label, conf=o.confidence, gold_rank=int(rk[k]), cite_ok=any(x.evidence.url == row.Url for x in h if x.evidence.passage_id in o.evidence_ids), cite_outside=any(x.evidence.url.startswith('bkai') for x in h if x.evidence.passage_id in o.evidence_ids)))
                if k % 200 == 0: print(k, round(time.time()-t0), flush=True)
            d = pd.DataFrame(rows); d.to_csv(OUT/f'e2e_dev_{n}.csv', index=False)
            res.update(acc=round(accuracy_score(d.gold, d.pred)*100, 2), macro_f1=round(f1_score(d.gold, d.pred, labels=LAB, average='macro')*100, 2), f1={l: round(x*100, 2) for l, x in zip(LAB, f1_score(d.gold, d.pred, labels=LAB, average=None))}, cm=confusion_matrix(d.gold, d.pred, labels=LAB).tolist(), cite_url_ok=round(d.cite_ok.mean()*100, 2)); print(json.dumps(res), flush=True)
        (OUT/f'level_{n}.json').write_text(json.dumps(res, indent=1)); del r
main()
