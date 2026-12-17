"""Chạy app.py thật bằng Streamlit AppTest, thay pipeline nặng (PhoBERT, Tavily) bằng kho nhỏ + web giả."""

from pathlib import Path

import pytest

pytest.importorskip("streamlit.testing.v1")
from streamlit.testing.v1 import AppTest

import src.source_attribution_factory as factory
from src.hybrid_retriever import FusedRetriever, HybridSourceRetriever
from src.schemas import Evidence
from src.source_attribution import AttributionThresholds, SourceAttributionPipeline
from src.source_reranker import LexicalSourceScorer

APP = str(Path(__file__).resolve().parents[1] / "app.py")
CORPUS = [
    Evidence(document_id="d1", passage_id="d1-p1", source="Tuổi Trẻ", url="https://tuoitre.vn/b", domain="tuoitre.vn",
             source_type="news", content="Giá xăng RON 95 giảm 500 đồng mỗi lít từ chiều nay. Liên Bộ điều hành."),
    Evidence(document_id="d2", passage_id="d2-p1", source="Thanh Niên", url="https://thanhnien.vn/c",
             domain="thanhnien.vn", source_type="news",
             content="Đội tuyển Việt Nam thắng Thái Lan 2-0 tại Mỹ Đình. Huấn luyện viên hài lòng."),
]


class WebRetriever:
    """Web giả: trạng thái lần lượt lấy từ ``statuses`` (lặp lại phần tử cuối)."""

    def __init__(self, statuses):
        self.statuses, self.calls, self.last_status = list(statuses), 0, "not_run"

    def search(self, claim, top_k=3):
        self.last_status = self.statuses[min(self.calls, len(self.statuses) - 1)]
        self.calls += 1
        return []


def start_app(monkeypatch, statuses=("ok",)):
    web = WebRetriever(statuses)

    def build_pipeline(*_args, **_kwargs):
        retriever = FusedRetriever([HybridSourceRetriever(CORPUS, window=1), web])
        return SourceAttributionPipeline(retriever, LexicalSourceScorer(), None,
                                         AttributionThresholds(relevance=0.4, lexical_support=0.6))

    monkeypatch.setattr(factory, "build_pipeline", build_pipeline)
    monkeypatch.setattr(factory, "build_verifier", lambda *_a, **_k: None)
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    return at, web


def check(at, claim):
    at.text_area(key="claim").input(claim)
    next(button for button in at.button if button.label == "Kiểm tra nguồn").click()
    at.run()
    assert not at.exception, at.exception
    return at.session_state["result"]["response"]


@pytest.fixture(autouse=True)
def isolate_app():
    """Xóa cache Streamlit; khôi phục biến môi trường (app.py gọi load_dotenv → TAVILY_API_KEY)."""
    import os

    import streamlit as st

    environ = dict(os.environ)
    st.cache_data.clear()
    st.cache_resource.clear()
    yield
    st.cache_data.clear()
    st.cache_resource.clear()
    os.environ.clear()
    os.environ.update(environ)


def test_second_check_uses_the_newly_typed_claim(monkeypatch):
    at, _web = start_app(monkeypatch)
    first = check(at, "Giá xăng RON 95 giảm 500 đồng mỗi lít")
    assert first["verdict"]["label"] == "SOURCE_FOUND"
    second = check(at, "Việt Nam thắng Thái Lan 2-0 tại Mỹ Đình")
    assert at.session_state["result"]["claim"] == "Việt Nam thắng Thái Lan 2-0 tại Mỹ Đình"
    assert second["citations"][0]["domain"] == "thanhnien.vn"


def test_web_failure_retries_once_warns_and_is_not_cached(monkeypatch):
    at, web = start_app(monkeypatch, ["pages_unreachable"])
    response = check(at, "Giá xăng RON 95 giảm 500 đồng mỗi lít")
    assert response["retrieval"]["web_status"] == "pages_unreachable"
    assert web.calls == 2  # lần đầu + thử lại một lần
    assert any("chưa tra được web" in warning.value for warning in at.warning)
    check(at, "Giá xăng RON 95 giảm 500 đồng mỗi lít")
    assert web.calls == 4  # kết quả lỗi không được cache → tra lại


def test_transient_failure_then_success_is_cached_without_warning(monkeypatch):
    at, web = start_app(monkeypatch, ["local_only", "ok"])
    response = check(at, "Giá xăng RON 95 giảm 500 đồng mỗi lít")
    assert response["retrieval"]["web_status"] == "ok"
    assert not any("chưa tra được web" in warning.value for warning in at.warning)
    check(at, "Giá xăng RON 95 giảm 500 đồng mỗi lít")
    assert web.calls == 2  # lần thành công đã được cache


def test_rate_limit_is_not_retried(monkeypatch):
    at, web = start_app(monkeypatch, ["rate_limited"])
    check(at, "Giá xăng RON 95 giảm 500 đồng mỗi lít")
    assert web.calls == 1
    assert any("giới hạn số lần tìm web" in warning.value for warning in at.warning)


def show_response(monkeypatch, response):
    """Hiển thị một kết quả dựng sẵn (không chạy pipeline)."""
    class Fixed:
        def run_json(self, _claim):
            return response

    monkeypatch.setattr(factory, "build_pipeline", lambda *_a, **_k: Fixed())
    monkeypatch.setattr(factory, "build_verifier", lambda *_a, **_k: None)
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    check(at, "Bộ Giáo dục quyết định bỏ môn Toán khỏi kỳ thi")
    return at, " ".join(block.value for block in at.markdown)


def fixed_response(label, assessed):
    return {"verdict": {"label": label, "label_text": "Nhãn gốc", "confidence": 0.6, "explanation": "Giải thích gốc.",
                        "independent_sources": ["a.vn"]},
            "queries": ["q"], "citations": assessed[:1],
            "retrieval": {"retrieved_count": len(assessed), "web_status": "ok", "assessed": assessed}}


def fixed_passage(name, status, relevance, supported, refuted, published="2026-01-02"):
    return {"passage_id": name, "document_id": name, "relevance": relevance, "status": status,
            "verifier_probabilities": {"SUPPORTED": supported, "REFUTED": refuted, "NOT_ENOUGH_INFO": 0.0},
            "matched_details": [], "conflicting_details": [], "missing_details": [], "source": name, "domain": "a.vn",
            "url": f"https://a.vn/{name}", "title": name, "published_at": published, "retrieved_at": None,
            "source_type": "news", "content": f"Nội dung {name}"}


def test_weak_support_with_stronger_conflict_shows_needs_review(monkeypatch):
    at, text = show_response(monkeypatch, fixed_response("SOURCE_FOUND", [
        fixed_passage("yeu", "supports", 0.70, 0.85, 0.1), fixed_passage("manh", "conflicts", 0.81, 0.01, 0.98)]))
    assert "Cần kiểm tra thêm" in text and "Đoạn mâu thuẫn với phát biểu" in text
    assert at.session_state["result"]["response"]["verdict"]["label"] == "SOURCE_FOUND"  # nhãn gốc không đổi


def test_strong_support_keeps_original_verdict(monkeypatch):
    at, text = show_response(monkeypatch, fixed_response("SOURCE_FOUND", [
        fixed_passage("manh", "supports", 0.95, 0.95, 0.0), fixed_passage("khac", "conflicts", 0.7, 0.0, 0.9)]))
    assert "Cần kiểm tra thêm" not in text and "Nhãn gốc" in text and not at.info


def test_conflict_from_old_articles_warns_about_missing_news(monkeypatch):
    """Chỉ nhắc "có thể chưa thấy bài mới nhất" khi phát biểu nói về hiện tại."""
    at, _text = show_response(monkeypatch, fixed_response("SOURCE_CONFLICT", [
        fixed_passage("cu", "conflicts", 0.8, 0.0, 0.98)]))
    assert not any("02/01/2026" in info.value for info in at.info)
    check(at, "Hôm nay Bộ Giáo dục quyết định bỏ môn Toán khỏi kỳ thi")
    assert any("02/01/2026" in info.value for info in at.info)


def test_old_source_for_today_claim_shows_needs_review(monkeypatch):
    at, _text = show_response(monkeypatch, fixed_response("SOURCE_FOUND", [
        fixed_passage("cu", "supports", 0.95, 0.95, 0.0, "2023-03-01")]))
    check(at, "Bộ Giáo dục công bố lịch thi ngay trong hôm nay")
    text = " ".join(block.value for block in at.markdown)
    assert "Cần kiểm tra thêm" in text and "01/03/2023" in text


def test_partial_web_failure_warns_and_is_not_cached(monkeypatch):
    at, web = start_app(monkeypatch, ["ok"])
    web.last_warning = "rate_limited"
    check(at, "Giá xăng RON 95 giảm 500 đồng mỗi lít")
    assert web.calls == 1 and any("chỉ tra được một phần" in item.value for item in at.warning)
    check(at, "Giá xăng RON 95 giảm 500 đồng mỗi lít")
    assert web.calls == 2


def test_no_source_shows_relevance_not_match_score_and_only_used_queries(monkeypatch):
    """NO_SOURCE: confidence = 1 − liên quan cao nhất, không được hiện thành "Điểm khớp" cao."""
    at, _web = start_app(monkeypatch)
    response = check(at, "Bộ Y tế khuyến cáo uống nước chanh ấm mỗi sáng giúp chữa khỏi ung thư gan.")
    assert response["verdict"]["label"] == "NO_SOURCE"
    page = " ".join(block.value for block in at.markdown)
    assert "Liên quan cao nhất" in page and "Điểm khớp</div>" not in page
    used = [block.value for block in at.code]
    assert used and len(used) <= 2 and used == response["queries"][: len(used)]


def test_gemma_engine_is_selectable_and_shows_labels_not_probabilities(monkeypatch):
    import src.source_service as service

    calls = []

    def build_source_pipeline(engine="phobert", phobert=None, legacy=None):
        calls.append(engine)
        retriever = FusedRetriever([HybridSourceRetriever(CORPUS, window=1), WebRetriever(("ok",))])

        class Fake:
            def predict_probabilities_batch(self, claim, evidences):
                return [[1.0, 0.0, 0.0] for _ in evidences]

        return SourceAttributionPipeline(retriever, LexicalSourceScorer(), Fake(),
                                         AttributionThresholds(relevance=0.4, support=0.8))

    monkeypatch.setattr(service, "build_source_pipeline", build_source_pipeline)
    monkeypatch.setattr(factory, "build_verifier", lambda *_a, **_k: None)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    at.segmented_control(key="engine").set_value("gemma")
    at.run()
    response = check(at, "Giá xăng RON 95 giảm 500 đồng mỗi lít")
    assert calls == ["gemma"] and response["verdict"]["label"] == "SOURCE_FOUND"
    page = " ".join(block.value for block in at.markdown)
    assert "Gemma 4 chấm: <b>Xác nhận</b>" in page and "Xác nhận <b>1.00</b>" not in page


def test_result_card_suggests_next_step_and_clear_button_resets(monkeypatch):
    at, _web = start_app(monkeypatch)
    check(at, "Giá xăng RON 95 giảm 500 đồng mỗi lít")
    assert "Nên làm gì tiếp?" in " ".join(block.value for block in at.markdown)
    next(button for button in at.button if button.label == "Xóa").click()
    at.run()
    assert not at.exception and at.text_area(key="claim").value == "" and "result" not in at.session_state


def test_local_only_option_builds_pipeline_without_web(monkeypatch):
    import src.source_service as service

    options = []

    def build_source_pipeline(engine="phobert", phobert=None, legacy=None, use_web=None):
        options.append(use_web)
        return SourceAttributionPipeline(HybridSourceRetriever(CORPUS, window=1), LexicalSourceScorer(), None,
                                         AttributionThresholds(relevance=0.4, lexical_support=0.6))

    monkeypatch.setattr(service, "build_source_pipeline", build_source_pipeline)
    monkeypatch.setattr(factory, "build_verifier", lambda *_a, **_k: None)
    monkeypatch.setenv("TAVILY_API_KEY", "test-key")
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    at.toggle(key="local_only").set_value(True)
    at.run()
    response = check(at, "Giá xăng RON 95 giảm 500 đồng mỗi lít")
    assert options == [False] and response["verdict"]["label"] == "SOURCE_FOUND"


def test_progress_steps_are_shown_and_cached_rerun_says_so(monkeypatch):
    at, _web = start_app(monkeypatch)
    check(at, "Giá xăng RON 95 giảm 500 đồng mỗi lít")
    labels = [block.label for block in at.get("expander")] + [str(block.proto) for block in at.get("status")]
    page = " ".join(labels)
    assert "Đã xong sau" in page
    check(at, "Giá xăng RON 95 giảm 500 đồng mỗi lít")
    page = " ".join([block.label for block in at.get("expander")] + [str(block.proto) for block in at.get("status")])
    assert "Đã kiểm tra câu này trước đó" in page


def test_pipeline_reports_each_step():
    from src.hybrid_retriever import FusedRetriever, HybridSourceRetriever
    from src.progress import reporting

    steps = []
    pipeline = SourceAttributionPipeline(FusedRetriever([HybridSourceRetriever(CORPUS, window=1), WebRetriever(("ok",))]),
                                         LexicalSourceScorer(), None, AttributionThresholds(relevance=0.4))
    with reporting(steps.append):
        pipeline.run("Giá xăng RON 95 giảm 500 đồng mỗi lít")
    assert steps[0] == "Tìm bài báo liên quan" and "Tìm trong kho bài báo trên máy" in steps
    assert any(step.startswith("Chấm độ liên quan") for step in steps) and steps[-1].startswith("So số liệu")
