# Bản đồ vận hành

[Về bản đồ tổng quan](TONG_QUAN.md). Dùng khi chạy, sửa lỗi hoặc thêm chức năng cho sản phẩm. Bản mã cuối là `3711b88`.

## 1. Điểm khởi chạy

| Việc | Mở | Ghi chú |
|---|---|---|
| Chạy Kiểm Tin | [Mo-Kiem-Tin.cmd](../Mo-Kiem-Tin.cmd), thêm `--offline` khi không có mạng | Gọi `M03/demo.py --m04`, chỉ mở trên 127.0.0.1, cổng tự chọn |
| Bật hoặc tắt Tavily | [Bat-Tat-Tavily.cmd](../TAI_NGUYEN/lenh_mo/Bat-Tat-Tavily.cmd) | Trạng thái là tệp `runtime/access/tavily_tat` |
| Nhập khóa Tavily | [Mo-Nhap-Khoa-Tavily.cmd](../TAI_NGUYEN/lenh_mo/Mo-Nhap-Khoa-Tavily.cmd) | Người dùng tự nhập, khóa mã hóa theo tài khoản Windows |
| Giao diện H17 cũ | [Mo-Demo.cmd](../TAI_NGUYEN/lenh_mo/Mo-Demo.cmd) | Chỉ để đối chiếu |
| Dựng gói chạy cho máy khác | [dong_goi.py](../M04/dong_goi.py) | Thành phẩm và cách dùng ở [THANH_PHAM](../THANH_PHAM/README.md) |

- **Lõi M03** — [chạy thử](../M03/chay.py) → [API](../backend/app/api.py) → [tác vụ](../backend/app/tac_vu.py) ↔ [SQLite](../backend/app/kho.py) ↔ [worker](../backend/app/worker.py) → [S01–06](../backend/app/dieu_phoi.py). Dùng `analysis_id` đọc status, tra events và artifacts nếu bị ngắt, đọc report khi có. [Hướng dẫn và giới hạn](../M03/README.md).
- **Phục hồi M03** — [kiểm tổng hợp](../M03/kiem_tra.py) với `--phuc-hoi` gọi kiểm M02 và C2, bản đồ, SQLite chỉ đọc và các ca mô phỏng. Luồng URL từ [kho phản hồi nội bộ](../backend/app/nguon_html.py) tới S01, chưa gọi mạng. [Chỉ số S07](../evaluation/chi_so.py) tách khỏi backend.

## 2. Module và phụ thuộc

Mũi tên lấy từ lệnh import thật, chỉ vẽ nhánh sản phẩm đang chạy. Luồng xử lý theo bước xem [README](../README.md).

```mermaid
flowchart TD
  D[M03/demo.py<br/>M04/kiem_tin.html] --> K[kiem_tin]
  K --> C[Câu<br/>van_ban, tach_y]
  K --> S[Số liệu<br/>so_lieu_mo, so_sanh]
  K --> T[Tìm bài<br/>bao_truc_tuyen, kho_bao<br/>chi_muc_bao, tim_tavily, url_demo]
  K --> A[Thẩm định<br/>tham_dinh, nguon_tin]
  K --> L[Kết luận<br/>ket_luan_tin, khop_tin]
  K --> M[Mô hình<br/>phobert_demo, doc_doan, nli_demo]
  K --> G[Tổng hợp<br/>tong_hop]
  T --> A
  T --> N[Đọc trang<br/>nguon_html, than_bai, ban_chup]
  A --> L
  L --> C
  L --> S
```

Các tệp `api`, `tac_vu`, `kho`, `worker`, `dieu_phoi`, `phat_lai`, `mo_phong`, `xac_minh`, `doi_soat_nguon`, `tim_truc_tuyen` trong `backend/app` thuộc lõi thử nghiệm M03, sản phẩm M04 không nạp.

## 3. Dữ liệu, mô hình và môi trường bắt buộc

Tất cả nằm ngoài Git. **Không đổi chỗ**, mã đọc đúng đường dẫn này.

| Đường dẫn | Nội dung | Thiếu thì sao |
|---|---|---|
| `runtime/env/py` | Python 3.13 và thư viện, 5,2 GB | Không chạy được. Tạo lại theo [requirements.txt](../M02/env/requirements.txt) |
| `runtime/mo-hinh` | PhoBERT M09, 540 MB, dấu ghim ở [mo_hinh.json](../M04/mo_hinh.json) | Chép lại từ `runtime/huan-luyen-H25` |
| `runtime/mo-hinh-doc` | mDeBERTa đọc đoạn báo, 1,1 GB, dấu ghim ở [mo_hinh_doc.json](../M04/mo_hinh_doc.json) | Chép lại từ `runtime/hoc-doan-H31/mdeberta` hoặc từ `runtime/mo-hinh-doc` trong gói chạy |
| `runtime/lab/nli` | mDeBERTa gốc và bộ tách từ | Không đọc được báo |
| `runtime/f09/vnc`, `runtime/env/hf-auth` | VnCoreNLP và bộ từ vựng PhoBERT | PhoBERT không chạy. Máy còn cần Java |
| `runtime/bao` | Chỉ mục địa chỉ bài của 20 trang, 909 MB | Dựng lại bằng [chi_muc_bao.py](../backend/app/chi_muc_bao.py), cần mạng |
| `runtime/v1/snapshot` | Kho 832 bài ViFactCheck, dùng khi ngoại tuyến | Mất kho bài trên máy. **Bản duy nhất, không xóa** |
| `runtime/access` | Khóa Tavily đã mã hóa, bộ đếm lượt, trạng thái tắt | Hệ thống chỉ dùng chỉ mục bài |

## 4. Tra cứu khi có lỗi

Trang [M04/kiem_tin.html](../M04/kiem_tin.html) gọi [M03/demo.py](../M03/demo.py), rồi [kiem_tin.py](../backend/app/kiem_tin.py) điều phối. Lệnh kiểm: `runtime/env/py/Scripts/python.exe -B -X utf8 M03/kiem_tra.py <tệp kiểm>`, không ghi tệp thì chạy tất cả.

| Dấu hiệu hoặc yêu cầu | Mở trước | Lần theo | Kiểm lại |
|---|---|---|---|
| Tách câu, chọn mệnh đề, mất chủ thể | [van_ban.py](../backend/app/van_ban.py) | `split_sentences` → `classify` → `resolve`, câu ghép ở [tach_y.py](../backend/app/tach_y.py) | [test_quan_he_so.py](../tests/test_quan_he_so.py), [test_tien_trinh.py](../tests/test_tien_trinh.py) |
| Sai số liệu thống kê, đơn vị, năm | [so_lieu_mo.py](../backend/app/so_lieu_mo.py) | `parse` → `compare`, phép so ở [so_sanh.py](../backend/app/so_sanh.py), số ở `M03/so_lieu_*.json` | [test_quan_he_so.py](../tests/test_quan_he_so.py), [test_kiem_tin.py](../tests/test_kiem_tin.py) |
| Không tìm được bài, bài không đúng việc | [kho_bao.py](../backend/app/kho_bao.py) | [chi_muc_bao.py](../backend/app/chi_muc_bao.py), [tim_tavily.py](../backend/app/tim_tavily.py) | [test_kho_bao.py](../tests/test_kho_bao.py), [test_tin_truc_tuyen.py](../tests/test_tin_truc_tuyen.py) |
| Nhãn sai dù đoạn đúng | [ket_luan_tin.py](../backend/app/ket_luan_tin.py) | Chốt chặn ở [khop_tin.py](../backend/app/khop_tin.py), người đọc ở [doc_doan.py](../backend/app/doc_doan.py) và [phobert_demo.py](../backend/app/phobert_demo.py) | [test_tin_truc_tuyen.py](../tests/test_tin_truc_tuyen.py), [test_quan_he_so.py](../tests/test_quan_he_so.py) |
| Đánh giá nguồn, bài chép lại, mức đủ căn cứ | [tham_dinh.py](../backend/app/tham_dinh.py) | `appraise` → `connect`, danh mục và nguồn gốc tin ở [nguon_tin.py](../backend/app/nguon_tin.py), mức đủ ở `tong_hop.basis` | [test_can_cu.py](../tests/test_can_cu.py), [test_nguon_chinh_thuc.py](../tests/test_nguon_chinh_thuc.py) |
| Điểm, độ phủ, cảnh báo, lời giải thích | [kiem_tin.py](../backend/app/kiem_tin.py) | Hiển thị ở [kiem_tin.html](../M04/kiem_tin.html) | [test_giao_dien_s09.py](../tests/test_giao_dien_s09.py), rồi mở trang thật |

### 4.1. Quy trình gỡ lỗi và thêm tính năng

Đi đúng thứ tự này, không đọc cả module để đoán. `P` là `runtime/env/py/Scripts/python.exe -B -X utf8`.

| Bước | Lệnh | Cho biết |
|---|---|---|
| 1. Dò câu bị lỗi | `P M03/do_vet.py cau "câu" [--online] [--tavily]` | Câu được tách ra sao, đọc đoạn nào, điểm hai mô hình, chốt nào trả lời. Công đoạn đầu tiên cho ra kết quả sai là chỗ cần sửa |
| 2. Khoanh vùng trước khi sửa | `P M03/do_vet.py ham khop_tin.not_yet` | Vị trí hàm, mọi nơi dùng nó, ca kiểm đang giữ nó |
| 3. Kiểm nhanh khi đang sửa | `P M03/do_vet.py doi --chay` | Vùng ảnh hưởng của phần vừa đổi, chạy luôn ca kiểm ở gần |
| 4. Trước khi commit | `P M03/hoi_quy.py` | Mọi ca kiểm, bộ ca QA ngoại tuyến và 705 câu phát triển, chỉ rõ từng câu tốt lên hay xấu đi so với mốc |
| 5. Chốt mốc mới | `P M03/hoi_quy.py --chot` | Từ chối nếu còn ca trượt hoặc câu xấu đi |

Tavily tính vào hạn mức tháng, nên chỉ thêm `--tavily` khi lỗi nằm ở tìm bài. Mốc 705 câu và bộ ca QA nằm ngoài Git trong `TAI_NGUYEN/nghien_cuu/kiem_thu/`, chỉ có trên máy dự án. Cả hai đã xem kết quả nên chỉ dùng cho hồi quy, không báo cáo như số độc lập.

### 4.2. Vùng ảnh hưởng theo công đoạn

| Sửa ở | Lan tới | Dễ hỏng theo | Phải giữ |
|---|---|---|---|
| `van_ban.classify`, `resolve` | Mọi mệnh đề, cả câu đơn lẫn bài báo | Câu bị bỏ qua, thay nhầm chủ thể | Không thay chủ thể khi còn mơ hồ |
| `tach_y.ideas` | Truy vấn, bài tìm được, `_judge_ideas` | Câu đơn bị cắt, ý mất năm hoặc phủ định | Mọi ý phải suy ra được từ câu gốc |
| `so_lieu_mo.parse`, `so_sanh` | Kết luận bằng phép toán, đi trước mô hình | Nhầm chỉ tiêu, năm hoặc đơn vị | Hai nguồn đứng hai phía thì không kết luận |
| `bao_truc_tuyen`, `tim_tavily`, `chi_muc_bao` | Mọi đoạn bằng chứng trực tuyến, thời gian chờ | Đoạn lạc việc, lượt Tavily tăng | Truy vấn trung lập, dừng ở 950 lượt mỗi tháng, nhớ kết quả ba ngày |
| `kho_bao.RELEVANCE`, `Store.relevance` | Cả kho trên máy lẫn bài trực tuyến | Đổi số đoạn được đọc của toàn hệ thống | Đo lại 705 câu |
| `khop_tin` | Chỉ gọi từ `ket_luan_tin` và `kiem_tin` | Chặn lỗi này làm mất kết luận đúng khác | Mỗi chốt có một ca chặn và một ca cho qua |
| `ket_luan_tin.examine`, `weigh` | Nhãn của mọi câu tin báo, lý do loại đoạn | Sai chiều lan rộng | Đo cả số đúng và số sai, không đếm phiếu theo số báo |
| `kiem_tin._again`, `_torn`, `ket_luan_tin.closer` | Câu chưa kết luận được đọc lại, bài có tựa trái thân | Đảo chiều hoặc bỏ mất câu đính chính | Giữ ngưỡng và luật, không để lần đọc lại đảo chiều |
| `tham_dinh.appraise`, `conditions`, `part_of`, `timing` | Đoạn nào được dùng để kết luận, vai trò hiện trên trang | Loại nhầm tin về kế hoạch, quy định | Không dùng xác suất mô hình ở đây |
| `nguon_tin.relation`, `tong_hop.sufficiency` | Mức đủ căn cứ và việc có điểm hay không | Nhận nhầm hai bài là độc lập | Chưa rõ thì để UNKNOWN |
| `kiem_tin._judge_ideas` | Riêng câu ghép | Một vế sai mà cả câu vẫn được ủng hộ | Mọi ý được ủng hộ mới ủng hộ cả câu |
| `doc_doan`, `phobert_demo` | Điểm của mọi đoạn, độ tự tin hiển thị | Mọi ngưỡng mất hiệu lực | Không đổi khi chưa có giao thức đo mới |

## 5. Danh mục tệp

<!-- map:begin -->
- [backend/app/hop_dong.py](<../backend/app/hop_dong.py>) — [RUN] S08, kiểu dữ liệu và bất biến ID, scope, xác suất, cấu hình.
- [backend/app/tong_hop.py](<../backend/app/tong_hop.py>) — [RUN] S06, assess theo claim và report theo tài liệu. Kiểm điều kiện công bố trước khi trả điểm. Trang Kiểm Tin dùng `basis` (H-36).
- [tests/test_tong_hop.py](<../tests/test_tong_hop.py>) — [VERIFY] Đối chứng S06, phụ thuộc, xung đột, trọng tâm và bao phủ.
- [M03/do_vet.py](<../M03/do_vet.py>) — [VERIFY] Dò một câu qua từng công đoạn, tìm nơi dùng một hàm, khoanh vùng phần đang sửa. Chỉ đọc.
- [M03/hoi_quy.py](<../M03/hoi_quy.py>) — [VERIFY] Hồi quy toàn luồng, so 705 câu phát triển với mốc theo từng câu.
- [M03/kiem_tra.py](<../M03/kiem_tra.py>) — [VERIFY] Điểm chạy pytest bằng Python cô lập từ V2.
- [M03/README.md](<../M03/README.md>) — [MANAGE] Lệnh M03, sổ thực thi nối RTM và giới hạn đã kiểm.
- [backend/app/van_ban.py](<../backend/app/van_ban.py>) — [RUN] Chuẩn hóa TEXT, vị trí, nhận diện và chọn claim.
- [backend/app/truy_hoi.py](<../backend/app/truy_hoi.py>) — [RUN] Truy vấn, TF-IDF và BM25 ngoại tuyến.
- [backend/app/mo_phong.py](<../backend/app/mo_phong.py>) — [RUN] Bộ thử riêng, cách ly nguồn và dự đoán mô phỏng.
- [backend/app/dieu_phoi.py](<../backend/app/dieu_phoi.py>) — [RUN] Điều phối S01–06 và kiểm lại báo cáo.
- [backend/app/xac_minh.py](<../backend/app/xac_minh.py>) — [RUN] S05, ModelRegistry kiểm phiên bản, hash, thiết bị và adapter trước khi nạp theo nhu cầu. Kiểm thứ tự nhãn và đúng cặp.
- [tests/test_luong.py](<../tests/test_luong.py>) — [VERIFY] Kiểm luồng và ranh giới dữ liệu.
- [M03/chay.py](<../M03/chay.py>) — [RUN] Chạy MOCK hoặc phát lại kho được cấp quyền, xem trạng thái và báo cáo nội bộ.
- [M03/so_lieu_vn.json](<../M03/so_lieu_vn.json>) — [RUN] 8 chuỗi số liệu World Development Indicators cho Việt Nam, 2019–2024, ghi nguồn CC BY 4.0.
- [M03/so_lieu_nso.json](<../M03/so_lieu_nso.json>) — [RUN] H-32 39 con số của Cục Thống kê 2019–2024, mỗi dòng có trang gốc và ghi chú.
- [M03/tao_so_nso.py](<../M03/tao_so_nso.py>) — [TOOL] H-32 ghi bảng số Cục Thống kê từ các số đã đọc trên trang gốc.
- [TAI_NGUYEN/lenh_mo/Mo-Demo.cmd](<../TAI_NGUYEN/lenh_mo/Mo-Demo.cmd>) — [RUN] Khởi động Kiểm Tin tại máy cục bộ và mở trình duyệt.
- [M03/demo.py](<../M03/demo.py>) — [RUN] Máy chủ cục bộ, giới hạn một lượt và không ghi văn bản.
- [M03/demo.html](<../M03/demo.html>) — [RUN] Nhập bài, xem phạm vi, kết luận và dẫn nguồn.
- [backend/app/kiem_tin.py](<../backend/app/kiem_tin.py>) — [RUN] Phối hợp S01–02, dữ kiện WDI và dự đoán từng cặp.
- [backend/app/so_lieu_mo.py](<../backend/app/so_lieu_mo.py>) — [RUN] Kiểm năm, chỉ tiêu, đơn vị, phép làm tròn và bản số liệu.
- [backend/app/so_sanh.py](<../backend/app/so_sanh.py>) — [RUN] H-32 đọc và so quan hệ số: trên, dưới, ít nhất, khoảng, từ … đến.
- [tests/test_doi_chieu_nli.py](<../tests/test_doi_chieu_nli.py>) — [VERIFY] Phạm vi, kiểm số học và giá trị khuyết.
- [tests/test_may_chu_demo.py](<../tests/test_may_chu_demo.py>) — [VERIFY] Kiểm giới hạn và phản hồi của trang chạy trên máy.
- [backend/app/nli_demo.py](<../backend/app/nli_demo.py>) — [RUN] Đọc mô hình mDeBERTa đã ghim, dự đoán cặp cho demo.
- [tests/test_nli_demo.py](<../tests/test_nli_demo.py>) — [VERIFY] Kiểm phiên bản, nhãn, lỗi và giới hạn đầu vào của bộ suy luận demo.
- [backend/app/kho.py](<../backend/app/kho.py>) — [RUN] SQLite, giao dịch và dự phòng chi phí.
- [backend/app/tac_vu.py](<../backend/app/tac_vu.py>) — [RUN] Hàng đợi, hủy, phạm vi và toàn vẹn báo cáo MOCK hoặc REPLAY.
- [backend/app/phat_lai.py](<../backend/app/phat_lai.py>) — [RUN] Phát lại từ kho máy chủ, xác minh quyền, phiên bản và dấu vết, không gọi Search.
- [tests/test_phat_lai.py](<../tests/test_phat_lai.py>) — [VERIFY] Vòng đời API, worker, phiên bản, quyền và phạm vi trong kho mô phỏng tạm.
- [backend/app/api.py](<../backend/app/api.py>) — [RUN] Bảy tuyến FastAPI ngoại tuyến.
- [backend/app/worker.py](<../backend/app/worker.py>) — [RUN] Khóa tiến trình, lưu công đoạn và phục hồi.
- [tests/test_chi_phi.py](<../tests/test_chi_phi.py>) — [VERIFY] Kiểm dự phòng, đối soát và thử lại có giới hạn.
- [tests/test_tac_vu.py](<../tests/test_tac_vu.py>) — [VERIFY] Hợp đồng API, tranh chấp, ngắt và xác nhận.
- [tests/test_chi_so.py](<../tests/test_chi_so.py>) — [VERIFY] Q4–Q5, đối chiếu scikit-learn, cách ly import.
- [backend/app/tham_dinh.py](<../backend/app/tham_dinh.py>) — [RUN] S04 chuyển nhận xét HC/EQ sang điều kiện sử dụng, tầng và quan hệ phụ thuộc. Trang Kiểm Tin dùng `appraise` và `connect` (H-36).
- [backend/app/nguon_html.py](<../backend/app/nguon_html.py>) — [RUN] S01/S03, fetch_public kiểm quyền, URL, đích, thời hạn và nội dung, fetch_news kiểm phạm vi từng trang.
- [tests/test_nguon_chinh_thuc.py](<../tests/test_nguon_chinh_thuc.py>) — [VERIFY] H-38 thẩm quyền công bố, hai bài viết riêng, so số thống kê, chữ gõ nhầm, chức danh và tháng viết bằng chữ.
- [tests/test_nguon_html.py](<../tests/test_nguon_html.py>) — [VERIFY] Chuyển hướng, thời hạn, kích thước, cấu trúc và truy nguyên bản trích.
- [tests/test_kiem_dinh.py](<../tests/test_kiem_dinh.py>) — [VERIFY] Đối chiếu ví dụ đặc tả, ghép một-một, thiếu kết quả và điều kiện chưa xác định.
- [backend/app/ban_chup.py](<../backend/app/ban_chup.py>) — [RUN] S03, kiểm quyền từng trang và giới hạn truy vấn. ArchiveSearch.fresh nhận FreshCapture riêng trong RAM, chặn LIVE qua kho.
- [tests/test_ban_chup.py](<../tests/test_ban_chup.py>) — [VERIFY] Thử thiếu nguồn, sai quyền theo trang, đổi URL, hết hạn, sai liên kết, thử lại và giới hạn S03.
- [backend/app/doi_soat_nguon.py](<../backend/app/doi_soat_nguon.py>) — [RUN] Đối soát nguồn đã lưu S01–04, danh mục tài liệu, HC/EQ, nhóm và cảnh báo.
- [tests/test_doi_soat_nguon.py](<../tests/test_doi_soat_nguon.py>) — [VERIFY] Kiểm liên kết S01–04, nguồn gốc, số liệu, điều kiện và lệnh nguon.
- [tests/test_thuc_nghiem.py](<../tests/test_thuc_nghiem.py>) — [VERIFY] Kiểm âm bảng 10 mô hình, năm độ đo và tính toàn vẹn của từng lần chạy.
- [backend/app/tim_truc_tuyen.py](<../backend/app/tim_truc_tuyen.py>) — [RUN] S03, tìm Basic theo biên nhận riêng, giữ tín chỉ trước gửi, kiểm quyền từng nội dung qua S01.
- [tests/test_tim_truc_tuyen.py](<../tests/test_tim_truc_tuyen.py>) — [VERIFY] Kiểm ngoại tuyến quyền truy vấn, thiếu hạn mức, timeout, khởi động lại và kết nối S01–06.
- [backend/app/url_demo.py](<../backend/app/url_demo.py>) — [RUN] Đọc một phần bài công khai và xác nhận trong phiên, không tải lại.
- [tests/test_url_demo.py](<../tests/test_url_demo.py>) — [VERIFY] Kiểm đường dẫn, giới hạn quyền, hết hạn và dùng lại phần trích.
- [tests/test_kiem_tin.py](<../tests/test_kiem_tin.py>) — [VERIFY] Kiểm chỉ tiêu, từ chối sai phạm vi, mất mạng, lỗi mô hình và bất đồng.
- [Mo-Kiem-Tin.cmd](<../Mo-Kiem-Tin.cmd>) — [RUN] Mở M04 ở địa chỉ loopback và cổng tự chọn.
- [M04/README.md](<../M04/README.md>) — [MANAGE] Phạm vi giao diện H18 và hướng dẫn thử.
- [M04/dong_goi.py](<../M04/dong_goi.py>) — [TOOL] Dựng gói chạy dự phòng cho người ngoài nhóm, không kèm bài báo, khóa, tài liệu nội bộ.
- [M04/HUONG_DAN.txt](<../M04/HUONG_DAN.txt>) — [REPORT] Hướng dẫn đi kèm gói chạy.
- [M04/doi_chieu.py](<../M04/doi_chieu.py>) — [TOOL] Sinh và đối chiếu dữ liệu biểu đồ cùng ma trận UI06 từ bảng tổng hợp H20.
- [M04/kiem_tin.html](<../M04/kiem_tin.html>) — [RUN] Giao diện số 7, minh họa SVG và thao tác trực tiếp trên máy.
- [tests/test_giao_dien_m04.py](<../tests/test_giao_dien_m04.py>) — [VERIFY] Kiểm trang, điều hướng, chọn phiên bản, đối chiếu danh mục 10 mô hình.
- [tests/test_huan_luyen.py](<../tests/test_huan_luyen.py>) — [VERIFY] Kiểm đầu vào, quyền chạy, sự tách biệt và năm chỉ số.
- [tests/test_mang.py](<../tests/test_mang.py>) — [VERIFY] Kiểm ba mạng, bộ tách từ, khóa trọng số, dự đoán sau lưu nạp.
- [tests/test_tien_trinh.py](<../tests/test_tien_trinh.py>) — [VERIFY] Kiểm chạy nền M04, hủy, phục hồi, giới hạn lưu tạm và URL.
- [tests/test_h20.py](<../tests/test_h20.py>) — [VERIFY] Thử biên nhận, phân xử, khôi phục và giữ phân hoạch H20 trên dữ liệu giả.
- [tests/test_phan_ung_h22.py](<../tests/test_phan_ung_h22.py>) — [VERIFY] Kiểm nhãn theo cặp, dấu gói, xác suất và mẫu số.
- [tests/test_toan_bo_h25.py](<../tests/test_toan_bo_h25.py>) — [VERIFY] Kiểm phần chia, quy tắc loại, chốt chặn và giao thức H25 bằng dữ liệu tự tạo.
- [backend/app/kho_bao.py](<../backend/app/kho_bao.py>) — [RUN] Tìm đoạn bằng chứng BM25 trong kho báo ViFactCheck lưu trên máy, không đọc test.
- [tests/test_kho_bao.py](<../tests/test_kho_bao.py>) — [VERIFY] Kiểm chỉ mục, ngưỡng liên quan, điểm nội dung và lỗi thiếu kho.
- [backend/app/phobert_demo.py](<../backend/app/phobert_demo.py>) — [RUN] Mô hình M09 đã chọn cho bản trình diễn, kiểm dấu gói khi nạp.
- [M04/mo_hinh.json](<../M04/mo_hinh.json>) — [MANAGE] Dấu ghim gói mô hình của bản trình diễn.
- [tests/test_phan_tich_h25.py](<../tests/test_phan_tich_h25.py>) — [VERIFY] Kiểm phần tính của phan_tich_h25 bằng dữ liệu tự tạo.
- [tests/test_xlmr_h27.py](<../tests/test_xlmr_h27.py>) — [VERIFY] Kiểm quy tắc chọn cấu hình và chốt chặn H27.
- [backend/app/chi_muc_bao.py](<../backend/app/chi_muc_bao.py>) — [RUN] H-29 lập và tra chỉ mục địa chỉ bài từ sơ đồ trang của hai mươi báo và trang chính thức, H-38 thêm trang cơ quan.
- [backend/app/bao_truc_tuyen.py](<../backend/app/bao_truc_tuyen.py>) — [RUN] H-29 kiểm robots.txt, đọc trang báo và chọn đoạn cho từng mệnh đề.
- [backend/app/than_bai.py](<../backend/app/than_bai.py>) — [RUN] H-29 đọc tiêu đề, ngày và thân bài của trang báo bất kỳ.
- [backend/app/khop_tin.py](<../backend/app/khop_tin.py>) — [RUN] H-29 so con số, ngày tháng, tên riêng và từ trái nghĩa. `figures` và `other_figure` (H-37) so chỉ tiêu, kỳ và gốc so sánh của số liệu, `same_figure` (H-38) so thẳng số thống kê.
- [backend/app/ket_luan_tin.py](<../backend/app/ket_luan_tin.py>) — [RUN] H-29 quy tắc kết luận từ hai mô hình và nhiều nguồn.
- [backend/app/nguon_tin.py](<../backend/app/nguon_tin.py>) — [RUN] H-36 danh mục nguồn, cơ quan chủ quản, dấu hiệu nguồn gốc tin và quan hệ phụ thuộc giữa hai bài. `authority` (H-38) xét thẩm quyền công bố cho loại A.
- [tests/test_vai_tro.py](<../tests/test_vai_tro.py>) — [VERIFY] H-37 loại bằng chứng, nhãn AI và vai trò là ba điều khác nhau; đọc lại, so ngày, gợi ý chữ gõ nhầm.
- [tests/test_can_cu.py](<../tests/test_can_cu.py>) — [VERIFY] H-36 các cặp ca chỉ khác chất lượng nguồn, kiểm kết luận và điểm đổi theo.
- [tests/conftest.py](<../tests/conftest.py>) — [VERIFY] Khai báo tên miền mẫu dùng chung cho các ca kiểm.
- [backend/app/tach_y.py](<../backend/app/tach_y.py>) — [RUN] H-30 tách câu ghép thành từng ý.
- [backend/app/tim_tavily.py](<../backend/app/tim_tavily.py>) — [RUN] H-30 tìm địa chỉ bài qua Tavily, giữ khóa mã hóa và đếm lượt.
- [TAI_NGUYEN/lenh_mo/Bat-Tat-Tavily.cmd](<../TAI_NGUYEN/lenh_mo/Bat-Tat-Tavily.cmd>) — [TOOL] Tạm tắt hoặc bật lại Tavily để dành lượt, không đụng tới khóa.
- [TAI_NGUYEN/lenh_mo/Mo-Nhap-Khoa-Tavily.cmd](<../TAI_NGUYEN/lenh_mo/Mo-Nhap-Khoa-Tavily.cmd>) — [TOOL] Quản lý tự nhập hoặc xóa khóa Tavily trên máy.
- [backend/app/doc_doan.py](<../backend/app/doc_doan.py>) — [RUN] H-31 người đọc chính khi kết luận từ báo, mDeBERTa học thêm, độ tự tin đã hiệu chỉnh.
- [M04/mo_hinh_doc.json](<../M04/mo_hinh_doc.json>) — [MANAGE] H-31 dấu ghim trọng số và nhiệt độ hiệu chỉnh của người đọc chính.
- [tests/test_giao_dien_s09.py](<../tests/test_giao_dien_s09.py>) — [VERIFY] Kiểm trạng thái, cảnh báo, bàn phím và độ tự tin trên trang theo S09.
- [tests/test_tin_truc_tuyen.py](<../tests/test_tin_truc_tuyen.py>) — [VERIFY] Kiểm chỉ mục, robots.txt, đọc bài và quy tắc nhiều nguồn, không gọi mạng.
- [tests/test_quan_he_so.py](<../tests/test_quan_he_so.py>) — [VERIFY] H-32 quan hệ số, hai nguồn thống kê, chủ thể câu sau và các chốt chặn.
- [tests/test_cham_test_h28.py](<../tests/test_cham_test_h28.py>) — [VERIFY] Kiểm chốt chặn và quy tắc lọc của lượt chấm test.
<!-- map:end -->
