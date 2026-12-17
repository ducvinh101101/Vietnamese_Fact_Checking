"""Ablation hệ thống kiểm tra nguồn trên phiếu dev 70 phát biểu thực tế: mỗi lần tắt hoặc đổi MỘT khối.

Chỉ phát lại bản ghi web (không gọi Tavily, 0 credit). Không chạy trên tập 300 và không dùng để chọn cấu hình.
Ngưỡng giữ nguyên như cấu hình đang dùng, không dò lại cho từng biến thể.

    python scripts/ablate_source_attribution.py
    python scripts/ablate_source_attribution.py --vifactcheck   # 1.252 ca dev ViFactCheck, chỉ kho local
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np

from scripts.evaluate_source_attribution_realworld import ReplayWeb, load_snapshot, summarise
from src import source_attribution as sa
from src.hybrid_retriever import FusedRetriever
from src.realworld_labels import load_labeled_claims
from src.source_attribution_factory import build_local_retriever, build_scorer, build_verifier, load_config
from src.source_reranker import LexicalSourceScorer

FORM = ROOT / "data/evaluation/PHIEU_DEV_THUC_TE.xlsx"
SNAPSHOT = ROOT / ".cache/realdev_web_snapshot_v2.jsonl"
OUTPUT = ROOT / "outputs/metrics/source_attribution_realdev_ablation.json"
RULE_PREFIXES = ("số ", "thời gian ")
ORIGINAL_CHECK = sa.check_facets


def check_without_number_rule(claim: str, passage: str) -> sa.FacetCheck:
    """Bỏ mọi tác động của số, ngày lên quyết định (điểm trùng từ L không đổi)."""
    facets = ORIGINAL_CHECK(claim, passage)
    keep = lambda items: [m for m in items if not m.startswith(RULE_PREFIXES)]  # noqa: E731
    return sa.FacetCheck(facets.matched, keep(facets.conflicting), keep(facets.missing))


def paired_ci(base: list[dict], other: list[dict], draws: int = 2000, seed: int = 42) -> list[float]:
    """CI 95% của chênh lệch accuracy (điểm %) so với cấu hình đầy đủ, bootstrap ghép cặp."""
    diff = np.array([(b["expected"] == b["predicted"]) * 1.0 - (a["expected"] == a["predicted"])
                     for a, b in zip(base, other)])
    rng = np.random.default_rng(seed)
    means = diff[rng.integers(0, len(diff), (draws, len(diff)))].mean(axis=1) * 100
    return [round(float(v), 1) for v in np.percentile(means, [2.5, 97.5])]


def vifactcheck_dev() -> None:
    """Luật số/ngày và verifier trên 1.252 ca dev ViFactCheck (năm nhóm, 300 ca gốc mỗi nhóm, seed 42)."""
    import pandas as pd

    from scripts import evaluate_source_attribution as ev

    base = load_config()
    cases = ev.build_cases(pd.read_parquet(ROOT / "data/processed/vifactcheck_group_split/dev.parquet"), 1500, 42)
    local = build_local_retriever(base)
    d = base["decision"]
    report, rows = {}, {}
    for model in (base["verifier"]["model_path"], "models/rt_v2_balanced/best_model", None):
        verifier = None
        if model:
            config = copy.deepcopy(base)
            config["verifier"]["model_path"] = model
            verifier = build_verifier(config)
        pipeline = sa.SourceAttributionPipeline(
            local, build_scorer(base, verifier) if verifier else LexicalSourceScorer(), verifier,
            sa.AttributionThresholds(**d["thresholds"]), candidate_k=int(d["candidate_k"]), assess_k=int(d["assess_k"]),
            require_claim_numbers=bool(d["require_claim_numbers"]), article_digest=d.get("article_digest"))
        stored = ev.assess_all(pipeline, cases, local)
        for rule in ((True, False) if model else (True,)):
            entries = stored if rule else [
                {**e, "assessed": [replace(a, facets=check_without_number_rule(e["case"]["claim"], a.item.evidence.content))
                                   for a in e["assessed"]]} for e in stored]
            name = f"{Path(model).parent.name if model else 'khong_verifier'}{'' if rule else '_tat_luat'}"
            records = ev.decide_with(pipeline, entries, sa.AttributionThresholds(**d["thresholds"]))
            report[name] = ev.summarise(records)
            rows[name] = [{"group": r["group"], "label": r["label"]} for r in records]
            s = report[name]
            print(name, s["mean_group_accuracy"], {g: v["accuracy"] for g, v in s["groups"].items()},
                  s["source_found_binary"], flush=True)
    OUTPUT.with_name("source_attribution_dev1500_ablation.json").write_text(
        json.dumps({"n": len(cases), "report": report, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> None:
    if "--vifactcheck" in sys.argv[1:]:
        return vifactcheck_dev()
    base = load_config()
    hosts = {str(item["host"]).lower() for item in base["web_retrieval"]["source_policy"]["allowlist"]}
    frame, _ = load_labeled_claims(FORM, hosts)
    snapshot = load_snapshot(SNAPSHOT)
    missing = [c for c in frame.claim.astype(str) if c not in snapshot]
    if missing:
        raise SystemExit(f"{len(missing)} phát biểu chưa có trong bản ghi web")
    local = build_local_retriever(base)
    verifiers: dict[str, object] = {}

    def verifier_of(path: str):
        if path not in verifiers:
            config = copy.deepcopy(base)
            config["verifier"]["model_path"] = path
            verifiers[path] = build_verifier(config)
        return verifiers[path]

    def run(name: str, *, edit=None, model: str = base["verifier"]["model_path"], rule: bool = True,
            use_model: bool = True) -> list[dict]:
        config = copy.deepcopy(base)
        if edit:
            edit(config)
        pipeline = make_pipeline(config, verifier_of(model) if use_model else None)
        pipeline.retriever = FusedRetriever([local, ReplayWeb(snapshot)], [1.0, float(config["web"]["weight"])],
                                            candidates_per_retriever=pipeline.candidate_k,
                                            reserve_per_retriever=int(config["web"].get("reserve_per_source", 0)))
        sa.check_facets = ORIGINAL_CHECK if rule else check_without_number_rule
        try:
            rows = []
            for record in frame.itertuples():
                output = pipeline.run_json(str(record.claim))
                rows.append({"claim_id": record.claim_id, "group": record.group, "expected": record.expected_label,
                             "predicted": output["verdict"]["label"], "cites_expected_url": False})
        finally:
            sa.check_facets = ORIGINAL_CHECK
        results[name] = rows
        s = summarise(rows)
        right = sum(r["expected"] == r["predicted"] for r in rows)
        print(f"{name}: {right}/{len(rows)} {s['per_group_accuracy']} báo nhầm {s['false_found_rate']:.3f}", flush=True)
        return rows

    def make_pipeline(config, verifier):
        d = config["decision"]
        thresholds = sa.AttributionThresholds(**d["thresholds"])
        web = sa.AttributionThresholds(**{**d["thresholds"], **d["web_thresholds"]}) if d.get("web_thresholds") else None
        scorer = build_scorer(config, verifier) if verifier is not None else LexicalSourceScorer()
        return sa.SourceAttributionPipeline(
            local, scorer, verifier, thresholds, candidate_k=int(d["candidate_k"]), assess_k=int(d["assess_k"]),
            max_citations=int(d["max_citations"]), require_claim_numbers=bool(d["require_claim_numbers"]),
            web_thresholds=web, article_digest=d.get("article_digest"),
            require_claim_dates=bool(d["require_claim_dates"]), require_claim_entities=bool(d["require_claim_entities"]))

    results: dict[str, list[dict]] = {}
    run("day_du")
    run("tat_luat_so_ngay", rule=False)
    run("tat_tom_tat_bai", edit=lambda c: c["decision"].update(article_digest=None))
    run("nguong_web_bang_local", edit=lambda c: c["decision"].update(web_thresholds=None))
    run("bo_diem_trung_tu", edit=lambda c: c["reranker"].update(lexical_blend=0.0))
    run("rrf_web_1.0", edit=lambda c: c["web"].update(weight=1.0))
    run("rrf_web_2.0", edit=lambda c: c["web"].update(weight=2.0))
    run("chi_luat_khong_verifier", use_model=False)
    run("rt_v3", model="models/rt_v3_windows/best_model")
    run("rt_v2", model="models/rt_v2_balanced/best_model")
    run("rt_v2_tat_luat", model="models/rt_v2_balanced/best_model", rule=False)

    full = results["day_du"]
    report = {}
    for name, rows in results.items():
        s = summarise(rows)
        s.pop("citation_hits_expected_url")
        report[name] = {"correct": sum(r["expected"] == r["predicted"] for r in rows), **s,
                        "false_found": sum(r["predicted"] == "SOURCE_FOUND" for r in rows
                                           if r["group"] in ("perturbed", "fabricated")),
                        "delta_accuracy_ci95": paired_ci(full, rows)}
    OUTPUT.write_text(json.dumps({"form": FORM.name, "web_replay": SNAPSHOT.name, "report": report, "rows": results},
                                 ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
