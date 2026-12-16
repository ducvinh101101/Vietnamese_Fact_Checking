"""Tin mới từ RSS: đọc ngày, chọn bài khớp, đọc trước kết quả tìm kiếm, vẫn chạy khi provider lỗi (không dùng mạng)."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

from src.news_feeds import NewsFeeds, parse_feed, parse_feed_date
from src.web_retriever import WebRetrievalError, WebRetriever


def config(tmp_path):
    """Giống tests/test_web_retriever.config. Không import chéo "tests.…": trên máy có gói `tests` khác trong
    site-packages (một số thư viện cài kèm), import đó trỏ nhầm gói và pytest lỗi khi thu thập."""
    loaded = deepcopy(yaml.safe_load((Path(__file__).resolve().parents[1] / "configs/web_retrieval.yaml")
                                     .read_text(encoding="utf-8")))
    loaded["enabled"] = True
    loaded["cache"]["directory"] = str(tmp_path / "cache")
    return loaded

NOW = datetime.now(timezone.utc)
FEED = "https://vnexpress.net/rss/tin-moi-nhat.rss"


def rss(*items):
    body = "".join(f"<item><title>{t}</title><link>{u}</link><description><![CDATA[<a><img/></a>{d}]]></description>"
                   f"<pubDate>{p:%a, %d %b %Y %H:%M:%S +0000}</pubDate></item>" for t, u, d, p in items)
    return f"<rss><channel>{body}</channel></rss>".encode()


ITEMS = rss(("Nâng cấp trạm biến áp Di Linh", "https://vnexpress.net/moi", "Dự án 674 tỉ đồng", NOW - timedelta(hours=1)),
            ("Nâng cấp trạm biến áp Di Linh", "https://vnexpress.net/cu", "Dự án 674 tỉ đồng", NOW - timedelta(days=2)),
            ("Nâng cấp trạm biến áp Di Linh", "https://vnexpress.net/qua-cu", "Dự án 674 tỉ đồng", NOW - timedelta(days=60)),
            ("Giá vàng hôm nay", "https://vnexpress.net/vang", "Vàng tăng", NOW))


@pytest.mark.parametrize("raw", ["Tue, 15 Dec 2026 23:25:06 +07:00", "Tue, 15 Dec 2026 23:25:06 +0700",
                                 "Tue, 15 Dec 2026 23:25:06 +07", "12/15/2026 11:25:06 PM", "Tue, 15 Dec 26 23:25:06 +0700"])
def test_dates_of_all_publishers(raw):
    assert parse_feed_date(raw) == datetime(2026, 12, 15, 16, 25, 6, tzinfo=timezone.utc)


def test_bad_feeds_are_ignored():
    assert parse_feed_date("hôm qua") is None
    assert parse_feed(b"<html>") == [] and parse_feed(b"<!DOCTYPE x [<!ENTITY a 'b'>]><rss/>") == []
    assert parse_feed(ITEMS)[0].summary == "Dự án 674 tỉ đồng"


def test_search_prefers_newer_skips_old_and_unrelated_and_survives_a_dead_feed():
    def fetch(url):
        if url == "dead":
            raise OSError
        return ITEMS

    feeds = NewsFeeds({"urls": ["ok", "dead"]}, fetch)
    found = feeds.search("Trạm biến áp Di Linh được nâng cấp với 674 tỉ đồng")
    assert [item.url for item in found] == ["https://vnexpress.net/moi", "https://vnexpress.net/cu"]
    assert feeds.failed == ["dead"]
    assert feeds.search("Đội tuyển Việt Nam dự World Cup") == []


def retriever(tmp_path, monkeypatch, provider):
    configured = config(tmp_path)
    configured["news_feeds"] = {"enabled": True, "urls": [FEED]}
    monkeypatch.setattr(WebRetriever, "_fetch_feed", lambda self, url: ITEMS)
    lead = "Dự án nâng cấp trạm biến áp Di Linh có tổng vốn 674 tỉ đồng, vừa được gắn biển hoàn thành trong tuần này, giúp tăng khả năng cấp điện cho các tỉnh Nam Tây Nguyên và Nam Trung Bộ."
    page = f'<html><head><meta name="description" content="{lead}"></head><body><p>' + "Nội dung thân bài khác. " * 12 + "</p></body></html>"
    return lead, WebRetriever(configured, api_key="key", provider_request=provider,
                              page_fetcher=lambda url, timeout: (url, page), robots_fetcher=lambda *_: "User-agent: *\nAllow: /")


def test_fresh_pages_are_read_first_and_include_the_lead(tmp_path, monkeypatch):
    lead, web = retriever(tmp_path, monkeypatch, lambda *_: {"results": [{"url": "https://vnexpress.net/tavily"}]})
    found = web.search("Trạm biến áp Di Linh được nâng cấp với 674 tỉ đồng", 20)
    assert [p["url"].rsplit("/", 1)[1] for p in web.last_trace["pages"]][:3] == ["moi", "cu", "tavily"]
    assert {i.evidence.url.rsplit("/", 1)[1] for i in found if i.evidence.content == lead} == {"moi", "cu"}


def test_feeds_still_help_when_provider_fails(tmp_path, monkeypatch):
    def down(*_):
        raise WebRetrievalError("down")

    _, web = retriever(tmp_path, monkeypatch, down)
    assert web.search("Trạm biến áp Di Linh được nâng cấp với 674 tỉ đồng")
    assert web.last_status == "ok" and web.last_warning == "local_only"


def test_feed_outside_allowlist_is_rejected(tmp_path):
    web = WebRetriever(config(tmp_path), api_key="key")
    with pytest.raises(WebRetrievalError):
        web._fetch_feed("https://example.com/rss")


def test_all_configured_feeds_are_on_the_allowlist():
    from src.source_attribution_factory import load_config
    from src.web_retriever import allowed_url

    settings = load_config()["web_retrieval"]
    hosts = {entry["host"] for entry in settings["source_policy"]["allowlist"]}
    assert all(allowed_url(url, hosts) for url in settings["news_feeds"]["urls"])
