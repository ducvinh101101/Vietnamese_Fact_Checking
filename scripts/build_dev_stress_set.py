"""Bộ thử báo nhầm từ tin THẬT của phiếu dev: tự động sửa một số / ngày / tên riêng, phát lại web đã ghi (0 credit).

Phiếu dev chỉ có 15 tin bị sửa chi tiết và 0 báo nhầm nên không chỉnh được luật chống báo nhầm. Mỗi claim thật sinh
tối đa 2 bản sửa số, 1 bản sửa ngày, 1 bản thay tên riêng. Kết quả web dùng lại của claim gốc – gần đúng, vì truy vấn
thật của claim đã sửa có thể khác. Không đọc tập 300 claim.
"""

from __future__ import annotations

import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.vi_text import DATE_DMY, NUMBER, _valid_dmy, approximate_numbers, extract_entities, extract_numbers


def perturb_numbers(claim: str, rng: random.Random, count: int = 2) -> list[str]:
    dates = [m.span() for m in DATE_DMY.finditer(claim) if _valid_dmy(m)]
    options = []
    for match in NUMBER.finditer(claim):
        raw = match.group(1)
        before = claim[:match.start()].rstrip().lower()
        if any(s <= match.start() < e for s, e in dates) or re.fullmatch(r"(19|20)\d\d", raw):
            continue
        if re.search(r"(ngày|tháng|năm|đêm|ddr|nghị định)$", before):
            continue
        options.append(match)
    rng.shuffle(options)
    results = []
    for match in options:
        raw = match.group(1)
        near = bool(approximate_numbers(claim[max(0, match.start() - 12):match.end()]))
        factor = rng.choice((0.4, 2.0, 3.0) if near else (0.6, 0.8, 1.25, 1.5, 2.0))
        if re.fullmatch(r"\d{1,3}(\.\d{3})+", raw):
            value = int(raw.replace(".", ""))
            new = f"{int(round(value * factor, -2 if value % 100 == 0 else 0)):,}".replace(",", ".")
        elif "," in raw:
            new = f"{float(raw.replace(',', '.')) * factor:.{len(raw.split(',')[1])}f}".replace(".", ",")
        else:
            value = int(raw)
            new = str(max(1, round(value * factor)) if round(value * factor) != value else value + 1)
        changed = claim[:match.start(1)] + new + claim[match.end(1):]
        if extract_numbers(changed) != extract_numbers(claim):
            results.append(changed)
        if len(results) == count:
            break
    return results


def perturb_date(claim: str, rng: random.Random) -> list[str]:
    options = [m for m in DATE_DMY.finditer(claim) if _valid_dmy(m)]
    if not options:
        return []
    match = rng.choice(options)
    day = rng.choice([d for d in range(2, 28) if abs(d - int(match.group(1))) >= 3])
    return [claim[:match.start(1)] + str(day) + claim[match.end(1):]]


def perturb_entity(claim: str, pool: list[str], rng: random.Random) -> list[str]:
    own = sorted(e for e in extract_entities(claim) if len(e.split()) >= 2 and e in claim and not e.startswith("TP"))
    others = [e for e in pool if e not in claim]
    if not own or not others:
        return []
    old = rng.choice(own)
    similar = [e for e in others if len(e.split()) == len(old.split())] or others
    return [claim.replace(old, rng.choice(similar))]


def build(claims: list[tuple[str, str]], seed: int = 42) -> list[dict]:
    rng = random.Random(seed)
    pool = sorted({e for _, c in claims for e in extract_entities(c) if len(e.split()) >= 2 and not e.startswith("TP")})
    rows = []
    for claim_id, claim in claims:
        for kind, variants in (("number", perturb_numbers(claim, rng)), ("date", perturb_date(claim, rng)),
                               ("entity", perturb_entity(claim, pool, rng))):
            rows += [{"claim_id": f"{claim_id}-{kind}{i}", "kind": kind, "claim": new, "original": claim}
                     for i, new in enumerate(variants)]
    return rows
