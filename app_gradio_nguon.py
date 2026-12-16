"""Giao diện Gradio cho bài toán KIỂM TRA NGUỒN: phát biểu này có nguồn thật không?

    py -3.13 app_gradio_nguon.py            # mở http://127.0.0.1:7860
    py -3.13 app_gradio_nguon.py --share    # link công khai tạm thời để demo

Dùng chung pipeline (src/source_service.py) và phần diễn giải kết quả (src/source_view.py) với app.py (Streamlit),
nên cùng một phát biểu cho cùng nhãn ở hai giao diện. Hai mô hình chấm: PhoBERT (máy cục bộ) hoặc Gemma 4 (Gemini API).
"""

from __future__ import annotations

import argparse
import os
from datetime import datetime
from functools import lru_cache
from html import escape
from pathlib import Path
import time

import gradio as gr
import yaml

from src.env_loader import load_dotenv
from src.source_service import build_source_pipeline, engine_label, gemma_available
from src.source_view import STATUS_TEXT, summarize, verifier_line

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")
CONFIG = yaml.safe_load((ROOT / "configs" / "source_attribution.yaml").read_text(encoding="utf-8"))
WEB_QUERIES = int(CONFIG["web_retrieval"]["limits"].get("requests_per_claim", 1))
SOURCE_COUNT = len({entry["name"] for entry in CONFIG["web_retrieval"]["source_policy"]["allowlist"]})
ENGINES = {engine_label("phobert", CONFIG): "phobert", engine_label("rt_v2", CONFIG): "rt_v2",
           "Gemma 4 – Gemini API": "gemma"}
EXAMPLES = [
    "Từ ngày 1/7/2025, cả nước vận hành chính quyền địa phương hai cấp và còn 34 tỉnh, thành phố.",
    "Bộ Y tế khuyến cáo uống nước chanh ấm mỗi sáng giúp chữa khỏi ung thư gan.",
    "Giá xăng RON 95 giảm 500 đồng mỗi lít từ chiều nay.",
]
TONE = {"SOURCE_FOUND": "found", "SOURCE_CONFLICT": "conflict", "NO_SOURCE": "none", "NEEDS_REVIEW": "conflict"}
STATUS_TONE = {"supports": "found", "conflicts": "conflict", "related": "neutral", "unrelated": "muted"}

CSS = """
.gradio-container {max-width: 960px !important; margin: auto;}
#masthead {border-bottom: 1px solid var(--border-color-primary); padding-bottom: 14px; margin-bottom: 4px;}
#masthead .kicker {color: #1E40AF; font-size: .78rem; font-weight: 600; letter-spacing: .12em; text-transform: uppercase;}
#masthead h1 {font-size: 2rem; margin: 6px 0;}
#masthead p {opacity: .8; margin: 0;}
.chips {display: flex; flex-wrap: wrap; gap: 6px; margin: 6px 0;}
.chip {font-size: .8rem; padding: 3px 10px; border-radius: 999px; border: 1px solid var(--border-color-primary);}
.found {color: #166534; background: #F0FDF4; border-color: #86EFAC;}
.conflict {color: #92400E; background: #FFFBEB; border-color: #FCD34D;}
.none {color: #991B1B; background: #FEF2F2; border-color: #FCA5A5;}
.neutral {color: #334155; background: #F1F5F9; border-color: #CBD5E1;}
.muted {opacity: .7;}
.verdict {border: 1px solid; border-left-width: 6px; border-radius: 12px; padding: 16px 18px; margin: 8px 0;}
.verdict .title {font-size: 1.5rem; font-weight: 700;}
.verdict .code {font-family: monospace; font-size: .75rem; opacity: .7; float: right;}
.verdict .claim {font-style: italic; margin: 8px 0 4px;}
.stats {display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin-top: 12px;}
.stat {border: 1px solid var(--border-color-primary); border-radius: 8px; padding: 8px 10px; background: rgba(255,255,255,.6);}
.stat .k {font-size: .72rem; text-transform: uppercase; letter-spacing: .05em; opacity: .75;}
.stat .v {font-size: 1.3rem; font-weight: 600; color: #1C1917;}
.notice {border-radius: 8px; padding: 8px 12px; margin: 6px 0; font-size: .92rem;}
.notice.warning {background: #FFFBEB; border: 1px solid #FCD34D; color: #92400E;}
.notice.info {background: #EFF6FF; border: 1px solid #BFDBFE; color: #1E40AF;}
.src {border: 1px solid var(--border-color-primary); border-radius: 10px; padding: 12px 14px; margin: 8px 0;}
.src .head {display: flex; gap: 8px; align-items: center; flex-wrap: wrap;}
.src .name {font-weight: 600;}
.src .quote {border-left: 3px solid var(--border-color-primary); padding-left: 10px; margin: 8px 0; line-height: 1.55;}
.src .meta {font-size: .8rem; opacity: .75;}
.empty {border: 1px dashed var(--border-color-primary); border-radius: 10px; padding: 12px; opacity: .8;}
h3.sec {margin: 18px 0 4px;}
@media (max-width: 640px) { .stats {gap: 4px;} .stat .v {font-size: 1.05rem;} }
"""

HEADER = f"""
<div id="masthead">
  <div class="kicker">Kiểm tra nguồn tin tiếng Việt</div>
  <h1>Phát biểu này có nguồn thật không?</h1>
  <p>Hệ thống tìm trong kho ViFactCheck (1.041 bài báo) và web giới hạn {SOURCE_COUNT} nguồn chính thống, đối chiếu
  từng đoạn rồi cho biết có nguồn nói cùng nội dung hay không, kèm đoạn trích và đường dẫn để bạn tự kiểm tra.</p>
</div>"""


@lru_cache(maxsize=1)
def phobert_verifier():
    from src.source_attribution_factory import build_verifier

    return build_verifier(CONFIG)


@lru_cache(maxsize=1)
def legacy_verifier():
    from src.source_service import build_legacy_verifier

    return build_legacy_verifier(CONFIG)


@lru_cache(maxsize=3)
def pipeline(engine: str):
    return build_source_pipeline(engine, phobert=phobert_verifier(),
                                 legacy=legacy_verifier() if engine == "rt_v2" else None)


def chip(text: str, tone: str = "") -> str:
    return f'<span class="chip {tone}">{escape(str(text))}</span>'


def date_text(value) -> str:
    if not value:
        return "không rõ"
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).strftime("%d/%m/%Y")
    except ValueError:
        return escape(str(value))


def passage_html(item: dict, llm: bool, show_status: bool = False) -> str:
    chips = [chip(f"Liên quan {float(item['relevance']):.2f}")]
    if show_status:
        chips.insert(0, chip(STATUS_TEXT.get(item["status"], item["status"]), STATUS_TONE.get(item["status"], "muted")))
    facets = ([chip(f"Khớp: {d}", "found") for d in item.get("matched_details", [])]
              + [chip(f"Lệch: {d}", "conflict") for d in item.get("conflicting_details", [])]
              + [chip(f"Không nhắc tới: {d}", "muted") for d in item.get("missing_details", [])])
    url = str(item.get("url") or "")
    link = f' · <a href="{escape(url)}" target="_blank" rel="noopener">Mở bài gốc</a>' if url.startswith(("https://", "http://")) else ""
    line = verifier_line(item.get("verifier_probabilities"), llm)
    return (f'<div class="src"><div class="head"><span class="name">{escape(str(item.get("source") or "Không rõ nguồn"))}</span>'
            f'<span class="meta">{escape(str(item.get("domain") or "kho cục bộ"))}</span>{"".join(chips)}</div>'
            f'<div class="quote">{escape(str(item["content"]))}</div>'
            + (f'<div class="chips">{"".join(facets)}</div>' if facets else "")
            + (f'<div class="meta">{escape(line)}</div>' if line else "")
            + f'<div class="meta">Xuất bản: {date_text(item.get("published_at"))}{link}</div></div>')


def render(claim: str, response: dict, seconds: float, engine: str) -> tuple[str, str, str]:
    """→ (kết luận + nguồn trích dẫn, các đoạn đã đánh giá, truy vấn)."""
    llm = engine == "gemma"
    view = summarize(claim, response, WEB_QUERIES)
    notices = "".join(f'<div class="notice {kind}">{escape(text).replace("**", "")}</div>'
                      for kind, text in view["notices"])
    score_name, score = view["score"]
    sources = "".join(chip(domain, "neutral") for domain in view["sources"])
    card = (f'<div class="verdict {TONE.get(view["label"], "neutral")}" role="status">'
            f'<span class="code">{escape(view["label"])}</span><div class="title">{escape(view["title"])}</div>'
            f'<div class="claim">“{escape(claim)}”</div><div>{escape(view["explanation"])}</div>'
            f'<div class="stats"><div class="stat"><div class="k">{escape(score_name)}</div><div class="v">{score:.2f}</div></div>'
            f'<div class="stat"><div class="k">Nguồn độc lập</div><div class="v">{len(view["sources"])}</div></div>'
            f'<div class="stat"><div class="k">Đoạn đã đánh giá</div><div class="v">{len(response["retrieval"]["assessed"])}</div></div></div>'
            + (f'<div class="chips">{sources}</div>' if sources else "") + "</div>")
    caption = (f'<div class="meta">Xử lý trong {seconds:.1f} giây · mô hình chấm: '
               f'{escape(engine_label(engine, CONFIG))}. Điểm khớp đo mức độ đoạn trích khớp phát biểu, '
               "không phải xác suất phát biểu đúng.</div>")
    cited = "".join(passage_html(item, llm) for item in response["citations"]) or (
        '<div class="empty">Không có đoạn nào đủ liên quan và được xác nhận để làm nguồn cho phát biểu này. '
        "Có thể thông tin chưa được báo chí chính thống đăng, hoặc phát biểu đã bị diễn đạt sai lệch.</div>")
    opposing = ""
    if view["opposing"]:
        opposing = '<h3 class="sec">Đoạn mâu thuẫn với phát biểu</h3>' + "".join(
            passage_html(item, llm) for item in view["opposing"][:2])
    main = notices + card + caption + '<h3 class="sec">Nguồn được dùng để kết luận</h3>' + cited + opposing
    assessed = "".join(passage_html(item, llm, show_status=True) for item in response["retrieval"]["assessed"])
    queries = "\n".join(f"- `{query}`" for query in view["queries"])
    return main, assessed or '<div class="empty">Không có đoạn nào.</div>', queries


def check(claim: str, engine_name: str):
    text = (claim or "").strip()
    engine = ENGINES.get(engine_name, "phobert")
    if len(text) < 10:
        return '<div class="notice warning">Hãy nhập một phát biểu đầy đủ (ít nhất 10 ký tự).</div>', "", ""
    if engine == "gemma" and not gemma_available():
        return '<div class="notice warning">Chưa có GEMINI_API_KEY trong .env nên chưa dùng được Gemma 4.</div>', "", ""
    started = time.perf_counter()
    try:
        response = pipeline(engine).run_json(text[:2000])
    except (RuntimeError, ValueError) as error:
        return f'<div class="notice warning">Không kiểm tra được: {escape(str(error))}</div>', "", ""
    return render(text, response, time.perf_counter() - started, engine)


def build_ui() -> gr.Blocks:
    web = bool(CONFIG["web"].get("enabled")) and bool(os.environ.get("TAVILY_API_KEY"))
    status = (chip(f"Web: {SOURCE_COUNT} nguồn chính thống", "found") if web
              else chip("Chỉ kho cục bộ (chưa có TAVILY_API_KEY)", "muted"))
    gemma = chip("Gemma 4: sẵn sàng" if gemma_available() else "Gemma 4: chưa có GEMINI_API_KEY",
                 "found" if gemma_available() else "muted")
    with gr.Blocks(title="Kiểm tra nguồn tin tiếng Việt", css=CSS, theme=gr.themes.Soft()) as demo:
        gr.HTML(HEADER + f'<div class="chips">{status}{gemma}</div>')
        engine = gr.Radio(list(ENGINES), value=next(iter(ENGINES)), label="Mô hình chấm từng đoạn")
        claim = gr.Textbox(label="Phát biểu cần kiểm tra", lines=3, max_length=2000,
                           placeholder="Ví dụ: Từ ngày 1/7/2025, cả nước còn 34 tỉnh, thành phố.")
        gr.Examples(EXAMPLES, inputs=claim, label="Thử nhanh")
        button = gr.Button("Kiểm tra nguồn", variant="primary")
        result = gr.HTML()
        with gr.Accordion("Quá trình tìm kiếm: các đoạn đã đánh giá", open=False):
            assessed = gr.HTML()
        with gr.Accordion("Truy vấn đã dùng", open=False):
            queries = gr.Markdown()
        gr.HTML('<div class="meta">Kết quả chỉ để tham khảo. "Không tìm thấy nguồn" nghĩa là hệ thống không tìm được '
                "nguồn trong phạm vi tra cứu, không chứng minh phát biểu là sai. Truy xuất và xếp hạng luôn dùng "
                "PhoBERT của chế độ kiểm tra nguồn; lựa chọn mô hình chỉ đổi bước chấm cuối, nên ba mô hình "
                "được so trên cùng các đoạn.</div>")
        button.click(check, [claim, engine], [result, assessed, queries], concurrency_limit=1)
        claim.submit(check, [claim, engine], [result, assessed, queries], concurrency_limit=1)
    return demo


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--share", action="store_true", help="tạo link công khai tạm thời")
    parser.add_argument("--port", type=int, default=7860)
    args = parser.parse_args()
    build_ui().queue().launch(server_name="127.0.0.1", server_port=args.port, share=args.share)
