"""Kiểm tra nhanh toàn hệ thống trên máy có model thật (không cần mở giao diện).

    py -3.13 scripts/kiem_tra_he_thong.py            # chỉ kho local
    py -3.13 scripts/kiem_tra_he_thong.py --web      # thêm web (cần TAVILY_API_KEY)
    py -3.13 scripts/kiem_tra_he_thong.py --gemma    # thêm Gemma 4 (cần GEMINI_API_KEY)

Kiểm tra: model và Java có đủ không; ba mô hình chấm của giao diện (PhoBERT RT-V4, RT-V2 cũ, Gemma 4) chạy trên CÙNG
nhánh truy xuất và cho nhãn nguồn hợp lý trên vài ca đã biết đáp án; đo thời gian. Ghi kết quả vào
outputs/metrics/kiem_tra_he_thong.json và in bảng tóm tắt. Không phải phép đo chất lượng.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("HF_HOME", str(ROOT / ".cache/huggingface"))
for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

import yaml  # noqa: E402

SOURCE = ("Tổng thống Brazil Lula hoãn chuyến thăm 6 ngày tới Trung Quốc do bệnh viêm phổi chưa khỏi hẳn.")
# (claim, nhãn mong đợi ở chế độ cũ, nhãn mong đợi ở chế độ kiểm tra nguồn)
CASES = [
    ("Nguyên văn trong kho", SOURCE, "SUPPORTED", "SOURCE_FOUND"),
    ("Đổi một con số", SOURCE.replace("6 ngày", "10 ngày"), "REFUTED", "SOURCE_CONFLICT"),
    ("Thêm phủ định", SOURCE.replace("hoãn", "không hoãn"), "REFUTED", "SOURCE_CONFLICT"),
    ("Tin bịa, kho không có", "Bộ Y tế khuyến cáo uống nước chanh ấm mỗi sáng giúp chữa khỏi ung thư gan.",
     "NOT_ENOUGH_INFO", "NO_SOURCE"),
]


def yaml_load(name):
    return yaml.safe_load((ROOT / "configs" / name).read_text(encoding="utf-8"))


def check_files():
    rows = []
    legacy = yaml_load("config.yaml")["verification"]
    source = yaml_load("source_attribution.yaml")["verifier"]
    for label, rel in [("RT-V2 (chế độ cũ)", legacy["model_path"]), ("Model kiểm tra nguồn", source["model_path"])]:
        f = ROOT / rel / "model.safetensors"
        size = f.stat().st_size if f.exists() else 0
        ok = size > 100_000_000  # file LFS chưa tải chỉ ~130 byte
        rows.append({"item": f"{label}: {rel}", "ok": ok, "detail": f"{size / 1e6:.0f} MB" if size else "thiếu"})
    jar = ROOT / legacy["vncorenlp_dir"] / "VnCoreNLP-1.2.jar"
    rows.append({"item": "VnCoreNLP jar", "ok": jar.exists() and jar.stat().st_size > 1_000_000,
                 "detail": f"{jar.stat().st_size / 1e6:.0f} MB" if jar.exists() else "thiếu"})
    java = shutil.which("java") or next((str(p) for p in ROOT.glob("tools/java17/**/bin/java*")), None)
    rows.append({"item": "Java", "ok": bool(java), "detail": java or "không tìm thấy"})
    return rows


def run_mode(name, build, cases, key):
    out = {"mode": name, "cases": []}
    t0 = time.perf_counter()
    try:
        pipe = build()
    except Exception as error:  # noqa: BLE001
        out.update(load_error=f"{type(error).__name__}: {error}", traceback=traceback.format_exc()[-2000:])
        return out
    out["load_seconds"] = round(time.perf_counter() - t0, 1)
    for title, claim, *expect in cases:
        want = expect[key]
        t = time.perf_counter()
        try:
            res = pipe.run_json(claim)
            label = res.get("verdict", {}).get("label") or res.get("label")
            cites = res.get("citations") or res.get("evidence") or []
            err = None
        except Exception as error:  # noqa: BLE001
            label, cites, err = None, [], f"{type(error).__name__}: {error}"
        out["cases"].append({"case": title, "claim": claim, "expected": want, "got": label, "ok": label == want,
                             "citations": len(cites) if isinstance(cites, list) else None,
                             "seconds": round(time.perf_counter() - t, 2), "error": err})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--web", action="store_true", help="Bật web (Tavily, tốn credit)")
    ap.add_argument("--gemma", action="store_true", help="Chạy thêm Gemma 4 (cần GEMINI_API_KEY, 1 lần gọi/ca)")
    args = ap.parse_args()
    report = {"python": sys.version.split()[0], "platform": platform.platform(), "files": check_files()}

    # Cả ba mô hình chấm dùng CÙNG nhánh truy xuất + reranker PhoBERT RT-V4 (như giao diện), chỉ khác bước chấm cuối.
    shared = {}

    def engine(name):
        def build():
            from src.source_attribution_factory import build_verifier, load_config
            from src.source_service import build_source_pipeline
            if "rt_v4" not in shared:
                shared["rt_v4"] = build_verifier(load_config())
            return build_source_pipeline(name, phobert=shared["rt_v4"], use_web=args.web)
        return build

    scope = " + web" if args.web else " (kho cục bộ)"
    report["modes"] = [run_mode("PhoBERT RT-V4" + scope, engine("phobert"), CASES, 1),
                       run_mode("RT-V2 cũ, cùng retrieval" + scope, engine("rt_v2"), CASES, 1)]
    if args.gemma:
        report["modes"].append(run_mode("Gemma 4 (Gemini API)" + scope, engine("gemma"), CASES, 1))
    out = ROOT / "outputs/metrics/kiem_tra_he_thong.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n== Tệp và môi trường ==")
    for r in report["files"]:
        print(f"  [{'OK' if r['ok'] else 'LỖI'}] {r['item']}: {r['detail']}")
    total = passed = 0
    for m in report["modes"]:
        print(f"\n== {m['mode']} ==")
        if "load_error" in m:
            print("  KHÔNG NẠP ĐƯỢC:", m["load_error"]); total += len(CASES); continue
        print(f"  nạp model: {m['load_seconds']} s")
        for c in m["cases"]:
            total += 1; passed += c["ok"]
            print(f"  [{'OK' if c['ok'] else 'SAI'}] {c['case']}: mong đợi {c['expected']}, được {c['got']}"
                  f" ({c['seconds']} s){'  LỖI: ' + c['error'] if c['error'] else ''}")
    files_ok = all(r["ok"] for r in report["files"])
    print(f"\nKẾT LUẬN: {passed}/{total} ca đúng; tệp/môi trường {'đủ' if files_ok else 'THIẾU'}. Chi tiết: {out}")
    return 0 if files_ok and passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
