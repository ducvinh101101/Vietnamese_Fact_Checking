"""Đưa ngày tháng về MỘT cách viết trước khi chấm bằng verifier.

Vì sao: verifier PhoBERT lật từ SUPPORTED sang REFUTED chỉ vì claim ghi "21.11" / "1-7-2027" còn bài ghi "21/11" /
"1/7/2027" (P(SUPPORTED) 0,04 → 0,99 khi viết giống nhau). Chỉ đổi đầu vào của verifier; đoạn trích dẫn hiển thị cho
người dùng giữ nguyên văn. Ngày khác nhau vẫn khác nhau.
"""

from __future__ import annotations

import re

_FULL = re.compile(r"(?<![\d.,/\-])(\d{1,2})([/.\-])(\d{1,2})\2(\d{4})(?!\d|[.,/\-]\d)")
_WORDS = re.compile(r"(?<!\d)(\d{1,2})\s+tháng\s+(\d{1,2})(?:\s*,?\s*năm\s+(\d{4}))?(?!\d)", re.IGNORECASE)
# Ngày/tháng không có năm ("21.11", "21-11") dễ lẫn với khoảng ("3-5 lần"), tỉ số, số thập phân → chỉ đổi khi
# ngay trước là từ chỉ thời điểm.
_SHORT = re.compile(
    r"(?<!\w)((?:ngày|sáng|trưa|chiều|tối|đêm|khuya|hôm)\s+)(\d{1,2})[/.\-](\d{1,2})"
    r"(?!\d|[.,/\-]\d|\s*%)", re.IGNORECASE)


def _join(original: str, day: str, month: str, year: str | None = None) -> str:
    if not (1 <= int(day) <= 31 and 1 <= int(month) <= 12):
        return original
    return f"{int(day)}/{int(month)}" + (f"/{year}" if year else "")


def canonical_dates(text: str) -> str:
    """"21.11", "21-11", "ngày 21 tháng 11" → "21/11"; có năm → "21/11/2026". Không đụng số/khoảng khác."""
    text = _FULL.sub(lambda m: _join(m[0], m[1], m[3], m[4]), text)
    text = _WORDS.sub(lambda m: _join(m[0], m[1], m[2], m[3]), text)

    def short(match: re.Match) -> str:
        date = _join("", match[2], match[3])
        return match[1] + date if date else match[0]

    return _SHORT.sub(short, text)


class NormalizingVerifier:
    """Bọc verifier: chuẩn hóa ngày ở cả claim lẫn đoạn rồi mới chấm."""

    def __init__(self, inner: object) -> None:
        self.inner = inner

    def predict_probabilities_batch(self, claim: str, evidences: list[str]) -> list[list[float]]:
        return self.inner.predict_probabilities_batch(  # type: ignore[attr-defined]
            canonical_dates(claim), [canonical_dates(evidence) for evidence in evidences])

    def __getattr__(self, name: str):
        return getattr(self.__dict__["inner"], name)
