"""Cờ "Cần kiểm tra thêm" cho giao diện. Chỉ đổi cách HIỂN THỊ: nhãn SOURCE_* và mọi số liệu đánh giá giữ nguyên.

Gắn cờ khi nhãn là SOURCE_FOUND nhưng chỉ MỘT bài xác nhận và có đoạn mâu thuẫn mạnh hơn đoạn xác nhận
(độ mạnh = relevance × xác suất verifier). Vd. tin bịa "bỏ môn Toán khỏi kỳ thi tốt nghiệp" (diễn tập 15/12):
một đoạn xác nhận 0,60, sáu đoạn mâu thuẫn tới 0,80.
"""

from __future__ import annotations

from datetime import date, timedelta
import re

# Mốc tương đối trong phát biểu → bài xác nhận được phép cũ tối đa bao nhiêu ngày. Chỉ dùng để hiển thị cảnh báo.
_DAY_WORDS = re.compile(r"(?<!\w)(?:hôm nay|hôm qua|(?:sáng|trưa|chiều|tối|đêm) (?:nay|qua))(?!\w)", re.IGNORECASE)
_RECENT_WORDS = re.compile(r"(?<!\w)(?:hiện nay|hiện tại|tuần (?:này|qua)|tháng này|mới đây|vừa qua)(?!\w)", re.IGNORECASE)


def _strength(item: dict, label: str) -> float:
    return float(item["relevance"]) * float((item.get("verifier_probabilities") or {}).get(label, 0.0))


def opposing_passages(response: dict) -> list[dict]:
    """Các đoạn mâu thuẫn mạnh hơn mọi đoạn xác nhận (mạnh nhất trước); rỗng = không cần gắn cờ."""
    if response["verdict"]["label"] != "SOURCE_FOUND":
        return []
    assessed = response["retrieval"]["assessed"]
    supports = [a for a in assessed if a["status"] == "supports"]
    if not supports or len({a.get("url") or a.get("document_id") for a in supports}) > 1:
        return []
    best = max(_strength(a, "SUPPORTED") for a in supports)
    stronger = [a for a in assessed if a["status"] == "conflicts" and _strength(a, "REFUTED") > best]
    return sorted(stronger, key=lambda a: -_strength(a, "REFUTED"))


def _published(item: dict) -> date | None:
    try:
        return date.fromisoformat(str(item.get("published_at") or "")[:10])
    except ValueError:
        return None


def stale_support(claim: str, response: dict, today: date | None = None) -> tuple[bool, date | None]:
    """Phát biểu có mốc "hôm nay"/"hiện nay" mà mọi bài xác nhận đều cũ hoặc không rõ ngày.

    Trả (có cần cảnh báo, ngày của bài xác nhận mới nhất – None nếu không bài nào ghi ngày). Ngưỡng: 2 ngày với
    "hôm nay/chiều nay…", 31 ngày với "hiện nay/tháng này…". Nhãn gốc không đổi.
    """
    if response["verdict"]["label"] != "SOURCE_FOUND":
        return False, None
    max_age = 2 if _DAY_WORDS.search(claim) else 31 if _RECENT_WORDS.search(claim) else None
    if max_age is None:
        return False, None
    dates = [d for a in response["retrieval"]["assessed"] if a["status"] == "supports" and (d := _published(a))]
    newest = max(dates, default=None)
    if newest and (today or date.today()) - newest <= timedelta(days=max_age):
        return False, None
    return True, newest


def mentions_recent(claim: str) -> bool:
    """Phát biểu có mốc thời gian tương đối ("hôm nay", "hiện nay", "tuần này"…)."""
    return bool(_DAY_WORDS.search(claim) or _RECENT_WORDS.search(claim))


def stale_conflict_date(response: dict, today: date | None = None, max_age_days: int = 2) -> date | None:
    """Nhãn SOURCE_CONFLICT mà bài mâu thuẫn mới nhất đã cũ hơn ``max_age_days`` ngày → ngày của bài đó.

    Tavily có thể chưa trả về bài vừa đăng; khi đó bài cũ cùng chủ đề trông như "mâu thuẫn" với tin mới.
    """
    if response["verdict"]["label"] != "SOURCE_CONFLICT":
        return None
    dates = []
    for item in response["retrieval"]["assessed"]:
        if item["status"] == "conflicts" and item.get("published_at"):
            try:
                dates.append(date.fromisoformat(str(item["published_at"])[:10]))
            except ValueError:
                continue
    if not dates or (today or date.today()) - max(dates) <= timedelta(days=max_age_days):
        return None
    return max(dates)
