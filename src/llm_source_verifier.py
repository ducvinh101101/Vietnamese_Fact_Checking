"""Verifier bằng LLM (Gemma 4 qua Gemini API) cho pipeline kiểm tra nguồn.

Thay cho PhoBERT ở BƯỚC CUỐI: các đoạn đã được truy xuất và xếp hạng như cũ (PhoBERT vẫn làm reranker), sau đó
LLM đọc claim cùng các đoạn liên quan và chấm TỪNG ĐOẠN một nhãn: xác nhận / mâu thuẫn / không đủ. Nhãn được đổi
thành vector [SUPPORTED, REFUTED, NOT_ENOUGH_INFO] dạng one-hot để dùng chung ngưỡng và luật quyết định của
``SourceAttributionPipeline`` (SOURCE_FOUND / SOURCE_CONFLICT / NO_SOURCE). Đây là nhãn, KHÔNG phải xác suất.

Một phát biểu = một lần gọi API (mọi đoạn gửi chung). Lỗi API → ``RuntimeError`` để giao diện báo lỗi rõ ràng,
không âm thầm trả "không đủ thông tin".
"""

from __future__ import annotations

import json
import os
import re
import time
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

DEFAULT_MODEL = "gemma-4-26b-a4b-it"
# Model dự phòng khi model chính đang quá tải (HTTP 503/429). GEMINI_FALLBACK_MODELS="a,b" để đổi, "" để tắt.
DEFAULT_FALLBACKS = {"gemma-4-26b-a4b-it": ["gemma-4-31b-it"], "gemma-4-31b-it": ["gemma-4-26b-a4b-it"]}
TRANSIENT_HTTP = {429, 500, 502, 503, 504}
RETRY_DELAYS = (0.0, 3.0, 8.0)  # 3 lần thử mỗi model, chờ tăng dần
ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
LABEL_TO_VECTOR = {
    "xac_nhan": [1.0, 0.0, 0.0],
    "mau_thuan": [0.0, 1.0, 0.0],
    "khong_du": [0.0, 0.0, 1.0],
}
PROMPT = """Bạn kiểm tra xem một phát biểu tiếng Việt có NGUỒN hay không, dựa DUY NHẤT trên các đoạn trích được cung cấp.
Không dùng kiến thức ngoài, không đoán. Đánh giá TỪNG đoạn một cách độc lập:

- "xac_nhan": đoạn nói cùng nội dung với phát biểu; số liệu, ngày tháng, tên riêng, chiều sự việc (tăng/giảm,
  có/không, thắng/thua) đều khớp. Cách viết khác nhau ("1.500" = "1500", "21/11" = "21.11", "hai năm" = "2 năm")
  vẫn là khớp.
- "mau_thuan": đoạn nói về CÙNG sự việc nhưng lệch chi tiết (số, ngày, tên, phủ định, chiều ngược lại).
- "khong_du": đoạn không nói về sự việc này, hoặc chỉ liên quan chủ đề mà không đủ để xác nhận hay bác bỏ.

Trả đúng một object JSON, không thêm chữ nào khác:
{"ket_qua": [{"id": <số thứ tự đoạn>, "nhan": "xac_nhan" | "mau_thuan" | "khong_du", "ly_do": "<tối đa 15 từ>"}]}
Phải có đủ mỗi đoạn một phần tử. Suy nghĩ ngắn gọn; chú ý ai làm gì với ai (đội nào thắng đội nào, con số thuộc về
đối tượng nào)."""


class TransientApiError(RuntimeError):
    """Lỗi tạm thời phía Google (quá tải, giới hạn tần suất) – đáng thử lại hoặc đổi model."""


def _extract_json(text: str) -> dict:
    """Lấy object JSON ngoài cùng (Gemma đôi khi bọc trong ```json ... ```)."""
    stripped = text.strip()
    start, end = stripped.find("{"), stripped.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("Phản hồi của LLM không có JSON")
    return json.loads(stripped[start:end + 1])


def parse_labels(raw: dict, count: int) -> tuple[list[list[float]], list[str]]:
    """Phản hồi generateContent → (vector nhãn cho từng đoạn, lý do). Đoạn thiếu/nhãn lạ → "khong_du"."""
    try:
        candidate = raw["candidates"][0]
        parts = candidate["content"]["parts"]
    except (KeyError, IndexError, TypeError):
        raise ValueError("Phản hồi của LLM không có nội dung (bị chặn hoặc lỗi)") from None
    finish = candidate.get("finishReason")
    if finish not in (None, "STOP", "MAX_TOKENS"):
        raise ValueError(f"LLM dừng bất thường ({finish})")
    text = "".join(part.get("text", "") for part in parts if not part.get("thought"))
    try:
        rows = _extract_json(text).get("ket_qua")
    except (ValueError, json.JSONDecodeError):
        if finish == "MAX_TOKENS":  # Gemma 4 nghĩ quá dài, hết token trước khi viết xong JSON
            raise ValueError("Gemma 4 hết giới hạn token trước khi trả lời xong; thử lại hoặc tăng GEMINI_MAX_TOKENS") from None
        raise
    if not isinstance(rows, list):
        raise ValueError("JSON của LLM thiếu trường ket_qua")
    vectors = [list(LABEL_TO_VECTOR["khong_du"]) for _ in range(count)]
    reasons = [""] * count
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            index = int(row.get("id")) - 1
        except (TypeError, ValueError):
            continue
        label = str(row.get("nhan", "")).strip().lower()
        if 0 <= index < count and label in LABEL_TO_VECTOR:
            vectors[index] = list(LABEL_TO_VECTOR[label])
            reasons[index] = str(row.get("ly_do") or "")[:300]
    return vectors, reasons


class GemmaSourceVerifier:
    """``predict_probabilities_batch`` giống PhoBERT để cắm thẳng vào ``SourceAttributionPipeline``."""

    def __init__(self, model: str | None = None, api_key: str | None = None, timeout: float | None = None,
                 transport: Callable[[Request, float], dict] | None = None, fallbacks: list[str] | None = None,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.model = (model or os.environ.get("GEMINI_MODEL") or DEFAULT_MODEL).removeprefix("models/")
        if not re.fullmatch(r"[A-Za-z0-9._-]+", self.model):
            raise ValueError("GEMINI_MODEL phải là tên model, không phải URL")
        self.api_key = api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", "")
        if not self.api_key.strip():
            raise RuntimeError("Chưa có GEMINI_API_KEY trong .env nên không dùng được Gemma 4.")
        # Gemma 4 (nhất là bản 31B) có thể mất hơn 1 phút với ~10 đoạn; GEMINI_TIMEOUT (giây) để chỉnh.
        self.timeout = timeout or float(os.environ.get("GEMINI_TIMEOUT") or 180)
        self.transport = transport or self._post
        if fallbacks is None:
            env = os.environ.get("GEMINI_FALLBACK_MODELS")
            fallbacks = ([m.strip() for m in env.split(",") if m.strip()] if env is not None
                         else DEFAULT_FALLBACKS.get(self.model, []))
        self.models = [self.model, *[m.removeprefix("models/") for m in fallbacks
                                     if re.fullmatch(r"[A-Za-z0-9._-]+", m.removeprefix("models/")) and m != self.model]]
        self.sleep = sleep
        self.last_reasons: list[str] = []
        self.last_model: str | None = None

    def make_request(self, claim: str, evidences: list[str], model: str | None = None) -> Request:
        passages = "\n\n".join(f"[Đoạn {i}]\n{text}" for i, text in enumerate(evidences, 1))
        body = {
            "systemInstruction": {"parts": [{"text": PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": f"Phát biểu: {claim}\n\n{passages}"}]}],
            # Gemma qua Gemini API không nhận JSON mode → prompt tự yêu cầu JSON.
            # Gemma 4 suy nghĩ trước khi trả lời và phần suy nghĩ cũng tính token: 4.096 từng bị hết giữa chừng (MAX_TOKENS).
            "generationConfig": {"temperature": 0, "candidateCount": 1,
                                 "maxOutputTokens": int(os.environ.get("GEMINI_MAX_TOKENS") or 16384)},
        }
        return Request(ENDPOINT.format(model=model or self.model), data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                       headers={"Content-Type": "application/json", "x-goog-api-key": self.api_key}, method="POST")

    def _post(self, request: Request, timeout: float) -> dict:
        try:
            with urlopen(request, timeout=timeout) as response:
                return json.load(response)
        except HTTPError as error:
            detail = ""
            try:
                body = json.loads(error.read().decode("utf-8", "replace"))["error"]
                detail = f" ({body.get('status', '')}: {body.get('message', '')})"[:300]
            except Exception:
                pass
            kind = TransientApiError if error.code in TRANSIENT_HTTP else RuntimeError
            raise kind(f"Gemma 4 lỗi HTTP {error.code}{detail.replace(self.api_key, '[ẩn]')}") from None
        except (TimeoutError, URLError, OSError) as error:
            reason = getattr(error, "reason", error)
            if isinstance(reason, TimeoutError) or "timed out" in str(reason).lower():
                raise RuntimeError(f"Gemma 4 trả lời quá {self.timeout:.0f} giây. Thử lại, hoặc tăng GEMINI_TIMEOUT "
                                   "trong .env, hoặc chọn model nhỏ hơn (GEMINI_MODEL=gemma-4-26b-a4b-it).") from None
            detail = f"{type(reason).__name__}: {reason}".replace(self.api_key, "[ẩn]")[:200]
            raise RuntimeError(f"Không kết nối được Gemini API ({detail}).") from None

    def predict_probabilities_batch(self, claim: str, evidences: list[str]) -> list[list[float]]:
        if not evidences:
            self.last_reasons = []
            return []
        raw = self._call(claim, evidences)
        try:
            vectors, self.last_reasons = parse_labels(raw, len(evidences))
        except (ValueError, json.JSONDecodeError) as error:
            raise RuntimeError(f"Gemma 4 trả kết quả không đọc được: {error}") from None
        return vectors

    def _call(self, claim: str, evidences: list[str]) -> dict:
        """Thử model chính tối đa 3 lần khi Google báo quá tải/giới hạn, rồi tới model dự phòng."""
        from src.progress import report

        last: TransientApiError | None = None
        for model_index, model in enumerate(self.models):
            if model_index:
                report(f"{self.models[model_index - 1]} đang quá tải, chuyển sang {model}")
            for attempt, delay in enumerate(RETRY_DELAYS):
                if delay:
                    report(f"Google đang quá tải, thử lại lần {attempt + 1} sau {delay:.0f} giây")
                    self.sleep(delay)
                report(f"Gemma 4 ({model}) đang đọc {len(evidences)} đoạn, thường mất 20–60 giây")
                try:
                    raw = self.transport(self.make_request(claim, evidences, model), self.timeout)
                except TransientApiError as error:
                    last = error
                    continue
                self.last_model = model
                return raw
        tried = ", ".join(self.models)
        raise RuntimeError(f"{last} Đã thử lại {len(RETRY_DELAYS)} lần với mỗi model ({tried}). Google đang quá tải; "
                           "đợi một lúc rồi bấm lại, hoặc dùng PhoBERT.") from None
