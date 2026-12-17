import json

import pytest

from src.llm_source_verifier import GemmaSourceVerifier, parse_labels
from src.schemas import Evidence
from src.source_attribution import AttributionThresholds, SourceAttributionPipeline
from src.hybrid_retriever import HybridSourceRetriever
from src.source_reranker import LexicalSourceScorer


def reply(text, finish="STOP"):
    return {"candidates": [{"finishReason": finish, "content": {"parts": [{"text": text}]}}]}


def test_parse_labels_maps_each_passage_and_defaults_missing_to_not_enough():
    raw = reply('```json\n{"ket_qua": [{"id": 1, "nhan": "xac_nhan", "ly_do": "khớp"},'
                ' {"id": 3, "nhan": "mau_thuan", "ly_do": "lệch số"}, {"id": 9, "nhan": "xac_nhan"}]}\n```')
    vectors, reasons = parse_labels(raw, 3)
    assert vectors == [[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, 1.0, 0.0]]
    assert reasons == ["khớp", "", "lệch số"]


@pytest.mark.parametrize("raw", [reply("không có json"), reply('{"ket_qua": []}', finish="SAFETY"), {}])
def test_bad_replies_raise_instead_of_silently_saying_no_source(raw):
    verifier = GemmaSourceVerifier(api_key="k", transport=lambda *_: raw)
    with pytest.raises(RuntimeError):
        verifier.predict_probabilities_batch("claim", ["đoạn"])


def test_missing_key_is_reported(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        GemmaSourceVerifier()


def test_request_sends_all_passages_once_and_never_puts_key_in_url():
    sent = []

    def transport(request, timeout):
        sent.append(request)
        return reply('{"ket_qua": [{"id": 1, "nhan": "khong_du"}, {"id": 2, "nhan": "xac_nhan"}]}')

    verifier = GemmaSourceVerifier(model="gemma-4-26b-a4b-it", api_key="secret", transport=transport)
    assert verifier.predict_probabilities_batch("Giá xăng giảm", ["A", "B"]) == [[0, 0, 1], [1, 0, 0]]
    assert len(sent) == 1 and "secret" not in sent[0].full_url
    body = json.loads(sent[0].data.decode("utf-8"))
    assert "[Đoạn 1]\nA" in body["contents"][0]["parts"][0]["text"]


def test_pipeline_with_gemma_labels_gives_source_labels():
    corpus = [Evidence(document_id="d1", passage_id="d1-p1", source="Tuổi Trẻ", url="https://tuoitre.vn/b",
                       domain="tuoitre.vn", source_type="news",
                       content="Giá xăng RON 95 giảm 500 đồng mỗi lít từ chiều nay. Liên Bộ điều hành.")]

    def make(label):
        verifier = GemmaSourceVerifier(api_key="k", transport=lambda *_: reply(
            json.dumps({"ket_qua": [{"id": i, "nhan": label} for i in range(1, 20)]})))
        return SourceAttributionPipeline(HybridSourceRetriever(corpus, window=1), LexicalSourceScorer(), verifier,
                                         AttributionThresholds(relevance=0.3, support=0.8))

    claim = "Giá xăng RON 95 giảm 500 đồng mỗi lít"
    assert make("xac_nhan").run(claim).label == "SOURCE_FOUND"
    assert make("mau_thuan").run(claim).label == "SOURCE_CONFLICT"
    assert make("khong_du").run(claim).label == "NO_SOURCE"


def test_overload_is_retried_then_falls_back_to_other_gemma_model():
    from src.llm_source_verifier import TransientApiError

    seen, waits = [], []

    def transport(request, timeout):
        seen.append(request.full_url.split("/models/")[1].split(":")[0])
        if len(seen) <= 3:
            raise TransientApiError("Gemma 4 lỗi HTTP 503")
        return reply('{"ket_qua": [{"id": 1, "nhan": "xac_nhan"}]}')

    verifier = GemmaSourceVerifier(model="gemma-4-26b-a4b-it", api_key="k", transport=transport, sleep=waits.append)
    assert verifier.predict_probabilities_batch("c", ["a"]) == [[1.0, 0.0, 0.0]]
    assert seen == ["gemma-4-26b-a4b-it"] * 3 + ["gemma-4-31b-it"] and verifier.last_model == "gemma-4-31b-it"
    assert waits == [3.0, 8.0]


def test_persistent_overload_gives_clear_error():
    from src.llm_source_verifier import TransientApiError

    def transport(request, timeout):
        raise TransientApiError("Gemma 4 lỗi HTTP 503 (UNAVAILABLE)")

    verifier = GemmaSourceVerifier(api_key="k", transport=transport, fallbacks=[], sleep=lambda _s: None)
    with pytest.raises(RuntimeError, match="quá tải"):
        verifier.predict_probabilities_batch("c", ["a"])


def test_non_transient_http_error_is_not_retried():
    calls = []

    def transport(request, timeout):
        calls.append(1)
        raise RuntimeError("Gemma 4 lỗi HTTP 403")

    verifier = GemmaSourceVerifier(api_key="k", transport=transport, sleep=lambda _s: None)
    with pytest.raises(RuntimeError, match="403"):
        verifier.predict_probabilities_batch("c", ["a"])
    assert calls == [1]


def test_max_tokens_with_complete_json_is_accepted_and_without_json_is_explained():
    ok = GemmaSourceVerifier(api_key="k", transport=lambda *_: reply('{"ket_qua": [{"id": 1, "nhan": "xac_nhan"}]}',
                                                                     finish="MAX_TOKENS"))
    assert ok.predict_probabilities_batch("c", ["a"]) == [[1.0, 0.0, 0.0]]
    cut = GemmaSourceVerifier(api_key="k", transport=lambda *_: reply('{"ket_qua": [{"id": 1, "nh', finish="MAX_TOKENS"))
    with pytest.raises(RuntimeError, match="token"):
        cut.predict_probabilities_batch("c", ["a"])
