"""Kiểm tra kết nối Gemini API cho Gemma 4 (không in key).

    py -3.13 scripts/kiem_tra_gemini.py

In ra: key có trong .env không, model đang dùng, thời gian một lần gọi thật với 2 đoạn ngắn, và lỗi cụ thể nếu có.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

from src.env_loader import load_dotenv  # noqa: E402
from src.llm_source_verifier import GemmaSourceVerifier  # noqa: E402

load_dotenv(ROOT / ".env")
key = os.environ.get("GEMINI_API_KEY", "").strip()
print("GEMINI_API_KEY:", f"có ({len(key)} ký tự)" if key else "THIẾU")
for name in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy"):
    if os.environ.get(name):
        print(f"{name} đang đặt (requests sẽ đi qua proxy này)")
try:
    verifier = GemmaSourceVerifier()
except RuntimeError as error:
    print("LỖI:", error)
    raise SystemExit(1)
print("Model:", " → ".join(verifier.models), "| timeout:", verifier.timeout, "giây")
started = time.perf_counter()
try:
    labels = verifier.predict_probabilities_batch(
        "Giá xăng RON 95 giảm 500 đồng mỗi lít.",
        ["Từ 15h chiều nay, giá xăng RON 95 giảm 500 đồng mỗi lít theo điều hành của liên Bộ.",
         "Đội tuyển Việt Nam thắng Thái Lan 2-0 tại Mỹ Đình."])
except RuntimeError as error:
    print(f"LỖI sau {time.perf_counter() - started:.1f} giây:", error)
    raise SystemExit(1)
print(f"OK sau {time.perf_counter() - started:.1f} giây, model trả lời: {verifier.last_model}. Nhãn: {labels} (mong đợi [[1,0,0],[0,0,1]])")
print("Lý do:", verifier.last_reasons)
