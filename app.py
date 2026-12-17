from datetime import datetime
from html import escape
import logging
import os
from pathlib import Path
import re
import threading
import time

import streamlit as st
import yaml

from src.env_loader import load_dotenv
from src.source_service import gemma_available
from src.source_view import summarize
from src.web_retriever import WEB_FAILURE_MESSAGES, WEB_RETRYABLE_STATUSES


ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")
EXAMPLES = {
    "Khớp nguồn": "Tổng thống Brazil Lula hoãn chuyến thăm 6 ngày tới Trung Quốc do bệnh viêm phổi chưa khỏi hẳn.",
    "Bị đổi số": "Tổng thống Brazil Lula hoãn chuyến thăm 10 ngày tới Trung Quốc do bệnh viêm phổi chưa khỏi hẳn.",
    "Tin 2025 (cần web)": "Từ ngày 1/7/2025, cả nước vận hành chính quyền địa phương hai cấp và còn 34 tỉnh, thành phố.",
    "Tin bịa": "Bộ Y tế khuyến cáo uống nước chanh ấm mỗi sáng giúp chữa khỏi ung thư gan.",
}

# Lucide icons (stroke, 24×24) – không dùng emoji làm icon.
ICONS = {
    "check": '<path d="M21.8 10A10 10 0 1 1 17 3.34"/><path d="m9 11 3 3L22 4"/>',
    "alert": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
    "x": '<circle cx="12" cy="12" r="10"/><path d="m15 9-6 6"/><path d="m9 9 6 6"/>',
    "help": '<circle cx="12" cy="12" r="10"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/><path d="M12 17h.01"/>',
}
VERDICT_STYLE = {
    "SOURCE_FOUND": ("found", "check"),
    "SOURCE_CONFLICT": ("conflict", "alert"),
    "NO_SOURCE": ("none", "x"),
    "NEEDS_REVIEW": ("conflict", "help"),  # chỉ ở giao diện, xem src/review_flag.py
    "SUPPORTED": ("found", "check"),
    "REFUTED": ("none", "x"),
    "NOT_ENOUGH_INFO": ("neutral", "help"),
}
STATUS_TEXT = {"supports": "Xác nhận", "conflicts": "Lệch / mâu thuẫn", "related": "Liên quan, chưa đủ",
               "unrelated": "Không liên quan"}
NEXT_STEP = {
    "SOURCE_FOUND": "Mở bài gốc bên dưới để xem đúng bối cảnh trước khi chia sẻ.",
    "SOURCE_CONFLICT": "Xem chi tiết bị ghi “Lệch” bên dưới và so với bài gốc. Nếu phát biểu sai số hoặc ngày, sửa lại rồi kiểm tra lần nữa.",
    "NEEDS_REVIEW": "Đọc cả đoạn xác nhận lẫn đoạn mâu thuẫn, và để ý ngày đăng của từng bài.",
    "NO_SOURCE": "Chưa thể kết luận là sai. Thử viết gọn thành một ý, ghi rõ tên, số và ngày, rồi kiểm tra lại.",
}
STATUS_TONE = {"supports": "found", "conflicts": "conflict", "related": "neutral", "unrelated": "muted"}

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700&family=Newsreader:opsz,wght@6..72,500;6..72,600&display=swap');
:root {
  --ink: #1C1917; --muted: #57534E; --faint: #78716C; --paper: #FAFAF7; --card: #FFFFFF; --line: #E4E2DC;
  --accent: #1E40AF; --accent-soft: #EEF2FF;
  --found: #166534; --found-bg: #F0FDF4; --found-line: #86EFAC;
  --conflict: #92400E; --conflict-bg: #FFFBEB; --conflict-line: #FCD34D;
  --none: #991B1B; --none-bg: #FEF2F2; --none-line: #FCA5A5;
  --neutral: #334155; --neutral-bg: #F1F5F9; --neutral-line: #CBD5E1;
}
.stApp, .stApp p, .stApp li, .stApp label, .stApp textarea, .stApp input, .stApp button p, .stApp a p,
.stApp div[data-testid="stMarkdownContainer"] { font-family: 'Be Vietnam Pro', system-ui, sans-serif; }
.block-container { max-width: 860px; padding-top: 2.2rem; padding-bottom: 4rem; }
.stApp h1, .stApp h2, .stApp h3, .stApp .masthead h1, .serif {
  font-family: 'Newsreader', Georgia, serif !important; letter-spacing: -0.01em; font-weight: 600 !important; }
.masthead { border-bottom: 1px solid var(--line); padding-bottom: 1.1rem; margin-bottom: 1.4rem; }
.kicker { color: var(--accent); font-size: .78rem; font-weight: 600; letter-spacing: .12em; text-transform: uppercase; }
.masthead h1 { font-size: 2.35rem; line-height: 1.15; margin: .35rem 0 .5rem; color: var(--ink); padding: 0; }
.lede { color: var(--muted); font-size: 1.02rem; line-height: 1.6; margin: 0; max-width: 46rem; }
.chips { display: flex; flex-wrap: wrap; gap: .4rem; margin: .2rem 0 .2rem; }
.chip { display: inline-flex; align-items: center; gap: .3rem; font-size: .8rem; line-height: 1.2; padding: .28rem .6rem;
        border-radius: 999px; border: 1px solid var(--line); background: var(--card); color: var(--muted); white-space: nowrap; }
.chip.found { color: var(--found); background: var(--found-bg); border-color: var(--found-line); }
.chip.conflict { color: var(--conflict); background: var(--conflict-bg); border-color: var(--conflict-line); }
.chip.none { color: var(--none); background: var(--none-bg); border-color: var(--none-line); }
.chip.neutral { color: var(--neutral); background: var(--neutral-bg); border-color: var(--neutral-line); }
.chip.muted { color: var(--faint); }
.chip.accent { color: var(--accent); background: var(--accent-soft); border-color: #C7D2FE; }
.dot { width: .45rem; height: .45rem; border-radius: 50%; background: currentColor; display: inline-block; }
.verdict { border: 1px solid var(--line); border-left-width: 6px; border-radius: .75rem; padding: 1.25rem 1.4rem;
           background: var(--card); margin: 1.2rem 0 1rem; }
.verdict.found { border-color: var(--found-line); border-left-color: var(--found); background: var(--found-bg); }
.verdict.conflict { border-color: var(--conflict-line); border-left-color: var(--conflict); background: var(--conflict-bg); }
.verdict.none { border-color: var(--none-line); border-left-color: var(--none); background: var(--none-bg); }
.verdict.neutral { border-color: var(--neutral-line); border-left-color: var(--neutral); background: var(--neutral-bg); }
.verdict-head { display: flex; align-items: center; gap: .75rem; }
.verdict-head svg { width: 2rem; height: 2rem; flex: none; }
.verdict.found .verdict-head { color: var(--found); } .verdict.conflict .verdict-head { color: var(--conflict); }
.verdict.none .verdict-head { color: var(--none); } .verdict.neutral .verdict-head { color: var(--neutral); }
.verdict-title { font-family: 'Newsreader', Georgia, serif; font-size: 1.6rem; font-weight: 600; line-height: 1.2; }
.verdict-code { font-family: ui-monospace, Consolas, monospace; font-size: .75rem; color: var(--faint); margin-left: auto; }
.verdict-claim { font-family: 'Newsreader', Georgia, serif; font-size: 1.08rem; color: var(--ink); font-style: italic;
                 margin: .8rem 0 .4rem; line-height: 1.5; }
.verdict-text { color: var(--ink); margin: .2rem 0 0; line-height: 1.6; }
.stats { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: .75rem; margin-top: 1rem; }
.stat { background: rgba(255,255,255,.7); border: 1px solid var(--line); border-radius: .6rem; padding: .7rem .85rem; }
.stat-label { font-size: .75rem; color: var(--muted); text-transform: uppercase; letter-spacing: .06em; }
.stat-value { font-size: 1.45rem; font-weight: 600; color: var(--ink); font-variant-numeric: tabular-nums; }
.meter { height: .35rem; background: var(--line); border-radius: 999px; overflow: hidden; margin-top: .35rem; }
.meter > span { display: block; height: 100%; background: var(--ink); border-radius: 999px; }
.section-eyebrow { font-size: .74rem; font-weight: 600; letter-spacing: .1em; text-transform: uppercase; color: var(--faint);
                   margin: 1.8rem 0 .1rem; }
.section-title { font-family: 'Newsreader', Georgia, serif; font-size: 1.4rem; font-weight: 600; margin: 0 0 .7rem; color: var(--ink); }
.src-head { display: flex; align-items: center; gap: .7rem; }
.src-badge { width: 2.2rem; height: 2.2rem; border-radius: .5rem; background: var(--ink); color: #fff; display: grid;
             place-items: center; font-weight: 700; font-size: .95rem; flex: none; text-transform: uppercase; }
.src-name { font-weight: 600; color: var(--ink); line-height: 1.25; }
.src-domain { font-size: .82rem; color: var(--muted); }
.src-rel { margin-left: auto; }
.quote { font-family: 'Newsreader', Georgia, serif; font-size: 1.04rem; line-height: 1.6; color: var(--ink);
         border-left: 3px solid var(--line); padding: .1rem 0 .1rem .9rem; margin: .8rem 0 .7rem; }
.meta { font-size: .8rem; color: var(--faint); margin-top: .45rem; }
.probs { display: flex; gap: .9rem; flex-wrap: wrap; font-size: .8rem; color: var(--muted); margin: .25rem 0 .4rem; }
.probs b { color: var(--ink); font-variant-numeric: tabular-nums; }
.passage { font-size: .92rem; line-height: 1.55; color: var(--ink); margin: .2rem 0 .3rem; }
.empty { border: 1px dashed var(--line); border-radius: .75rem; padding: 1.1rem 1.2rem; color: var(--muted); background: var(--card); }
.footnote { color: var(--faint); font-size: .8rem; line-height: 1.5; border-top: 1px solid var(--line); margin-top: 2.2rem; padding-top: .9rem; }
div[data-testid="stTextArea"] textarea { font-size: 1.02rem; line-height: 1.55; }
div[data-testid="stButton"] button, div[data-testid="stLinkButton"] a { transition: background-color .18s ease, border-color .18s ease; }
@media (max-width: 640px) {
  .block-container { padding-top: 3.4rem; }
  .masthead h1 { font-size: 1.8rem; } .verdict-code { display: none; } .verdict { padding: 1rem 1rem; }
  .stats { gap: .4rem; } .stat { padding: .55rem .6rem; }
  .stat-label { font-size: .64rem; letter-spacing: .03em; } .stat-value { font-size: 1.15rem; }
}
@media (prefers-reduced-motion: reduce) { * { transition: none !important; } }
</style>
"""


def load_yaml(name: str) -> dict:
    with (ROOT / "configs" / name).open(encoding="utf-8") as file:
        return yaml.safe_load(file)


@st.cache_resource(show_spinner=False)
def get_source_verifier():
    """PhoBERT của chế độ kiểm tra nguồn (RT-V4) – dùng chung cho mọi lựa chọn mô hình, luôn làm reranker."""
    from src.source_attribution_factory import build_verifier, load_config

    return build_verifier(load_config())


@st.cache_resource(show_spinner=False)
def get_legacy_verifier():
    """RT-V2 cũ, chấm trên CÙNG các đoạn mà nhánh retrieval kiểm tra nguồn tìm được."""
    from src.source_service import build_legacy_verifier

    return build_legacy_verifier()


@st.cache_resource(show_spinner=False)
def get_source_pipeline(engine: str = "phobert", local_only: bool = False):
    from src.source_service import build_source_pipeline

    options = {"use_web": False} if local_only else {}
    return build_source_pipeline(engine, phobert=get_source_verifier(),
                                 legacy=get_legacy_verifier() if engine == "rt_v2" else None, **options)


@st.cache_resource(show_spinner=False)
def preload_models() -> None:
    """Nạp sẵn mô hình ở luồng nền ngay khi mở app, để lần kiểm tra đầu không phải chờ. Chỉ bật từ chay_app.bat."""
    def load() -> None:
        try:
            get_source_pipeline("phobert", False)
        except Exception:  # lỗi sẽ hiện lại, có thông báo, khi người dùng bấm kiểm tra
            logging.getLogger(__name__).exception("Không nạp sẵn được mô hình")

    threading.Thread(target=load, daemon=True).start()


def web_status(response: dict[str, object]) -> str | None:
    return response.get("retrieval", {}).get("web_status")  # type: ignore[union-attr]


@st.cache_resource(show_spinner=False)
def result_store() -> dict:
    """Kết quả đã kiểm tra, dùng chung mọi phiên. Không dùng st.cache_data vì lượt chạy còn báo tiến trình ra
    giao diện (st.status), mà hàm cache_data không được ghi vào khung tạo bên ngoài nó."""
    return {}


def run_source_once(claim: str, engine: str, local_only: bool) -> dict[str, object]:
    store, key = result_store(), (claim, engine, local_only)
    if key in store:
        return store[key]
    from src.progress import report

    report("Chuẩn bị mô hình (lần đầu cần 20–40 giây)")
    pipeline = get_source_pipeline(engine, local_only)
    response = pipeline.run_json(claim)
    # Web lỗi (kể cả chỉ một phần truy vấn): hiển thị nhưng không lưu, lần sau tra web lại.
    if not (web_status(response) in WEB_FAILURE_MESSAGES or response["retrieval"].get("web_warning")):
        if len(store) >= 500:
            store.pop(next(iter(store)))
        store[key] = response
    return response


def run_source(claim: str, engine: str = "phobert", local_only: bool = False) -> dict[str, object]:
    """Chạy kiểm tra nguồn; web lỗi tạm thời thì tự thử lại một lần, vẫn lỗi thì trả kết quả kèm trạng thái lỗi."""
    response = run_source_once(claim, engine, local_only)
    if web_status(response) in WEB_RETRYABLE_STATUSES:
        from src.progress import report

        report("Web chưa phản hồi, thử lại một lần")
        response = run_source_once(claim, engine, local_only)
    return response


def run_with_progress(claim: str, engine: str, local_only: bool) -> dict[str, object]:
    """Chạy kiểm tra và hiện từng bước đang làm (tìm bài, đọc trang, đối chiếu…) kèm thời gian mỗi bước."""
    from src.progress import reporting

    started = time.perf_counter()
    steps: list[tuple[str, float]] = []
    with st.status("Đang bắt đầu…", expanded=True) as box:
        def close_step(now: float) -> None:
            label, began = steps[-1]
            if now - began >= 0.3:  # bước tức thì (mô hình đã nạp sẵn…) không cần ghi
                box.write(f":material/check_circle: {label} · {now - began:.1f} giây")

        def on_step(label: str) -> None:
            now = time.perf_counter()
            if steps and steps[-1][0] == label:
                return
            if steps:
                close_step(now)
            steps.append((label, now))
            box.update(label=f"{label}…")

        try:
            with reporting(on_step):
                response = run_source(claim, engine, local_only)
        except Exception:
            box.update(label="Không kiểm tra được", state="error", expanded=False)
            raise
        if steps:
            close_step(time.perf_counter())
            box.update(label=f"Đã xong sau {time.perf_counter() - started:.1f} giây", state="complete", expanded=False)
        else:
            box.update(label="Đã kiểm tra câu này trước đó, hiện lại kết quả", state="complete", expanded=False)
    return response


def web_enabled() -> bool:
    try:
        config = load_yaml("source_attribution.yaml")
        return bool(config["web"].get("enabled") and config["web_retrieval"].get("enabled")
                    and os.environ.get("TAVILY_API_KEY"))
    except (OSError, KeyError):
        return False


def web_query_count() -> int:
    try:
        return max(1, int(load_yaml("source_attribution.yaml")["web_retrieval"]["limits"]["requests_per_claim"]))
    except (OSError, KeyError, TypeError, ValueError):
        return 1


def model_name(model_path: str) -> str:
    """"models/rt_v4_augmented/best_model" → "RT-V4"."""
    match = re.search(r"rt_v(\d+)", model_path)
    return f"RT-V{match.group(1)}" if match else Path(model_path).parent.name


def source_count() -> int:
    """Số nguồn được duyệt; hai địa chỉ của cùng một báo (qdnd.vn, www.qdnd.vn) tính là một."""
    allowlist = load_yaml("source_attribution.yaml")["web_retrieval"]["source_policy"]["allowlist"]
    return len({entry["name"] for entry in allowlist})


SOURCE_MODEL = model_name(load_yaml("source_attribution.yaml")["verifier"]["model_path"])
LEGACY_MODEL = model_name(load_yaml("config.yaml")["verification"]["model_path"])
SOURCE_COUNT = source_count()


# ---------- Thành phần hiển thị ----------
def html(markup: str) -> None:
    # Gộp về một dòng: dòng trống/thụt lề trong khối HTML sẽ bị Markdown hiểu thành đoạn văn hoặc code.
    st.markdown(" ".join(line.strip() for line in markup.splitlines() if line.strip()), unsafe_allow_html=True)


def icon(name: str) -> str:
    return (f'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
            f'stroke-linejoin="round" aria-hidden="true">{ICONS[name]}</svg>')


def chip(text: str, tone: str = "", dot: bool = False) -> str:
    return f'<span class="chip {tone}">{"<span class=dot></span>" if dot else ""}{escape(str(text))}</span>'


def format_date(value) -> str:
    if not value:
        return "không rõ"
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).strftime("%d/%m/%Y")
    except ValueError:
        return escape(str(value))


def link_button(label: str, url: object, **options) -> None:
    """Chỉ tạo nút cho liên kết http(s)."""
    if str(url or "").lower().startswith(("https://", "http://")):
        st.link_button(label, str(url), icon=":material/open_in_new:", **options)


def section(eyebrow: str, title: str) -> None:
    html(f'<div class="section-eyebrow">{escape(eyebrow)}</div><div class="section-title">{escape(title)}</div>')


def verdict_card(label: str, title: str, explanation: str, claim: str, stats: list[tuple[str, str, float | None]],
                 footer: str = "") -> None:
    tone, icon_name = VERDICT_STYLE.get(label, ("neutral", "help"))
    stat_html = "".join(
        f'<div class="stat"><div class="stat-label">{escape(name)}</div><div class="stat-value">{escape(value)}</div>'
        + (f'<div class="meter"><span style="width:{max(0.0, min(1.0, fill)) * 100:.0f}%"></span></div>' if fill is not None else "")
        + "</div>"
        for name, value, fill in stats
    )
    html(f"""
<div class="verdict {tone}" role="status">
  <div class="verdict-head">{icon(icon_name)}<span class="verdict-title">{escape(title)}</span>
    <span class="verdict-code">{escape(label)}</span></div>
  <div class="verdict-claim">“{escape(claim)}”</div>
  <p class="verdict-text">{escape(explanation)}</p>
  <div class="stats">{stat_html}</div>
  {footer}
</div>""")


def source_header(name: str, domain: str, right: str = "") -> str:
    initial = escape((domain or name or "?").removeprefix("www.")[:1])
    return (f'<div class="src-head"><div class="src-badge" aria-hidden="true">{initial}</div>'
            f'<div><div class="src-name">{escape(name or domain or "Không rõ nguồn")}</div>'
            f'<div class="src-domain">{escape(domain or "kho cục bộ")}</div></div>'
            f'<div class="src-rel">{right}</div></div>')


def probabilities_line(probabilities: dict | None, llm: bool = False) -> str:
    if not probabilities:
        return ""
    names = {"SUPPORTED": "Xác nhận", "REFUTED": "Mâu thuẫn", "NOT_ENOUGH_INFO": "Chưa đủ"}
    if llm:  # Gemma 4 trả nhãn, không trả xác suất → hiện nhãn, không hiện số 1.00/0.00 gây hiểu nhầm.
        top = max(probabilities, key=lambda k: probabilities[k])
        return f'<div class="probs" aria-label="Nhãn của Gemma 4"><span>Gemma 4 chấm: <b>{names.get(top, top)}</b></span></div>'

    parts = "".join(f"<span>{names.get(k, k)} <b>{v:.2f}</b></span>" for k, v in probabilities.items())
    return f'<div class="probs" aria-label="Xác suất của verifier">{parts}</div>'


def passage_card(item: dict, key: str, llm: bool = False) -> None:
    with st.container(border=True):
        relevance = chip(f"Liên quan {item['relevance']:.2f}", "accent")
        html(source_header(str(item["source"]), str(item.get("domain") or ""), relevance))
        html(f'<div class="quote">{escape(str(item["content"]))}</div>')
        facets = ([chip(f"Khớp: {d}", "found", True) for d in item["matched_details"]]
                  + [chip(f"Lệch: {d}", "conflict", True) for d in item["conflicting_details"]]
                  + [chip(f"Không nhắc tới: {d}", "muted", True) for d in item["missing_details"]])
        if facets:
            html(f'<div class="chips">{"".join(facets)}</div>')
        html(probabilities_line(item.get("verifier_probabilities"), llm))
        html(f'<div class="meta">Xuất bản: {format_date(item.get("published_at"))} · '
             f'Truy xuất: {format_date(item.get("retrieved_at")) if item.get("retrieved_at") else "kho cục bộ"}</div>')
        link_button("Mở bài gốc", item["url"], key=f"{key}-{item['passage_id']}")


def show_source_result(claim: str, response: dict, seconds: float, engine: str = "phobert") -> None:
    llm = engine == "gemma"
    view = summarize(claim, response, web_query_count())
    for kind, text in view["notices"]:
        (st.warning if kind == "warning" else st.info)(
            text, icon=":material/wifi_off:" if kind == "warning" else ":material/schedule:")
    sources, opposing = view["sources"], view["opposing"]
    assessed = response["retrieval"]["assessed"]
    domains = "".join(chip(domain, "accent") for domain in sources)
    hint = NEXT_STEP.get(view["label"], "")
    hint_html = f'<p class="verdict-text" style="margin-top:.8rem"><b>Nên làm gì tiếp?</b> {escape(hint)}</p>' if hint else ""
    score_name, score = view["score"]
    verdict_card(
        view["label"], view["title"], view["explanation"], claim,
        [(score_name, f"{score:.2f}", score),
         ("Nguồn độc lập", str(len(sources)), None),
         ("Đoạn đã đối chiếu", str(len(assessed)), None)],
        footer=f'<div class="chips" style="margin-top:.8rem">{domains}</div>{hint_html}' if domains else hint_html,
    )
    st.caption(f"Xử lý trong {seconds:.1f} giây, chấm bằng {ENGINE_NAMES.get(engine, engine)}. Điểm khớp đo mức độ đoạn trích khớp phát biểu, "
               "không phải xác suất phát biểu đúng; hãy mở nguồn để đọc đối chiếu.")

    section("Bằng chứng", "Nguồn được dùng để kết luận")
    if not response["citations"]:
        html('<div class="empty">Không có đoạn nào đủ khớp để làm nguồn cho phát biểu này. '
             'Có thể thông tin chưa được báo chí chính thống đăng, hoặc phát biểu đã bị diễn đạt sai lệch.</div>')
    for index, item in enumerate(response["citations"]):
        passage_card(item, f"cite-{index}", llm)
    if opposing:
        section("Phía ngược lại", "Đoạn mâu thuẫn với phát biểu")
        for index, item in enumerate(opposing[:2]):
            passage_card(item, f"oppose-{index}", llm)

    section("Chi tiết", "Quá trình tìm kiếm")
    with st.expander(f"Tìm được {response['retrieval']['retrieved_count']} đoạn, "
                     f"đã đối chiếu {len(assessed)} đoạn", icon=":material/manage_search:"):
        for index, item in enumerate(assessed):
            tone = STATUS_TONE.get(item["status"], "muted")
            head = chip(STATUS_TEXT.get(item["status"], item["status"]), tone, True)
            html(source_header(str(item["source"]), str(item.get("domain") or ""),
                               head + " " + chip(f"Liên quan {item['relevance']:.2f}")))
            html(probabilities_line(item.get("verifier_probabilities"), llm))
            html(f'<div class="passage">{escape(str(item["content"]))}</div>')
            link_button("Mở URL nguồn", item["url"], type="tertiary", key=f"url-{index}-{item['passage_id']}")
            if index < len(assessed) - 1:
                st.divider()
    with st.expander("Câu đã dùng để tìm kiếm", icon=":material/search:"):
        for query in view["queries"]:
            st.code(query, language=None, wrap_lines=True)


def clear_claim() -> None:
    st.session_state["claim"] = ""
    st.session_state.pop("result", None)
    st.query_params.clear()


def use_example() -> None:
    choice = st.session_state.get("example")
    if choice:
        st.session_state["claim"] = EXAMPLES[choice]
        st.session_state["example"] = None


# ---------- Trang ----------
st.set_page_config(page_title="Kiểm tra nguồn tin tiếng Việt", page_icon=":material/fact_check:", layout="centered")
html(CSS)

with st.sidebar:
    st.markdown("### Cách đọc kết quả")
    html(f"""
<div class="chips" style="flex-direction:column;align-items:flex-start;gap:.55rem">
  {chip("Có nguồn xác nhận", "found", True)}
  <span class="meta" style="margin:0">Có đoạn từ nguồn chính thống nói cùng nội dung, khớp số liệu và ngày tháng.</span>
  {chip("Có nguồn nhưng lệch chi tiết", "conflict", True)}
  <span class="meta" style="margin:0">Nguồn nói về cùng sự việc nhưng khác con số, ngày tháng, hoặc nói ngược lại.</span>
  {chip("Không tìm thấy nguồn", "none", True)}
  <span class="meta" style="margin:0">Không có đoạn nào đủ liên quan và được xác nhận. Không có nghĩa là chắc chắn sai.</span>
</div>""")
    st.markdown("### Nguồn tra cứu")
    st.caption("Kho ViFactCheck (1.041 bài báo) và, khi có `TAVILY_API_KEY`, web giới hạn trong "
               f"{SOURCE_COUNT} nguồn: cơ quan nhà nước, TTXVN, báo chí chính thống, tingia.gov.vn.")
    st.markdown("### Mô hình")
    st.caption(f"Mặc định dùng PhoBERT {SOURCE_MODEL}, chạy trên máy này. Có thể đổi sang {LEGACY_MODEL} (model cũ) hoặc "
               "Gemma 4 trong mục Tùy chọn; cách tìm nguồn và luật kết luận không đổi.")

html("""
<header class="masthead">
  <div class="kicker">Kiểm tra nguồn tin tiếng Việt</div>
  <h1>Phát biểu này có nguồn thật không?</h1>
  <p class="lede">Nhập một phát biểu. Hệ thống tìm trong báo chí chính thống và cơ quan nhà nước, đối chiếu từng đoạn
  bằng mô hình đã chọn, rồi cho biết có nguồn nói cùng nội dung hay không, kèm đoạn trích và đường dẫn để bạn tự kiểm tra.</p>
</header>""")

ENGINE_NAMES = {"phobert": f"PhoBERT {SOURCE_MODEL}", "rt_v2": f"{LEGACY_MODEL} (model cũ)",
                "gemma": "Gemma 4 (Gemini API)"}
if os.environ.get("VFC_PRELOAD") == "1":
    preload_models()

# Liên kết chia sẻ được: ?q=<phát biểu> tự điền và tự kiểm tra một lần mỗi phiên.
auto_run = False
if st.query_params.get("q") and not st.session_state.get("_deeplink_done"):
    st.session_state["claim"] = st.query_params["q"][:2000]
    st.session_state["_deeplink_done"] = True
    auto_run = True

st.pills("Thử nhanh", list(EXAMPLES), key="example", on_change=use_example)
claim = st.text_area("Phát biểu cần kiểm tra", key="claim", height=110, max_chars=2000,
                     placeholder="Ví dụ: Từ ngày 1/7/2025, cả nước còn 34 tỉnh, thành phố.",
                     help="Mỗi lần nên nhập một ý, ghi rõ tên, con số và ngày tháng.")
check_column, clear_column = st.columns([4, 1])
submitted = check_column.button("Kiểm tra nguồn", type="primary", icon=":material/search:", width="stretch") or auto_run
clear_column.button("Xóa", icon=":material/close:", width="stretch", on_click=clear_claim)

with st.expander("Tùy chọn", icon=":material/tune:"):
    local_only = st.toggle("Chỉ tra kho trên máy", key="local_only", disabled=not web_enabled(),
                           help="Không tìm trên web nên không tốn lượt Tavily, nhưng tin mới sẽ thường báo không tìm thấy nguồn.")
    engine = st.segmented_control("Mô hình chấm", list(ENGINE_NAMES), format_func=ENGINE_NAMES.get,
                                  default="phobert", required=True, key="engine",
                                  help="Nên giữ mặc định. Gemma 4 chậm hơn và gửi phát biểu cùng các đoạn báo tới Google.")
if engine == "gemma" and not gemma_available():
    st.warning("Chưa có `GEMINI_API_KEY` trong `.env` nên chưa dùng được Gemma 4.", icon=":material/key_off:")
searches_web = web_enabled() and not local_only
html(f'<div class="chips">{chip(f"Tìm trên web: {SOURCE_COUNT} nguồn chính thống", "found", True) if searches_web else chip("Chỉ tra kho trên máy" + ("" if web_enabled() else " (chưa có TAVILY_API_KEY)"), "muted", True)}'
     f'{chip("Chấm bằng " + ENGINE_NAMES[engine])}</div>')

if submitted:
    text = (claim or "").strip()
    if len(text) < 10:
        st.warning("Hãy nhập một phát biểu đầy đủ (ít nhất 10 ký tự) trước khi kiểm tra.", icon=":material/edit_note:")
    else:
        try:
            started = time.perf_counter()
            response = run_with_progress(text, engine, local_only)
            st.session_state["result"] = {"engine": engine, "local_only": local_only, "claim": text, "response": response,
                                          "seconds": time.perf_counter() - started}
            st.query_params["q"] = text
            # URL ?q= do app tự ghi (để chia sẻ link) – đánh dấu đã xử lý, nếu không lần bấm sau
            # khối deep-link sẽ ghi đè phát biểu mới bằng phát biểu cũ trong URL.
            st.session_state["_deeplink_done"] = True
        except (RuntimeError, ValueError) as error:
            st.session_state.pop("result", None)
            st.error(f"Không kiểm tra được: {error}", icon=":material/error:")

result = st.session_state.get("result")
if result and (result.get("engine"), result.get("local_only")) == (engine, local_only):
    show_source_result(result["claim"], result["response"], result["seconds"], engine)

html('<div class="footnote">Kết quả chỉ để tham khảo, không thay thế việc đọc nguồn gốc. "Không tìm thấy nguồn" nghĩa là '
     'hệ thống không tìm được nguồn trong phạm vi tra cứu, không chứng minh phát biểu là sai.</div>')
