# Ghi chú lỗi còn lại và hướng cải thiện (cập nhật 15/12/2026)

> Ghi chú để làm tiếp. Số liệu mới nhất: `outputs/metrics/source_attribution_realworld_1215.json` (300 claim, phát lại
> bản ghi web 26/11). Mục 2–3 đã cũ một phần; lỗi còn mở xem mục 1e. Bối cảnh:
> [SOURCE_ATTRIBUTION.md](SOURCE_ATTRIBUTION.md) §5.4, [NHAT_KY_THAY_DOI_KIEM_TRA_NGUON.md](NHAT_KY_THAY_DOI_KIEM_TRA_NGUON.md).

## 0. Trạng thái hiện tại

| Mục | Trạng thái |
|---|---|
| Commit `113a9c7` → `9bdcae7` (7 commit) | Đã push lên `feature/source-attribution-retrieval` |
| Dev ViFactCheck (1.252 claim) | RT-V4: **84,29%** (RT-V3 83,64%, trước nữa 83,08%); báo nhầm "có nguồn" 5,06% (RT-V3 4,91%) |
| Verifier | **RT-V4** `models/rt_v4_augmented` (mục 1b); ngưỡng relevance 0,7 → 0,75 (dò trên dev) |
| Ngưỡng riêng cho web | `decision.web_thresholds` relevance 0,55 / support 0,6 – dò trên tập dev thực tế (mục 1c) |
| Tập dev thực tế (dùng để chỉnh) | `PHIEU_DEV_THUC_TE.xlsx` 70 claim: **94,3%**, báo nhầm 0/30 (mục 1e) |
| Tập thực tế 300 claim (không dùng để chọn cấu hình) | **85,7%** (26/11: 84,0%); tìm được nguồn cho tin thật **86,9%**; báo nhầm "có nguồn" **8/140** (5,7%; 26/11: 5/140) |
| Tập test ViFactCheck | 83,3% (chạy một lần, cấu hình cũ) – **chưa đo lại** với cấu hình mới |
| Credit Tavily (key mới từ 26/11, gói Researcher 1.000/tháng) | **743/900** (hạn mức tự đặt) – còn **157 cho demo** (~2 credit/claim) |
| Bản ghi web (không commit) | `.cache/realworld_web_snapshot_v2.jsonl`, `.cache/realdev_web_snapshot_v2.jsonl` – tìm kiếm mới; chấm lại bằng `--replay`, 0 credit |
| Pull Request vào `main` | Chưa – đợi thầy/nhóm xem |

**Quy tắc:** tập thực tế 300 claim chỉ dùng để **chẩn đoán** (soi lỗi), không dò ngưỡng / chọn cấu hình. Mọi thay
đổi đã làm đều được chọn theo **dev**; số trên tập thực tế chỉ để báo cáo.

---

## 1. Đã xử lý (21/11)

| Lỗi | Nguyên nhân thật | Cách sửa |
|---|---|---|
| Đổi key Tavily vẫn bị chặn | Sổ đếm lượt dùng chung mọi key | Đếm riêng theo dấu vân tay sha256 của key |
| moh.gov.vn không tải được | Máy chủ dùng khóa DH quá yếu (**không phải** thiếu chứng chỉ trung gian) | Không đề nghị cipher DHE (như Chrome) |
| www.sggp.org.vn không tải được | Kho CA Windows của Python thiếu root GlobalSign R6 | Nạp thêm root của `certifi` |
| Chạy chậm | Tự giới hạn 10 request/phút | 60/phút (key dev Tavily cho 100) |
| `test_w3_07` lỗi hash | `core.autocrlf` đổi LF → CRLF | `.gitattributes`: `*.jsonl` và file policy luôn LF |
| rw045 lỗi web | Không tái hiện ở lần chạy mới (0/300 lỗi web) | Nay lỗi được ghi vào `last_errors` |
| Facet "hơn/gần/khoảng" báo lệch giả | So số chính xác | Số gần đúng trong khoảng hợp lý là khớp (cả facet lẫn điểm lexical) |
| Facet so tháng "11" với năm "2026" | Coi mọi ngày 1 phần là cùng loại | So theo loại (số phần + có năm hay không) |
| Facet: đoạn có số bất kỳ → số của claim "lệch" | Quá gắt | Chỉ số trong đoạn **không khớp số nào** của claim mới là căn cứ |
| "1km", "50.000m²" không được trích | Regex đòi số không dính chữ | Cho phép đơn vị dính phía sau |
| "8-10%" bị đọc thành ngày 08/10 | Regex ngày | Không bắt khoảng phần trăm; chỉ bỏ vùng ngày hợp lệ |
| Truy vấn web dùng `162400000000000`, `01/01/2028` | Dùng dạng chuẩn hóa | Dùng số/ngày như claim viết (**chưa đo trên web thật**) |
| Xác nhận dù đoạn không nhắc số của claim | Chỉ dựa vào verifier | `decision.require_claim_numbers` (gom số theo bài) |

## 1b. Verifier RT-V4 (21/11, tối)

**Chẩn đoán** (34 tin thật bị verifier đánh REFUTED trên tập 300 claim): phần lớn là đoạn của sự việc **khác**
(verifier đúng); ca sai thật là **cùng thông tin, khác cách viết** – rw020 "1-3-2027" ↔ "1.3.2027" (REFUTED 0,99),
rw070 "2 năm" ↔ "hai năm", rw017 "21/11" ↔ "21.11". ViFactCheck chép nguyên định dạng nên RT-V3 chưa thấy.

**Dữ liệu** `scripts/build_verifier_augmented_data.py` → `data/processed/verifier_windows_v4`: train RT-V3 (6.103)
+ 1.256 mẫu chỉ đổi claim – giữ nhãn (đổi định dạng ngày, "2" ↔ "hai", "700.000" → "700 nghìn", "430,5" → "hơn 430")
và tương phản (đổi định dạng **và** giá trị → REFUTED). Không đọc dev/test/tập thực tế. Train từ RT-V3, 2 epoch,
chọn checkpoint trên dev **gốc**.

| | RT-V3 | RT-V4 |
|---|---:|---:|
| Dev cặp gốc, macro-F1 | 81,0% | **81,7%** |
| Dev đổi định dạng, macro-F1 (chỉ đo) | 72,6% | **79,6%** |
| – ngày đổi định dạng / "hai năm" / "700 nghìn" | 67,9 / 86,1 / 33,3% | 76,2 / 88,9 / 41,7% |
| Dev ViFactCheck end-to-end, TB 5 nhóm (ngưỡng dò trên dev) | 83,64% | **84,29%** |
| – nhóm A (có nguồn) / báo nhầm "có nguồn" | 76,7% / 4,91% | **80,0%** / 5,06% |
| Tập thực tế 300 claim, phát lại (chỉ báo cáo) | 51,0% | 51,3% |
| – tin thật recent_real / paraphrase / perturbed | 31 / 25 / 52,9% | 35 / 30 / 44,3% |

* "Số gần đúng" (`hơn 430`) vẫn 0/4 trên dev đổi định dạng – chỉ 31 mẫu train; cần thêm mẫu.
* Nhóm perturbed giảm vì **ngưỡng relevance 0,75**: đoạn web của các claim này ở 0,70–0,74 (verifier không đổi
  quyết định). Đúng vấn đề "ngưỡng riêng cho web" ở mục 3 bước 4 – dò trên tập dev thực tế, không trên 300 claim.
* Quay lại RT-V3: `verifier.model_path: models/rt_v3_windows/best_model`, `relevance: 0.7`.

```powershell
.venv\Scripts\python.exe scripts\build_verifier_augmented_data.py
.venv\Scripts\python.exe kaggle\finetune_phobert_retrieval_v1.py --data-dir <abs>\data\processed\verifier_windows_v4 `
  --model-dir <abs>\models\rt_v3_windows\best_model --output-dir <abs>\models\rt_v4_augmented `
  --vncorenlp-dir <abs>\models\vncorenlp --experiment RT-V4 --epochs 2      # ~5 phút trên RTX 5060
.venv\Scripts\python.exe scripts\evaluate_source_attribution.py --limit 1500 --verifier --sweep `
  --save-assessments outputs\assessments\dev1500_rtv4.pkl
```

## 1c. Ngưỡng riêng cho web (22/11)

Tập dev thực tế `PHIEU_DEV_THUC_TE.xlsx`: 70 claim (25 recent_real, 15 paraphrase, 15 perturbed, 15 fabricated),
0 bài trùng V1, người biên soạn tự rà lại 24 claim. Web thật 1 lần: 70/70 `ok`, 144 credit (key hiện tại 758/900).
Dò lưới `--replay --sweep` (relevance 0,45–0,70 × support 0,60–0,80), chọn TB nhóm cao nhất với báo nhầm ≤ 5%.
Đoạn kho cục bộ giữ ngưỡng cũ → ViFactCheck không đổi.

| | Web dùng ngưỡng chung 0,75/0,8 | Web 0,55/0,6 |
|---|---:|---:|
| Dev thực tế 70 claim, TB nhóm | 46,7% | **63,7%** |
| 300 claim (không dùng để chọn), độ chính xác | 51,3% | **60,7%** |
| – recent_real / paraphrase / perturbed / fabricated | 35 / 30 / 44,3 / 100% | 42 / 41,7 / 85,7 / **78,6%** |
| – báo nhầm "có nguồn" | 1/140 | **4/140** |

**Còn mở:** 3 tin bịa được "xác nhận" bằng đoạn liên quan lỏng (relevance 0,56–0,64, verifier SUPPORTED 0,71–0,96,
vd. "nghỉ hè 6 tháng" ↔ "nghỉ hè tối đa 6 tuần"); 12 tin bịa ra SOURCE_CONFLICT. Dev chỉ có 15 tin bịa nên không
thấy. **Không chỉnh lại theo 300 claim** – thêm ~30 tin bịa vào tập dev (~60 credit, `--skip-recorded`) rồi dò trên dev
quy tắc kiểu "relevance < 0,7 thì cần support cao hơn".

```powershell
.venv\Scripts\python.exe scripts\evaluate_source_attribution_realworld.py data\evaluation\PHIEU_DEV_THUC_TE.xlsx --replay .cache\realdev_web_snapshot.jsonl --sweep --output outputs\metrics\source_attribution_realdev_replay.json
```

---

## 1d. Tóm tắt cả bài + tìm kiếm mới (26/11)

Chẩn đoán trên tập dev thực tế: (a) claim gộp nhiều câu của **cùng bài**, cửa sổ nào cũng thiếu một phần → verifier
"thiếu"/"mâu thuẫn"; (b) Tavily trả **bài cũ cùng chủ đề** (Bitcoin giảm đợt khác, vụ ngộ độc năm 2025…).

| Thay đổi | Credit | Ghi chú |
|---|---:|---|
| `src/article_digest.py`: với 3 bài liên quan nhất, ghép câu khớp từng ý của claim (≤ 4 câu) thành 1 đoạn, chấm như đoạn thường | 0 | `decision.article_digest`, **chỉ cho web** (ViFactCheck: "all" làm 84,29% → 83,69%) |
| `scripts/reread_web_snapshot.py`: đọc lại trang từ URL đã lưu, giữ cả bài | 0 | Không gọi Tavily; đọc 10 trang thay vì 6 |
| Sửa `IncompleteRead` (máy chủ ngắt giữa chừng làm mất CẢ kết quả web của claim) | 0 | `src/web_retriever.py` |
| Tìm kiếm: `max_results` 20, truy vấn từ khóa lọc `time_range: month` | 2/claim như cũ | Tavily trả bài gốc: 21/26 → 25/26 claim dev |
| RT-V5 (thêm mẫu NEI "claim có chi tiết bài không có") | 0 | **Không dùng** – không hơn RT-V4 (dev 70: 83,0% vs 84,7%) |

| | Trước (25/11) | Sau |
|---|---:|---:|
| Dev thực tế 70 claim (chỉnh trên tập này) | 63,7% TB nhóm | **92,7%** TB nhóm, 91,4% đúng, báo nhầm 0/30 |
| **300 claim (kiểm tra độc lập)** | 60,7% | **84,0%** đúng, TB nhóm 84,3% |
| – tin thật / viết lại / sửa chi tiết / tin bịa | 42 / 41,7 / 85,7 / 78,6% | **81 / 83,3 / 91,4 / 81,4%** |
| – tìm được nguồn cho tin thật · trích đúng bài gốc | 41,9% · 53,7% | **81,9% · 67,9%** |
| – báo nhầm "có nguồn" | 4/140 | 5/140 |
| ViFactCheck dev 1.252 (kho cục bộ) | 84,29% | 84,29% (không đổi) |

**Còn mở:** 27 tin thật ra "mâu thuẫn" (bài khác cùng chủ đề lấn bài gốc), 12 tin bịa ra "mâu thuẫn" thay vì "không có
nguồn", 5 báo nhầm (rw112, rw148, rw232, rw251, rw257). Lần web thật: 743 credit cho 370 claim (dừng/chạy tiếp được
bằng `--skip-recorded`).

```powershell
.venv\Scripts\python.exe scripts\evaluate_source_attribution_realworld.py data\evaluation\PHIEU_GAN_NHAN_NGUON_V1.xlsx --replay .cache\realworld_web_snapshot_v2.jsonl --output outputs\metrics\source_attribution_realworld_final.json
```

---

## 1e. Chuẩn hóa ngày cho verifier + chọn bài để tóm tắt (15/12)

Không gọi Tavily; mọi số web là phát lại bản ghi 26/11.

**Dò lại ngưỡng web** (có tóm tắt cả bài, dev 70 claim): kết quả phẳng – relevance 0,45–0,60 × support 0,60–0,70 đều
91,4%, báo nhầm 0/30. Giữ 0,55 / 0,6.

**Chẩn đoán lỗi "tin thật ra mâu thuẫn":**

| Nguyên nhân | Sửa |
|---|---|
| Verifier lật kết luận chỉ vì cách viết ngày: "1-7-2027" ↔ "1/7/2027", "21.11" ↔ "21/11" (P(SUPPORTED) 0,04 → 0,99 khi viết giống nhau) | `src/verifier_text.py`, `verifier.normalize_dates`: đưa ngày về một cách viết ở đầu vào verifier; đoạn trích giữ nguyên văn |
| Bài gốc đã tải về nhưng không được tóm tắt: 3 bài để tóm tắt chọn theo điểm từng đoạn, còn bài gốc rải chi tiết ra nhiều câu (dv006, dv010, dv046, dv049) | `article_digest.select_by: digest`: tóm tắt mọi bài ứng viên, giữ 3 bản khớp claim nhất |

| | 26/11 | 15/12 |
|---|---:|---:|
| Verifier, 231 mẫu dev đổi định dạng (chỉ chuẩn hóa ngày), độ chính xác | 81,0% | **86,2%** |
| ViFactCheck dev 1.252, TB 5 nhóm / báo nhầm | 84,29% / 5,06% | 84,29% / 5,06% |
| Dev thực tế 70 claim (dùng để chỉnh) | 91,4%, 0/30 | **94,3%**, 0/30 |
| **300 claim**, độ chính xác / Macro-F1 | 84,0% / 83,2% | **85,7%** / 84,3% |
| – tin thật / viết lại / sửa chi tiết / tin bịa | 81 / 83,3 / 91,4 / 81,4% | **85 / 90** / 87,1 / 81,4% |
| – tìm được nguồn cho tin thật · trích đúng bài gốc | 81,9% · 67,9% | **86,9% · 73,4%** |
| – báo nhầm "có nguồn" | 5/140 | **8/140** |

**Đọc số cho đúng:**
* Trên 300 claim: sửa đúng 8, làm hỏng 3 (kiểm định McNemar p = 0,23) – **chưa đủ để kết luận là tốt hơn**.
* Lỗi ngày được phát hiện khi soi lỗi trên tập 300 (rw029, rw039), nên mức tăng ở hai claim này không độc lập.
* Cái giá: thêm 3 báo nhầm, đều là tin bị sửa chi tiết – rw096, rw100, rw108.

**Còn mở:**
* Báo nhầm 8 claim: rw096, rw100, rw108, rw112, rw148, rw232, rw251, rw257. Dev có 0 báo nhầm nên không chỉnh được
  trên dev; cần thêm tin bịa / tin sửa chi tiết vào dev (có gọi Tavily, ~2 credit/claim – hỏi trước).
* 19 tin thật vẫn ra "mâu thuẫn"; 12 tin bịa ra "mâu thuẫn" thay vì "không có nguồn".
* Verifier vẫn REFUTED đoạn khớp gần nguyên văn khi claim gộp hai câu (dv036, rw013) – cần thêm mẫu train kiểu này.

## 1f. So với nhánh dev (RT-V2)

Cùng kho cục bộ, 1.080 claim, 3 nhãn; đo ngày 26/11, **trước** các thay đổi ở mục 1e.

| | Nhánh dev (RT-V2) | Nhánh này (RT-V4) |
|---|---:|---:|
| Macro-F1 | 73,4% | **78,1%** |
| Chênh lệch độ chính xác | – | +4,5 điểm (KTC 95%: +1,8 đến +7,1) |

Chưa so web với web.

---

## 1g. Thử quy tắc chống báo nhầm – KHÔNG dùng (15/12)

Phiếu dev có 0 báo nhầm nên tạo bộ thử từ 40 tin thật của dev: tự động sửa số / ngày / tên, phát lại web của claim gốc
(`scripts/build_dev_stress_set.py`, 115 claim, 0 credit). Hai quy tắc (`decision.require_claim_dates`,
`decision.require_claim_entities`): bài phải có ngày / tên riêng của claim thì mới được "xác nhận".

| | Tắt (đang dùng) | Bật |
|---|---:|---:|
| Bộ thử: báo nhầm khi sửa số / ngày / tên | 4/73 · 5/21 · 13/21 | 4/73 · 0/21 · 1/21 |
| Dev thực tế 70 claim | 94,3% | 94,3% |
| ViFactCheck dev, TB 5 nhóm / báo nhầm (tính lại từ điểm đã lưu) | 84,3% / 5,1% | 84,7% / 4,6% |
| **300 claim**: độ chính xác / báo nhầm | **85,7%** / 8/140 | 84,3% / 8/140 |

Bật lên mất 4 tin thật (rw011, rw041, rw187, rw189; rw041 là claim nghi sai nhãn) mà không sửa được báo nhầm nào trong
8 claim. Điều kiện đặt trước khi thử là "không hơn rõ thì quay lại", nên để tắt. Bộ thử tự tạo dễ hơn lỗi thật – không
dùng số của nó làm kết quả.

**Hạn chế cần nêu trong báo cáo:** khi chỉ thay tên riêng trong một tin thật, hệ thống vẫn báo "có nguồn" 13/21 lần.

## 1h. Verifier RT-V6 – KHÔNG dùng (15/12)

Dữ liệu RT-V4 + 1.670 mẫu từ train ViFactCheck (`scripts/build_verifier_v6_data.py`): thay tên riêng, thay bằng số khác
có trong cùng đoạn, ghép hai claim cùng bài, số gần đúng. Train từ RT-V3, 3 epoch, chọn checkpoint trên dev gốc.

| Verifier, dev | RT-V4 | RT-V6 |
|---|---:|---:|
| Dev gốc / dev đổi định dạng, Macro-F1 | 81,6 / 83,7% | 81,8 / 85,8% |
| Thay tên riêng, bị chấm nhầm "xác nhận" (80 mẫu) | 35,0% | **15,0%** |
| Số khác trong cùng đoạn, bị chấm nhầm "xác nhận" (62 mẫu) | 53,2% | **19,4%** |
| Hai claim đúng ghép lại, chấm đúng (90 mẫu) | 75,6% | 77,8% |
| Số gần đúng, chấm đúng (6 mẫu) | 0/6 | 0/6 |

Cả pipeline, RT-V6 + hai quy tắc ở mục 1g (bỏ yêu cầu bài phải nhắc lại năm – sửa sau khi soi lỗi trên tập 300):

| | Đang dùng (RT-V4) | RT-V6 + quy tắc |
|---|---:|---:|
| Dev thực tế 70 claim / báo nhầm | 94,3% / 0 | 95,7% / 0 |
| Bộ thử sửa chi tiết, báo nhầm | 22/115 | 6/115 |
| ViFactCheck dev, TB 5 nhóm / báo nhầm | 84,3% / 5,1% | 84,9% / 4,9% |
| **300 claim**: độ chính xác / Macro-F1 | **85,7%** / 84,3% | 85,3% / 84,3% |
| – tìm được nguồn cho tin thật / báo nhầm | **86,9%** / 8/140 | 84,4% / 7/140 |

Trên 300 claim: sửa đúng 9, làm hỏng 10 – không khác biệt. Điều kiện đặt trước là kém 85,7% thì quay lại, nên giữ RT-V4.
Tập 300 đã được chấm 4 cấu hình trong ngày 15/12; **không chấm thêm để chọn cấu hình**. Muốn cải thiện tiếp cần tập dev
thực tế lớn hơn và một tập kiểm tra mới.

## 1i. RT-V7 (thêm ViANLI) và tra web ổn định hơn cho demo (15/12)

**RT-V7 – không dùng.** RT-V4 + 5.162/8.012 mẫu train ViANLI (UIT, Expert Systems with Applications 2025; CC BY-NC-SA 4.0),
trọng số 0,5, lọc trùng bằng `scripts/build_verifier_v7_data.py`. Train 5 phút 49 giây trên RTX 5060.

| | RT-V4 | RT-V7 |
|---|---:|---:|
| ViFactCheck dev (bằng chứng gold), Macro-F1 | 81,7% | 82,3% |
| – precision SUPPORTED | 85,8% | 81,9% |
| Phiếu dev 70 claim, số đúng | 66 | 66 |
| – báo nhầm "có nguồn" | 0/30 | 1/30 |
| Bộ thử 115 claim sửa số/ngày/tên, báo nhầm | 22 | 20 |

Không hơn trên phiếu dev và báo nhầm thêm → giữ RT-V4, không chấm tập 300. Chỉ giữ `finetune_metrics.json`.

**Tra web** (`src/web_retriever.py`, cấu hình `extraction.fetch_workers: 6`):

* giữ cookie trong một lần tải trang: `www.qdnd.vn` đặt cookie rồi chuyển hướng về chính nó, trước đây gần như luôn lỗi;
* `limits.max_retries` / `retry_statuses` trước chỉ có trong config, nay mới có tác dụng: thử lại 1 lần khi lỗi mạng tạm
  thời, mỗi lần gọi Tavily (kể cả thử lại) đều trừ vào hạn mức;
* tải trang song song, xử lý vẫn theo thứ tự cũ nên kết quả không đổi.

Đọc lại trang thật cho 70 claim dev (0 credit, danh sách URL Tavily đã ghi): trung vị 1,9 giây/claim (tuần tự: ~11 giây
trên 35 claim), trang lỗi 18 → 3, 70/70 nhãn giữ nguyên (94,3%, báo nhầm 0/30). Chưa đo: độ lặp lại của chính Tavily.

## 1j. Diễn tập với Tavily thật và cờ "Cần kiểm tra thêm" (15/12)

10 tin mới (6 thật, 2 sửa số, 2 bịa; nhãn chốt trước khi chạy), mỗi tin 2 lần, 40 credit: 10/10 cùng nhãn giữa hai lần,
7/10 khớp nhãn chốt trước, 0 lỗi mạng. Mẫu nhỏ, chỉ để kiểm tra độ lặp lại.

**Chỉ đổi giao diện; nhãn SOURCE_* và mọi số liệu đánh giá giữ nguyên** (`src/review_flag.py`, `app.py`):

* "Cần kiểm tra thêm": nhãn SOURCE_FOUND, chỉ một bài xác nhận và có đoạn mâu thuẫn mạnh hơn (relevance × xác suất).
  Hiện cả hai phía. Dữ liệu đã lưu: dev 70 gắn cờ 1 tin thật; bộ thử 115 claim bắt 3/22 báo nhầm; diễn tập bắt 1/1.
  Không bắt được phần lớn lỗi thay tên riêng.
* "Có thể chưa thấy bài mới nhất": nhãn SOURCE_CONFLICT mà bài mâu thuẫn mới nhất đã quá 2 ngày.
* Bài web nay có ngày đăng (metadata trafilatura): 15/17 bài có ngày trong URL khớp, 2 bài lệch 1 ngày.

## 1k. Rà soát mã trước demo (16/12)

| Lỗi | Cách sửa |
|---|---|
| "1.5 lần", "10-12 triệu", "tỉ số 2-1" bị đọc thành ngày, mất con số | `vi_text._number_context`: loại dạng `.`/`-` không có năm khi đứng sau từ chỉ tỉ số hoặc trước đơn vị; "sáng 21-11", "(21.11)", "2/9" vẫn là ngày |
| Bài cũ vẫn "xác nhận" phát biểu có "hôm nay", "hiện nay" | Giao diện hiện "Cần kiểm tra thêm" khi mọi bài xác nhận cũ hơn 2 ngày ("hôm nay") hoặc 31 ngày ("hiện nay"), hay không ghi ngày. Nhãn gốc không đổi |
| Truy vấn web thứ hai lỗi/hết lượt mà không báo | Thêm `retrieval.web_warning`; giao diện cảnh báo và không cache kết quả đó |
| Nhiều phiên Streamlit dùng chung trạng thái | Khóa trong `SourceAttributionPipeline.run` và quanh VnCoreNLP: các phát biểu được xử lý lần lượt |
| `RuleBasedFactChecker` trả NEI kèm citation; nhãn model và số nguồn viết cứng; `pytest.exe` không tìm thấy `src` | Đã sửa; thêm `pytest.ini` |

Phát lại bản ghi web (0 credit), trước và sau khi sửa: 70 phát biểu dev và 300 phát biểu thực tế không đổi nhãn nào
(94,3% và 85,7%). Trong kho ViFactCheck có 76 chỗ bị đọc nhầm thành ngày, và 2/1.080 phát biểu dev bị ảnh hưởng;
chưa chạy lại phép đo 1.252 claim.

**Phiếu `PHIEU_HAI_NGUOI_GAN_NHAN_V1.xlsx`:** từ 16/12, cột Quang là nhãn Quang tự chấm (trùng nhãn bạc 46/50), cột Vinh để
trống (chưa có người chấm thứ hai), cột J do Gemini 4 Hydrogen chấm (49/50). Bản trước đó do công cụ AI điền.

**Chưa sửa:** nhánh này và `dev` là hai hệ thống tách riêng (neo thời gian, Gradio và `final_*_test.json` chỉ có ở `dev`).

## 1l. Tin mới từ RSS (16/12)

Tavily có thể chưa lập chỉ mục bài vừa đăng. `src/news_feeds.py` đọc 93 RSS của các báo trong allowlist (0 credit, ~5 giây
lần đầu, sau đó 10 phút tải lại một lần ở luồng nền): 6.100 bài trong 14 ngày. Tối đa 4 bài khớp claim được đọc **trước** kết
quả Tavily, đọc thêm chứ không chiếm chỗ. RSS chỉ để tìm đường dẫn; bằng chứng vẫn lấy từ trang gốc. Riêng bài từ RSS được
thêm sapo (thẻ mô tả của trang). Tắt: `web_retrieval.news_feeds.enabled: false`.

Đo 16/12, **chỉ RSS + kho cục bộ, không gọi Tavily**. Claim do AI viết lại từ bài lấy ngẫu nhiên trong chính các RSS này (nên là
trường hợp thuận lợi), nhãn chốt trước khi chạy, chưa có người kiểm tra:

| Bộ | Đúng | Tin thật được xác nhận | Tin sai bị xác nhận |
|---|---:|---:|---:|
| 1 (30 claim, đã dùng để phát hiện thiếu sapo) | 24/30 | 12/16 | 1/14 |
| 2 (30 claim, chưa xem trước), không sapo | 22/30 | 11/16 | 2/14 |
| 2, có sapo | 25/30 | 13/16 | 1/14 |

RSS tìm được bài cho 31/32 tin thật.

So với Tavily thật trên bộ 2 (60 credit, hai cấu hình dùng chung phản hồi Tavily đã ghi):

| Cấu hình | Đúng | Tin thật được xác nhận | Tin sai bị xác nhận |
|---|---:|---:|---:|
| Chỉ Tavily | 13/30 | 7/16 | 2/14 |
| Tavily + RSS | 19/30 | 12/16 | 2/14 |

Bộ này nhỏ và thuận lợi cho RSS, không dùng làm số chung của hệ thống. Tavily + RSS thấp hơn chỉ-RSS (25/30): 5/7 tin bịa ra
`SOURCE_CONFLICT` thay vì `NO_SOURCE`. Không so thời gian chạy vì cấu hình sau có thể hưởng cache.

Bản ghi web cũ (70 và 300 claim) không đi qua RSS
nên số cũ không đổi. Còn lỗi ở verifier: đổi chỗ người thắng và người thua ("Fury thắng Joshua") và "12 năm tù" thay cho 20 năm
vẫn được xác nhận; cờ "Cần kiểm tra thêm" không bắt được cả hai.

## 1m. Rà soát báo cáo theo nhận xét của một AI độc lập (16/12)

* **W4-05 không phải "xếp hạng lại theo siêu dữ liệu".** `configs/reranked_end_to_end.yaml` đặt `authority_weight: 0`, không lọc gì, nhưng bật
  `aggregation_model_path` (AGG-V1). So `e11_rank_aware_local_end_to_end_test.csv` với `reranked_e2e_test.csv`: 1.050/1.076 claim nhận
  đúng ba đoạn, cùng thứ tự; riêng trên 1.050 claim đó Macro-F1 63,3% → 70,2%. Mức +7 điểm đến từ AGG-V1. Báo cáo đã sửa tên và giải thích.
* **256 token:** cặp vượt giới hạn 1/5.076 (train), 6/3.240 (dev, top-3 BM25), 58/3.228 (test, top-3 BM25), 0/6.799 (kiểm tra nguồn, tập 300).
* **Bảng Gemma 4:** Macro-F1 90,0% > Accuracy 85,7% là đúng trên đủ 84 ca (lỗi API làm giảm recall, không giảm precision).
* Tập 300, so ghép cặp RT-V2 và RT-V4 (bootstrap 2.000 lần, seed 42): Accuracy +28,7 [+22,3; +35,3], Macro-F1 +27,5 [+20,9; +34,7]. Phát lại, không
  đổi cấu hình, 0 credit.

## 2. Lỗi còn mở – recall tin thật thấp (~29%)

112 tin thật bị trượt (lần chạy web thật lần 2), phân theo tầng chặn của đoạn tốt nhất:

| Tầng chặn | Số claim | Ghi chú |
|---|---:|---|
| Điểm liên quan 0,4–0,7, chưa tới verifier | 40 | Ngưỡng 0,7 dò trên ViFactCheck (claim gần nguyên văn) – quá chặt với tin viết lại |
| **Verifier RT-V3 đánh REFUTED** | 36 | Có ca verifier sai rõ: rw002 ("hơn 430 km" ↔ "430,5 km"), rw038 (gần như chép nguyên câu) |
| Không có bài liên quan (< 0,4) | 29 | Tìm kiếm trượt thật |
| Verifier chưa đủ chắc | 6 | |

`miss_stage` (so với **đúng bài gốc** được gán): `search_miss` 69, `below_threshold` 31, `verifier` 6, `facet_conflict` 5,
`not_read` 2, `outranked` 1. Lưu ý: nhiều `search_miss` thật ra có bài **báo khác** cùng sự việc (vd. rw002 có bài
znews cùng nội dung) – tìm kiếm không hẳn trượt, mà bị chặn ở ngưỡng/verifier.

**Nghi lỗi nhãn:** rw041 claim ghi "9 giờ sáng **21.7**", bài nguồn ghi "**21.11**" – nhờ nhóm kiểm lại phiếu.

## 3. Việc nên làm tiếp (theo thứ tự)

1. ~~Push~~ – đã xong.
2. **Chạy lại tập test ViFactCheck một lần** với cấu hình mới để chốt số (dev 83,6%, không dò gì trên test).
3. **Tập dev thực tế riêng (~100 claim, cùng phiếu Excel)** – điều kiện để làm 4 và 5 mà không quá khớp tập 300 claim.
   Tốn ~200–400 credit (có chốt chặn hạn mức trong script).
4. **Ngưỡng riêng cho tin web** (40 claim kẹt ở 0,4–0,7): dò `relevance` / `support` cho đường web trên tập dev ở bước 3.
5. **Verifier cho văn bản báo:** RT-V4 đã làm (mục 1b). Còn: thêm mẫu số gần đúng (0/4), mẫu "claim thêm chi
   tiết bài không có → NEI" (rw018/rw068 "34 giường" bị đánh REFUTED).
6. **Tìm kiếm:** đo truy vấn từ khóa mới, thử `topic: news` + giới hạn thời gian của Tavily, `max_pages` 6 → 8–10 –
   so trên tập dev ở bước 3.

### Lệnh cho bước 3–4 (tập dev thực tế)

```powershell
# 1. Tạo phiếu dev 70 claim (mã dv001–dv070)
.venv\Scripts\python.exe scripts\create_realworld_labeling_form.py --output data\evaluation\PHIEU_DEV_THUC_TE.xlsx --prefix dv --targets recent_real=25,paraphrase=15,fabricated=15,perturbed=15
# 2. Chạy thử 0 credit (chỉ kho cục bộ) – bắt lỗi phiếu, trùng bài với V1
.venv\Scripts\python.exe scripts\evaluate_source_attribution_realworld.py data\evaluation\PHIEU_DEV_THUC_TE.xlsx --no-web --exclude-articles data\evaluation\PHIEU_GAN_NHAN_NGUON_V1.xlsx
# 3. Web thật MỘT lần (~140 credit thực, script chặn nếu trường hợp xấu nhất vượt 900)
.venv\Scripts\python.exe scripts\evaluate_source_attribution_realworld.py data\evaluation\PHIEU_DEV_THUC_TE.xlsx --exclude-articles data\evaluation\PHIEU_GAN_NHAN_NGUON_V1.xlsx --snapshot .cache\realdev_web_snapshot.jsonl --skip-recorded --output outputs\metrics\source_attribution_realdev_web.json
# 4. Mọi lần thử sau: phát lại, 0 credit
.venv\Scripts\python.exe scripts\evaluate_source_attribution_realworld.py data\evaluation\PHIEU_DEV_THUC_TE.xlsx --replay .cache\realdev_web_snapshot.jsonl --output outputs\metrics\source_attribution_realdev_replay.json
```

Sau bước 3 **không sửa câu claim** trong phiếu (bản ghi tra theo nội dung claim). Thiếu credit: thêm `--limit N`,
tháng sau chạy lại đúng lệnh 3 – `--skip-recorded` bỏ các claim đã chạy.

### Tùy chọn (từ kế hoạch cũ)

* Train bi-encoder BE-V1 (`kaggle/finetune_bi_encoder.py`).
* Làm sạch chú thích ảnh, chuẩn NFC, bổ sung ngày/tiêu đề trong kho cục bộ.
* Pull Request vào `main` sau khi thầy/nhóm duyệt.

---

## 4. Lưu ý khi làm tiếp

* **Credit:** script tự từ chối chạy nếu số lượt tối đa (claim × 2 × 2) có thể vượt `monthly_credit_budget` (900).
  `/usage` của Tavily cập nhật trễ – sổ trên máy (`.cache/web_retrieval/usage.json`) là chốt chặn chính.
* **Chạy web thật** (ghi bản ghi vào `.cache/realworld_web_snapshot.jsonl`; `--groups recent_real,paraphrase` để
  chạy bớt):
  ```powershell
  .venv\Scripts\python.exe scripts\evaluate_source_attribution_realworld.py data\evaluation\PHIEU_GAN_NHAN_NGUON_V1.xlsx --output outputs\metrics\ten_file.json
  ```
* **Chấm lại không tốn credit** (sau khi đổi facet/ngưỡng/verifier):
  ```powershell
  .venv\Scripts\python.exe scripts\evaluate_source_attribution_realworld.py data\evaluation\PHIEU_GAN_NHAN_NGUON_V1.xlsx --replay .cache\realworld_web_snapshot.jsonl
  ```
* **Đo thay đổi facet trên dev trong vài giây** (không chạy lại model):
  ```powershell
  .venv\Scripts\python.exe scripts\evaluate_source_attribution.py --limit 1500 --load-assessments outputs\assessments\dev1500_rtv3blend_v3.pkl --recompute-facets
  ```
* **GPU:** nếu `torch.cuda.is_available()` là `False`, kiểm tra `Get-PnpDevice -Class Display`. Lỗi mã 43 sau khi
  đổi chế độ GPU → **Restart** máy.
* **Chạy app:** `.venv\Scripts\streamlit.exe run app.py` → http://localhost:8501.
* **Chạy test:** `.venv\Scripts\python.exe -m pytest -q` (190 test qua, không cần bỏ qua test nào).
