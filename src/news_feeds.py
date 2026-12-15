"""Tin mới từ RSS chính thức của các báo trong allowlist.

Tavily cần thời gian để lập chỉ mục, nên bài vừa đăng thường chưa tìm thấy. RSS có bài trong vòng vài phút và không tốn
credit. RSS chỉ dùng để TÌM ĐƯỜNG DẪN: tiêu đề và mô tả không bao giờ làm bằng chứng; trang gốc vẫn được tải, cắt đoạn
và chấm như mọi trang web khác.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import html
from math import log
import re
from threading import Lock, Thread
import time
from typing import Callable
import xml.etree.ElementTree as ElementTree

from src.vi_text import VIETNAMESE_STOPWORDS, syllables

VIETNAM = timezone(timedelta(hours=7))


@dataclass(frozen=True)
class FeedItem:
    url: str
    title: str
    summary: str
    published: datetime


def parse_feed_date(raw: str) -> datetime | None:
    """RFC 822 ("Tue, 15 Dec 2026 23:25:06 +07:00") hoặc kiểu Mỹ ("12/16/2026 1:07:00 AM"); thiếu múi giờ = giờ Việt Nam."""
    raw = re.sub(r"\s+", " ", raw or "").strip()
    raw = re.sub(r"([+-]\d{2}):(\d{2})$", r"\1\2", raw)
    raw = re.sub(r"([+-]\d{2})$", r"\g<1>00", raw)
    try:
        value = datetime.strptime(raw, "%m/%d/%Y %I:%M:%S %p")
    except ValueError:
        try:
            value = parsedate_to_datetime(raw)
        except (TypeError, ValueError, IndexError):
            return None
    return value if value.tzinfo else value.replace(tzinfo=VIETNAM)


def _plain(markup: str | None) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(markup or "")))).strip()


def parse_feed(raw: bytes) -> list[FeedItem]:
    if b"<!DOCTYPE" in raw[:2000] or b"<!ENTITY" in raw:  # không nhận DTD/thực thể (bom XML)
        return []
    try:
        root = ElementTree.fromstring(raw.strip())
    except ElementTree.ParseError:
        return []
    items = []
    for node in root.iter("item"):
        url, published = (node.findtext("link") or "").strip(), parse_feed_date(node.findtext("pubDate") or "")
        title = _plain(node.findtext("title"))
        if url and title and published:
            items.append(FeedItem(url, title, _plain(node.findtext("description")), published))
    return items


class NewsFeeds:
    """Danh sách bài mới, tải lại tối đa một lần mỗi ``refresh_seconds``. ``fetch(url) -> bytes`` do WebRetriever cấp."""

    def __init__(self, config: dict, fetch: Callable[[str], bytes]) -> None:
        self.urls = list(config.get("urls") or [])
        self.refresh_seconds = float(config.get("refresh_seconds", 600))
        self.max_age = timedelta(days=float(config.get("max_age_days", 14)))
        self.max_pages = int(config.get("max_pages", 4))
        self.min_coverage = float(config.get("min_coverage", 0.5))
        self.workers = int(config.get("workers", 12))
        self.fetch = fetch
        self.failed: list[str] = []
        self._items: dict[str, tuple[FeedItem, frozenset[str], frozenset[str]]] = {}
        self._refreshed_at: float | None = None
        self._lock = Lock()
        self._refreshing = False

    def ensure_fresh(self) -> None:
        """Lần đầu thì chờ tải; về sau dùng danh sách đang có và tải lại ở luồng nền để không làm chậm lượt tra."""
        if self._refreshed_at is None:
            self.refresh()
        elif time.monotonic() - self._refreshed_at >= self.refresh_seconds and not self._refreshing:
            self._refreshing = True

            def work() -> None:
                try:
                    self.refresh()
                finally:
                    self._refreshing = False

            Thread(target=work, daemon=True).start()

    def refresh(self) -> None:
        with self._lock:
            if self._refreshed_at is not None and time.monotonic() - self._refreshed_at < self.refresh_seconds:
                return

            def load(url: str) -> list[FeedItem] | None:
                try:
                    return parse_feed(self.fetch(url))
                except Exception:  # một RSS hỏng không được làm hỏng cả lượt tra
                    return None

            with ThreadPoolExecutor(max_workers=self.workers) as pool:
                batches = list(pool.map(load, self.urls))
            self.failed = [url for url, batch in zip(self.urls, batches) if not batch]
            now = datetime.now(timezone.utc)
            merged = {url: entry for url, entry in self._items.items()}
            for item in (item for batch in batches for item in batch or []):
                if item.url not in merged:
                    title = _terms(item.title)
                    merged[item.url] = (item, title, title | _terms(item.summary))
            self._items = {url: entry for url, entry in merged.items()
                           if now - self.max_age <= entry[0].published <= now + timedelta(days=1)}
            self._refreshed_at = time.monotonic()

    def __len__(self) -> int:
        return len(self._items)

    def search(self, claim: str) -> list[FeedItem]:
        """Bài có tiêu đề + mô tả phủ phần lớn từ nội dung của claim, khớp nhất trước; ngang nhau thì mới hơn trước.

        Từ hiếm trong kho RSS (tên riêng, con số) nặng hơn từ phổ biến.
        """
        self.ensure_fresh()
        terms, entries = _terms(claim), list(self._items.values())
        if not terms or not entries:
            return []
        weights = {t: log(1 + len(entries) / (1 + sum(t in full for _, _, full in entries))) for t in terms}
        total = sum(weights.values())
        scored = []
        for item, title, full in entries:
            coverage = sum(weights[t] for t in terms & full) / total
            if coverage >= self.min_coverage:
                title_fit = sum(weights[t] for t in terms & title) / total
                scored.append((round(coverage + 0.2 * title_fit, 2), item.published, item))
        scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
        return [item for _, _, item in scored[: self.max_pages]]


def _terms(text: str) -> frozenset[str]:
    """Âm tiết nội dung + cặp âm tiết liền nhau (xấp xỉ từ ghép), không dấu câu."""
    raw = syllables(text)
    pairs = {f"{a}_{b}" for a, b in zip(raw, raw[1:]) if a not in VIETNAMESE_STOPWORDS and b not in VIETNAMESE_STOPWORDS}
    return frozenset({t for t in raw if t not in VIETNAMESE_STOPWORDS} | pairs)
