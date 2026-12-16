# Vietnamese Fact-Checking

**Hệ thống kiểm tra nguồn cho phát biểu tiếng Việt.**

Nhập một phát biểu, hệ thống tìm trong kho bài báo và trên web (chỉ các nguồn chính thống đã duyệt), đối chiếu từng đoạn rồi trả về một trong ba kết quả, kèm đoạn trích và đường dẫn tới bài gốc:

| Kết quả | Ý nghĩa |
|---|---|
| `SOURCE_FOUND` | Có nguồn nói cùng nội dung, khớp số liệu và ngày tháng |
| `SOURCE_CONFLICT` | Có nguồn nói về cùng sự việc nhưng lệch chi tiết hoặc nói ngược lại |
| `NO_SOURCE` | Không tìm thấy nguồn trong phạm vi tra cứu; **không** có nghĩa phát biểu là sai |

```mermaid
flowchart LR
    A[Phát biểu] --> B[Tìm kiếm<br/>kho local + web + RSS]
    B --> C[Chấm độ liên quan<br/>PhoBERT RT-V4 + trùng từ]
    C --> D[Đối chiếu từng đoạn<br/>RT-V4, RT-V2 hoặc Gemma 4]
    D --> E[So số, ngày, tên riêng<br/>và luật quyết định]
    E --> F[Kết quả<br/>kèm trích dẫn]
```

Repo có hai hệ thống:

- **Kiểm tra nguồn** (sản phẩm chính): mô tả ở trên, dùng verifier PhoBERT RT-V4.
- **Bản nền RT-V2**: phân loại `SUPPORTED` / `REFUTED` / `NOT_ENOUGH_INFO`, dùng để đo trên ViFactCheck và so sánh.

## Kết quả

### Kiểm tra nguồn

Đo trên 300 phát biểu thời sự do nhóm gán nhãn, hai hệ thống đọc cùng một bản ghi kết quả web:

| Chỉ số | Bản nền RT-V2 | Kiểm tra nguồn RT-V4 |
|---|---:|---:|
| Accuracy | 57,0% | **85,7%** (KTC 95%: 81,3–89,3) |
| Macro-F1 | 56,8% | **84,3%** (KTC 95%: 79,6–88,3) |
| Tin thật được xác nhận | 41,9% | **86,9%** |
| Tin sai bị xác nhận nhầm | **3/140** | 8/140 |

Tập 300 đã được dùng để xem lỗi và chọn cấu hình, nên đây là kết quả trên tập phát triển, **không phải ước lượng độc lập**. Phép đo chưa gồm phần đọc RSS. Số của cột phải đo với RT-V4; Gemma 4 chưa được đo trong hệ thống này.

### Bản nền trên ViFactCheck

Tập test 1.076 phát biểu, hệ thống tự tìm bằng chứng:

| Cấu hình | Macro-F1 |
|---|---:|
| Baseline (BM25 → E2) | 59,5% |
| E2 + rerank theo metadata | 69,9% |
| **Cấu hình cuối** (RT-V2 + ensemble + luật cặp-tối-thiểu) | **72,3%** |

Tập test đã được dùng cho các cấu hình trước, nên các số này chủ yếu để so sánh tương đối.

### Giới hạn đã biết

- Con số có trong bài nhưng thuộc về đối tượng khác vẫn có thể được xác nhận nhầm. Ví dụ, đổi chỗ "450 gian hàng" và "600 đơn vị".
- Phát biểu đảo vai (ai thắng ai) đôi khi bị xác nhận nhầm.
- Không có key web thì hệ thống chỉ tra kho local (1.041 bài báo), nên tin mới thường ra `NO_SOURCE`.
- Kết quả chỉ để tham khảo; hãy mở bài gốc để đối chiếu.

## Cài đặt

Cần có:

- Python 3.12 hoặc 3.13
- Java (cho VnCoreNLP)
- [Git LFS](https://git-lfs.com) (model được lưu bằng LFS)

GPU không bắt buộc, nhưng giúp chạy nhanh hơn.

Các checkpoint nặng nhiều GB, nên chỉ tải những model cần để chạy app:

```powershell
git lfs install
$env:GIT_LFS_SKIP_SMUDGE = "1"
git clone https://github.com/ducvinh101101/Vietnamese_Fact_Checking.git
cd Vietnamese_Fact_Checking
git lfs pull --include="models/rt_v4_augmented/**,models/rt_v2_balanced/**,models/vncorenlp/**"
Remove-Item Env:GIT_LFS_SKIP_SMUDGE

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Key API (không bắt buộc)

Sao chép `.env.example` thành `.env` rồi điền key. File `.env` không được commit.

| Biến | Dùng để | Thiếu key thì sao |
|---|---|---|
| `TAVILY_API_KEY` | Tìm kiếm trên web, khoảng 2 credit mỗi phát biểu | Chỉ tra kho local |
| `GEMINI_API_KEY` | Chấm bằng Gemma 4 qua Gemini API | Không chọn được Gemma 4; PhoBERT vẫn chạy |

Khi chọn Gemma 4, phát biểu và các đoạn báo tìm được sẽ được gửi tới Google.

### Kiểm tra sau khi cài

```powershell
python scripts/kiem_tra_he_thong.py     # model, Java và vài ca mẫu (chỉ kho local)
python scripts/kiem_tra_gemini.py       # kết nối Gemma 4, cần GEMINI_API_KEY
```

Ở script đầu, RT-V2 sai một ca phủ định là điều đã biết; RT-V4 phải đúng cả 4 ca.

## Sử dụng

### Giao diện

**Cách nhanh nhất trên Windows:** sau khi cài đặt, bấm đúp `chay_app.bat`. File này kiểm tra thư viện, model và Java, mở trình duyệt và nạp sẵn mô hình. Giữ cửa sổ đen mở trong lúc dùng; đóng cửa sổ để tắt. App chỉ truy cập được từ máy đang chạy.

Trong app, mục **Tùy chọn → Chỉ tra kho trên máy** tắt tìm kiếm web để không tốn credit Tavily.

Hoặc chạy bằng lệnh:

| Lệnh | Giao diện | Địa chỉ |
|---|---|---|
| `python -m streamlit run app.py` | **Kiểm tra nguồn** (Streamlit, nên dùng) | http://localhost:8501 |
| `python app_gradio_nguon.py` | Kiểm tra nguồn (Gradio) | http://127.0.0.1:7860 |
| `python app_gradio.py` | Bản nền RT-V2 (Gradio) | http://127.0.0.1:7860 |

Hai giao diện Gradio dùng chung cổng mặc định; muốn mở cùng lúc thì thêm `--port 7861` cho một bên.

Giao diện kiểm tra nguồn cho chọn mô hình chấm. Cả ba dùng chung bước tìm kiếm và luật quyết định:

| Mô hình | Đặc điểm |
|---|---|
| **PhoBERT RT-V4** (mặc định) | Chạy trên máy, đã đo trên tập 300 |
| PhoBERT RT-V2 | Model cũ, để so sánh |
| Gemma 4 | Chạy qua Gemini API, chậm hơn nhiều (có thể hơn 1 phút mỗi câu) và đôi khi lỗi 503 khi Google quá tải |

### Dòng lệnh (bản nền)

```powershell
python scripts/run_web_fact_check.py --claim "..." --local-only   # chỉ kho local
python scripts/run_web_fact_check.py --claim "..."                # thêm web, cần TAVILY_API_KEY
python scripts/run_demo_cases.py                                  # các ca demo có kỳ vọng
```

### Kiểm thử và đánh giá

```powershell
python -m pytest -q                                        # không cần GPU hay key
python scripts/ablate_source_attribution.py --vifactcheck  # ablation trên 1.252 ca dev, chỉ kho local
python scripts/compare_final_vs_baselines.py               # so sánh các cấu hình bản nền
```

Đánh giá trên 300 phát biểu cần bản ghi kết quả web. Bản ghi chứa nội dung bài báo nên không nằm trong repo; nhóm cung cấp khi được yêu cầu. Cách chạy có trong [ghi chú lỗi và cải tiến](docs/GHI_CHU_LOI_VA_CAI_TIEN.md).

## Cấu trúc thư mục

```text
├── app.py                  Giao diện Streamlit: kiểm tra nguồn
├── app_gradio_nguon.py     Giao diện Gradio: kiểm tra nguồn
├── app_gradio.py           Giao diện Gradio: bản nền RT-V2
├── src/                    Pipeline và các thành phần NLP
├── scripts/                Công cụ chạy, đánh giá, dựng dữ liệu
├── configs/                source_attribution.yaml (kiểm tra nguồn), config.yaml (bản nền)
├── data/                   Dữ liệu gốc, đã xử lý, kho bằng chứng
├── models/                 Checkpoint PhoBERT và VnCoreNLP (Git LFS)
├── tests/                  Kiểm thử tự động
├── docs/                   Báo cáo, hướng dẫn, ghi chú
└── outputs/                Số đo và kết quả đánh giá
```

Các tệp chính của hệ thống kiểm tra nguồn:

| Tệp | Vai trò |
|---|---|
| `src/source_attribution.py` | Pipeline và luật quyết định |
| `src/source_attribution_factory.py` | Dựng pipeline từ cấu hình |
| `src/source_service.py`, `src/source_view.py` | Phần dùng chung của hai giao diện |
| `src/llm_source_verifier.py` | Chấm bằng Gemma 4 |
| `src/web_retriever.py`, `src/news_feeds.py` | Tìm web theo danh sách nguồn, đọc RSS |

Bản nền được dựng tại `src/system_builder.py`, dùng chung cho `app_gradio.py` và dòng lệnh.

## Dữ liệu

Dữ liệu lấy từ [ViFactCheck](https://arxiv.org/abs/2412.15308): bản gốc ở `data/raw/`, đã xử lý ở `data/processed/`, kho bằng chứng ở `data/evidence/`. Dựng lại kho bằng chứng bằng:

```powershell
python scripts/build_vifactcheck_evidence.py
```

## Tài liệu

- Báo cáo bài tập lớn: [docx](docs/Bao_Cao_XLNNTN_Nhom2_N05_chinh_sua.docx) · [pdf](docs/Bao_Cao_XLNNTN_Nhom2_N05_chinh_sua.pdf)
- Slide: [pptx](docs/SLIDE_BAO_CAO_DE_TAI.pptx) · [pdf](docs/SLIDE_BAO_CAO_DE_TAI.pdf)
- [Hệ thống kiểm tra nguồn](docs/SOURCE_ATTRIBUTION.md): thiết kế, huấn luyện, giới hạn
- [Ghi chú lỗi và cải tiến](docs/GHI_CHU_LOI_VA_CAI_TIEN.md)
- [Kết quả và giới hạn của bản nền](docs/BAO_CAO_KET_QUA_GIOI_HAN.md)
- [So sánh PhoBERT và Gemma 4](docs/BAO_CAO_SO_SANH_PHOBERT_GEMMA4.docx) · [cách chạy](docs/HUONG_DAN_GEMINI_COMPARISON.md)
- [Tái lập kết quả](docs/REPRODUCIBILITY_BASELINE.md)

## Nhóm thực hiện

Bài tập lớn môn **Xử lý ngôn ngữ tự nhiên**, lớp N05, Khoa Công nghệ thông tin, Trường Đại học Giao thông Vận tải. Giảng viên hướng dẫn: **Nguyễn Quang Trung**.

| Thành viên | MSSV | Phụ trách |
|---|---|---|
| Mai Đức Vinh | 221231051 | Dữ liệu, mô hình, đánh giá |
| Trịnh Mạnh Quang | 221230965 | Truy xuất, pipeline, giao diện |

Mô hình ngôn ngữ: [PhoBERT](https://aclanthology.org/2020.findings-emnlp.92). Tách từ: [VnCoreNLP](https://aclanthology.org/N18-5012). Danh sách tham khảo đầy đủ nằm trong báo cáo.
