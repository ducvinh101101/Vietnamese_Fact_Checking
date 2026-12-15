"""Dữ liệu RT-V6 = RT-V4 + mẫu cho bốn điểm yếu còn lại của verifier. Chỉ đọc train/dev ViFactCheck.

* entity_swap     SUPPORTED → REFUTED: thay một tên riêng có trong đoạn bằng tên khác không có trong đoạn;
* number_in_text  SUPPORTED → REFUTED: thay số của claim bằng số KHÁC có trong cùng đoạn (số đúng chỗ sai nghĩa);
* merged          hai claim cùng bài ghép lại, đoạn ghép lại: cả hai đúng → SUPPORTED; một ý sai → REFUTED;
* approx          thêm mẫu "hơn/gần/khoảng" đúng và sai.

`dev.parquet` giữ nguyên (chọn checkpoint); `dev_hard.parquet` là các kiểu trên sinh từ dev, chỉ để ĐO.

    python scripts/build_verifier_v6_data.py
"""

from __future__ import annotations

import json
from pathlib import Path
import random
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd

from scripts.build_verifier_augmented_data import NEI, REFUTED, SUPPORTED, approximate_variant, sha256
from src.source_attribution import name_in_text
from src.vi_text import DATE_DMY, NUMBER, _valid_dmy, extract_entities, extract_numbers

MAX_EVIDENCE, MAX_CLAIM = 1000, 380


# extract_entities cắt ở chữ thường nên "Sở Giáo dục" → "Sở Giáo": bỏ cụm mở đầu bằng từ chỉ cơ quan / loại văn bản.
FRAGMENT_HEADS = frozenset("""sở bộ cục luật ủy uỷ hội ban tổng thủ quốc phó chủ giám viện trung công đại đội phòng nghị hiệp liên
    văn thành tỉnh quận huyện phường xã nhà cơ học trường bệnh ngân tập chính đảng hđnd ubnd cháu em đồng cảnh tòa toà
    chi điều quyết thông ngày năm tuy nhưng với để do vì khi sau trước""".split())


def names(text: str) -> list[str]:
    return sorted(e for e in extract_entities(text) if len(e.split()) >= 2 and e != "Việt Nam"
                  and all(len(part) >= 2 and not part.isupper() for part in e.split())
                  and not any(part.casefold() in FRAGMENT_HEADS for part in e.split()[:1] + e.split()[-1:]))


def entity_swap(claim: str, evidence: str, pool: dict[int, list[str]], rng: random.Random) -> str | None:
    own = [e for e in names(claim) if e in claim and name_in_text(e, evidence)]
    if not own:
        return None
    old = rng.choice(own)
    for _ in range(30):
        new = rng.choice(pool.get(len(old.split())) or [old])
        if not name_in_text(new, evidence) and not name_in_text(new, claim) \
                and not set(new.casefold().split()) & set(old.casefold().split()):
            return claim.replace(old, new)
    return None


def plain_numbers(text: str) -> list[re.Match]:
    dates = [m.span() for m in DATE_DMY.finditer(text) if _valid_dmy(m)]
    return [m for m in NUMBER.finditer(text)
            if not any(s <= m.start() < e for s, e in dates) and not re.fullmatch(r"(19|20)\d\d", m.group(1))
            and not re.search(r"(ngày|tháng|năm)\s*$", text[:m.start()].lower())]


def number_in_text(claim: str, evidence: str, rng: random.Random) -> str | None:
    options = [m for m in plain_numbers(claim) if extract_numbers(m.group(0)) & extract_numbers(evidence)]
    if not options:
        return None
    match = rng.choice(options)
    percent, taken = bool(match.group(2)), extract_numbers(claim)
    others = [m.group(1) for m in plain_numbers(evidence)
              if bool(m.group(2)) == percent and not extract_numbers(m.group(0)) & taken]
    return claim[:match.start(1)] + rng.choice(others) + claim[match.end(1):] if others else None


def join_text(first: str, second: str) -> str:
    """Nối hai đoạn, bỏ câu trùng (cửa sổ chồng lấn)."""
    if second in first:
        return first
    if first in second:
        return second
    return f"{first} {second}"


def build(frame: pd.DataFrame, seed: int) -> pd.DataFrame:
    rng = random.Random(seed)
    if "label_origin" in frame:
        frame = frame[~frame.label_origin.isin(["augmented", "related_window_nei"])]
    frame = frame.drop_duplicates(["Statement", "labels"])
    pool: dict[int, list[str]] = {}
    for name in sorted({e for claim in frame.Statement for e in names(str(claim))}):
        pool.setdefault(len(name.split()), []).append(name)
    rows: list[dict] = []

    def add(claim: str, evidence: str, url: str, label: int, kind: str) -> None:
        rows.append({"Statement": claim, "Evidence": evidence, "Url": url, "labels": label,
                     "label_origin": "augmented", "sample_weight": 1.0, "kind": kind})

    for r in frame[frame.labels == SUPPORTED].itertuples():
        claim, evidence = str(r.Statement), str(r.Evidence)
        if rng.random() < 0.55 and (new := entity_swap(claim, evidence, pool, rng)):
            add(new, evidence, r.Url, REFUTED, "entity_swap")
        if new := number_in_text(claim, evidence, rng):
            add(new, evidence, r.Url, REFUTED, "number_in_text")
        for shift, label, kind in ((False, SUPPORTED, "approx_true"), (True, REFUTED, "approx_false")):
            if (not shift or rng.random() < 0.4) and (new := approximate_variant(claim, evidence, rng, shift)):
                add(new, evidence, r.Url, label, kind)

    for url, group in frame[frame.labels != NEI].groupby("Url"):
        good = list(group[group.labels == SUPPORTED].itertuples())
        wrong = list(group[group.labels == REFUTED].itertuples())
        rng.shuffle(good)
        rng.shuffle(wrong)

        def merge(a, b, label: int, kind: str, text_b: str | None = None) -> None:
            first, second = str(a.Statement).strip(), (text_b or str(b.Statement)).strip()
            evidence = join_text(str(a.Evidence), str(b.Evidence))
            if len(first) + len(second) > MAX_CLAIM or len(evidence) > MAX_EVIDENCE:
                return
            parts = [first, second]
            rng.shuffle(parts)
            claim = (f"{parts[0].rstrip('.')}. {parts[1]}" if rng.random() < 0.5
                     else f"{parts[0].rstrip('.')}, đồng thời {parts[1]}")
            add(claim, evidence, url, label, kind)

        pairs = [(a, b) for i, a in enumerate(good) for b in good[i + 1:]][:2]
        for a, b in pairs:
            merge(a, b, SUPPORTED, "merged_true")
        if pairs and rng.random() < 0.5:
            a, b = pairs[0]
            changed = number_in_text(str(b.Statement), str(b.Evidence), rng) \
                or entity_swap(str(b.Statement), join_text(str(a.Evidence), str(b.Evidence)), pool, rng)
            if changed:
                merge(a, b, REFUTED, "merged_false", changed)
        if good and wrong and rng.random() < 0.5:
            merge(good[0], wrong[0], REFUTED, "merged_false")
    return pd.DataFrame(rows)


def main() -> None:
    source, output = ROOT / "data/processed/verifier_windows_v4", ROOT / "data/processed/verifier_windows_v6"
    train, dev = pd.read_parquet(source / "train.parquet"), pd.read_parquet(source / "dev.parquet")
    extra, hard = build(train, 42), build(dev, 43)
    output.mkdir(parents=True, exist_ok=True)
    combined = pd.concat([train, extra], ignore_index=True).sample(frac=1.0, random_state=42)
    combined.to_parquet(output / "train.parquet", index=False)
    dev.to_parquet(output / "dev.parquet", index=False)
    hard.to_parquet(output / "dev_hard.parquet", index=False)
    files = ("train.parquet", "dev.parquet", "dev_hard.parquet")
    manifest = {"experiment": "RT-V6: RT-V4 data + entity swap, in-text number, merged claims, approximate numbers",
                "seed": 42, "train_added": extra.kind.value_counts().to_dict(), "dev_hard": hard.kind.value_counts().to_dict(),
                "train_labels": {str(k): int(v) for k, v in combined.labels.value_counts().items()},
                "files": {name: sha256(output / name) for name in files}}
    (output / "MANIFEST.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=1))
    for kind, group in hard.groupby("kind"):
        for row in group.head(2).itertuples():
            print(f"\n[{kind}] {row.Statement}\n   <- {row.Evidence[:220]}")


if __name__ == "__main__":
    main()
