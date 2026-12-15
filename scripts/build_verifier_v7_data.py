"""Dữ liệu RT-V7 = RT-V4 + ViANLI (UIT, Expert Systems with Applications 2025, CC BY-NC-SA 4.0), đã lọc trùng.

Chỉ dùng phần train của ViANLI. entailment → SUPPORTED, contradiction → REFUTED, neutral → NOT_ENOUGH_INFO;
trọng số 0,5 để dữ liệu ViFactCheck vẫn là chính. Loại cặp có premise hoặc hypothesis trùng (≥ 50% cụm 5 từ) với
claim / bằng chứng / toàn văn bài của ViFactCheck dev+test, phiếu dev 70 claim, tập 300 claim (kể cả trang web đã
ghi), và premise có trong dev/test ViANLI. Văn bản các tập đánh giá chỉ dùng để LOẠI mẫu, không đưa vào train.

Tải dữ liệu (data/external/ không vào git):
    https://huggingface.co/datasets/uitnlp/ViANLI  → data/external/vianli/vianli_{train,dev,test}.jsonl
    python scripts/build_verifier_v7_data.py
"""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import re
import sys
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd

from scripts.build_verifier_augmented_data import NEI, REFUTED, SUPPORTED, sha256

LABELS = {"entailment": SUPPORTED, "contradiction": REFUTED, "neutral": NEI}
SIZE, MAX_OVERLAP, WEIGHT = 5, 0.5, 0.5


def words(text: object) -> list[str]:
    return re.findall(r"\w+", unicodedata.normalize("NFC", str(text)).casefold())


def grams(text: object) -> set[tuple[str, ...]]:
    tokens = words(text)
    if len(tokens) < SIZE:
        return {tuple(tokens)} if tokens else set()
    return {tuple(tokens[i:i + SIZE]) for i in range(len(tokens) - SIZE + 1)}


def overlap(text: object, seen: set[tuple[str, ...]]) -> float:
    own = grams(text)
    return len(own & seen) / len(own) if own else 0.0


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def evaluation_texts() -> dict[str, list[str]]:
    texts: dict[str, list[str]] = {}
    for split in ("dev", "test"):
        frame = pd.read_parquet(ROOT / f"data/processed/vifactcheck_group_split/{split}.parquet")
        texts[f"vifactcheck_{split}"] = [str(v) for c in ("Statement", "Evidence", "Context") for v in frame[c]]
    for name in ("realdev", "realworld"):
        values: list[str] = []
        for row in read_jsonl(ROOT / f".cache/{name}_web_snapshot_v2.jsonl"):
            values.append(row["claim"])
            for passages in (row.get("documents") or {}).values():
                values.extend(passages)
        texts[name] = values
    return texts


def filter_pairs(rows: list[dict], seen: dict[str, set], held_out_premises: set[str]) -> tuple[list[dict], Counter]:
    labels: dict[tuple[str, str], set[str]] = {}
    key = lambda row: (" ".join(words(row["premise"])), " ".join(words(row["hypothesis"])))
    for row in rows:
        labels.setdefault(key(row), set()).add(row["label"])
    kept, dropped, used = [], Counter(), set()
    for row in rows:
        pair = key(row)
        reason = None
        if row["label"] not in LABELS or not all(pair):
            reason = "invalid"
        elif len(labels[pair]) > 1:
            reason = "conflicting_labels"
        elif pair in used:
            reason = "duplicate"
        elif pair[0] in held_out_premises:
            reason = "premise_in_vianli_dev_test"
        else:
            reason = next((f"overlap_{name}" for name, known in seen.items()
                           if max(overlap(row["premise"], known), overlap(row["hypothesis"], known)) >= MAX_OVERLAP), None)
        if reason:
            dropped[reason] += 1
        else:
            used.add(pair)
            kept.append(row)
    return kept, dropped


def main() -> None:
    source, output = ROOT / "data/processed/verifier_windows_v4", ROOT / "data/processed/verifier_windows_v7"
    raw = ROOT / "data/external/vianli"
    rows = read_jsonl(raw / "vianli_train.jsonl")
    held_out = {" ".join(words(r["premise"])) for s in ("dev", "test") for r in read_jsonl(raw / f"vianli_{s}.jsonl")}
    seen = {name: set().union(*(grams(t) for t in values)) for name, values in evaluation_texts().items()}
    kept, dropped = filter_pairs(rows, seen, held_out)
    extra = pd.DataFrame([{"Statement": r["hypothesis"].strip(), "Evidence": r["premise"].strip(), "Url": f"vianli:{r['uid']}",
                           "labels": LABELS[r["label"]], "label_origin": "vianli", "sample_weight": WEIGHT,
                           "kind": "vianli"} for r in kept])
    train, dev = pd.read_parquet(source / "train.parquet"), pd.read_parquet(source / "dev.parquet")
    output.mkdir(parents=True, exist_ok=True)
    combined = pd.concat([train, extra], ignore_index=True).sample(frac=1.0, random_state=42)
    combined.to_parquet(output / "train.parquet", index=False)
    dev.to_parquet(output / "dev.parquet", index=False)
    manifest = {"experiment": "RT-V7: RT-V4 data + ViANLI train (deduplicated, weight 0.5)", "seed": 42,
                "vianli_revision": (raw / "REVISION.txt").read_text(encoding="utf-8").strip(),
                "vianli_train_sha256": sha256(raw / "vianli_train.jsonl"),
                "vianli_rows": len(rows), "vianli_kept": len(kept), "vianli_dropped": dict(dropped),
                "vianli_labels": {str(k): int(v) for k, v in extra.labels.value_counts().items()},
                "train_rows": len(combined), "files": {n: sha256(output / n) for n in ("train.parquet", "dev.parquet")}}
    (output / "MANIFEST.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
