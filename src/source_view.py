"""Phần diễn giải kết quả kiểm tra nguồn dùng chung cho hai giao diện (Streamlit app.py, Gradio app_gradio_nguon.py).

Chỉ đổi cách HIỂN THỊ (cờ "Cần kiểm tra thêm", cảnh báo web, ô điểm); nhãn SOURCE_* trong response giữ nguyên.
"""

from __future__ import annotations

from datetime import date

from src.review_flag import mentions_recent, opposing_passages, stale_conflict_date, stale_support
from src.web_retriever import WEB_FAILURE_MESSAGES, WEB_RETRYABLE_STATUSES

STATUS_TEXT = {"supports": "Xác nhận", "conflicts": "Lệch / mâu thuẫn", "related": "Liên quan, chưa đủ",
               "unrelated": "Không liên quan"}
LABEL_NAMES = {"SUPPORTED": "Xác nhận", "REFUTED": "Mâu thuẫn", "NOT_ENOUGH_INFO": "Chưa đủ"}


def summarize(claim: str, response: dict, web_queries: int = 2, today: date | None = None) -> dict:
    """→ label, title, explanation, score (tên, giá trị), notices [(loại, nội dung)], opposing, queries đã dùng."""
    verdict = response["verdict"]
    retrieval = response["retrieval"]
    status = retrieval.get("web_status")
    notices: list[tuple[str, str]] = []
    if status in WEB_FAILURE_MESSAGES:
        retry = " Bấm “Kiểm tra nguồn” để thử lại." if status in WEB_RETRYABLE_STATUSES else ""
        notices.append(("warning", "**Lần này chưa tra được web – kết quả chỉ dựa trên kho dữ liệu cục bộ**, nên có "
                                   f"thể báo “Không tìm thấy nguồn” dù tin có thật. {WEB_FAILURE_MESSAGES[status]}{retry}"))
    elif warning := retrieval.get("web_warning"):
        notices.append(("warning", "**Lần này web chỉ tra được một phần**, kết quả có thể thiếu nguồn. "
                                   f"{WEB_FAILURE_MESSAGES.get(warning, '')}"))
    label, title, explanation = str(verdict["label"]), str(verdict["label_text"]), str(verdict["explanation"])
    opposing = opposing_passages(response)
    if opposing:
        label, title = "NEEDS_REVIEW", "Cần kiểm tra thêm"
        explanation = ("Chỉ một bài có vẻ khớp với phát biểu, trong khi có đoạn khác mâu thuẫn mạnh hơn. "
                       "Hệ thống chưa đủ chắc để kết luận; hãy đọc cả hai phía bên dưới.")
    old_support, newest = stale_support(claim, response, today)
    if old_support:
        label, title = "NEEDS_REVIEW", "Cần kiểm tra thêm"
        when = f"bài mới nhất đăng ngày {newest:%d/%m/%Y}" if newest else "các bài đó không ghi ngày đăng"
        explanation = (f"Có bài khớp nội dung, nhưng phát biểu nói về thời điểm hiện tại còn {when}. "
                       "Đó có thể là một sự việc cũ; hãy kiểm tra ngày của bài gốc.")
    # Chỉ nhắc "có thể chưa thấy bài mới nhất" khi phát biểu nói về hiện tại; với sự việc đã có ngày rõ ràng
    # (vd. "năm 2025"), bài cũ mâu thuẫn là bằng chứng bình thường, không phải dấu hiệu thiếu tin mới.
    if mentions_recent(claim) and (stale := stale_conflict_date(response, today)):
        notices.append(("info", f"**Có thể chưa thấy bài mới nhất.** Bài mâu thuẫn mới nhất tìm được đăng ngày "
                                f"{stale:%d/%m/%Y}. Nếu sự việc xảy ra sau ngày đó, hãy tìm thêm trước khi kết luận."))
    if verdict["label"] == "NO_SOURCE":
        # confidence của NO_SOURCE = 1 − độ liên quan cao nhất; hiện thẳng độ liên quan để không đọc thành "khớp cao".
        best = max((float(item["relevance"]) for item in retrieval["assessed"]), default=0.0)
        score = ("Liên quan cao nhất", best)
    else:
        score = ("Điểm khớp", float(verdict["confidence"]))
    # Kho cục bộ chỉ tra truy vấn đầu (multi_query tắt); web tra `web_queries` truy vấn đầu.
    queries = list(response["queries"][: web_queries if status is not None else 1])
    return {"label": label, "title": title, "explanation": explanation, "score": score, "notices": notices,
            "opposing": opposing, "queries": queries, "sources": list(verdict["independent_sources"])}


def verifier_line(probabilities: dict | None, llm: bool = False) -> str:
    """Chuỗi ngắn mô tả kết quả verifier cho một đoạn (Gemma 4 trả nhãn nên không hiện số)."""
    if not probabilities:
        return ""
    if llm:
        top = max(probabilities, key=lambda key: probabilities[key])
        return f"Gemma 4 chấm: {LABEL_NAMES.get(top, top)}"
    return " · ".join(f"{LABEL_NAMES.get(key, key)} {value:.2f}" for key, value in probabilities.items())
