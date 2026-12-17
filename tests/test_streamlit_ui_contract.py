from pathlib import Path


def test_streamlit_ui_exposes_cached_branches_and_source_links():
    app = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
    assert "@st.cache_resource" in app
    assert "def result_store" in app  # kết quả đã kiểm tra được lưu lại (thay cho st.cache_data, xem app.py)
    assert "st.status" in app  # hiện từng bước đang xử lý
    assert "Nguồn được dùng để kết luận" in app
    assert "Quá trình tìm kiếm" in app
    assert "st.link_button" in app
    assert "Kết quả chỉ để tham khảo" in app


def test_baseline_gradio_ui_keeps_disclaimer_and_fallback_notice():
    """app.py nay là giao diện kiểm tra nguồn; cảnh báo của bản nền RT-V2 nằm ở app_gradio.py."""
    app = (Path(__file__).resolve().parents[1] / "app_gradio.py").read_text(encoding="utf-8")
    assert "chưa xác nhận 80% ngoài thực tế" in app
    assert "demo rule-based" in app
