# Kiểm Tin số 7 · Nhóm 23

Hệ thống kiểm chứng tin tức tiếng Việt cho đồ án học phần Trí tuệ nhân tạo. Người dùng dán một đoạn văn hoặc địa chỉ bài báo. Hệ thống tách từng mệnh đề, tìm đoạn báo hoặc số liệu chính thức liên quan, rồi cho biết nguồn đó **ủng hộ**, **bác bỏ** hay **chưa đủ** để kết luận.

Kết quả nói về quan hệ giữa một mệnh đề và nguồn tìm được. Đó không phải xác suất tin đúng ngoài đời, và không phải phán quyết cho cả bài báo.

## 1. Luồng xử lý

```mermaid
flowchart LR
  A[Văn bản hoặc URL] --> B[Tách câu, làm rõ chủ thể<br/>van_ban.py]
  B --> C[Tách câu ghép thành từng ý<br/>tach_y.py]
  C --> D{Có chỉ tiêu, năm<br/>và con số?}
  D -- có --> E[Số World Bank và Cục Thống kê<br/>so_lieu_mo.py, so_sanh.py]
  D -- không --> F[Kho 832 bài trên máy<br/>kho_bao.py]
  D -- không, có mạng --> G[Hai mươi trang báo, cơ quan và Tavily<br/>bao_truc_tuyen.py]
  F --> H[Hai mô hình cùng đọc<br/>doc_doan.py, phobert_demo.py]
  G --> H
  H --> I[Kiểm số, tên, ngày, nơi, mức chắc chắn<br/>khop_tin.py, ket_luan_tin.py]
  E --> J[Kết luận từng mệnh đề, điểm và độ phủ<br/>kiem_tin.py]
  I --> J
  J --> K[Trang web<br/>M04/kiem_tin.html]
```

## 2. Nên đọc theo thứ tự này

| Thứ tự | Tệp | Để hiểu |
|---|---|---|
| 1 | [backend/app/kiem_tin.py](backend/app/kiem_tin.py) | Hàm `check`, nơi nối mọi bước |
| 2 | [backend/app/van_ban.py](backend/app/van_ban.py) | Tách câu, câu nào kiểm được, câu nào thiếu ngữ cảnh |
| 3 | [backend/app/so_lieu_mo.py](backend/app/so_lieu_mo.py) | Đọc chỉ tiêu, năm, đơn vị rồi so bằng phép toán |
| 4 | [backend/app/bao_truc_tuyen.py](backend/app/bao_truc_tuyen.py) | Tìm bài và chọn đoạn liên quan |
| 5 | [backend/app/ket_luan_tin.py](backend/app/ket_luan_tin.py) | Hai mô hình cùng đọc và luật kết luận |
| 6 | [backend/app/khop_tin.py](backend/app/khop_tin.py) | Các chốt chặn trước khi nhận kết luận của AI |
| 7 | [evaluation/toan_bo.py](evaluation/toan_bo.py) | Chia dữ liệu theo bài báo, chuẩn bị mười mô hình |

## 3. Thư mục

| Thư mục | Nội dung |
|---|---|
| `backend/app/` | Lõi xử lý. Các tệp `api`, `tac_vu`, `kho`, `worker`, `dieu_phoi` là nhánh hàng đợi theo đặc tả ban đầu, bản trình diễn không đi qua nhánh này |
| `M03/` | Máy chủ cục bộ `demo.py`, lệnh kiểm thử `kiem_tra.py`, hai bảng số liệu mở |
| `M04/` | Trang web, bảng kết quả mười mô hình, dấu ghim trọng số |
| `evaluation/` | Huấn luyện, giao thức khóa trước khi đo (`giao_thuc_*.json`), kết quả tổng hợp (`ket_qua_*.json`) |
| `tests/` | Ca kiểm tự động |
| `TAI_NGUYEN/bao_cao/` | Bản nguồn của báo cáo và hình. Bản in là `BAO_CAO.pdf`, chỉ có trong gói nộp |

[Bản đồ tổng quan](BAN_DO/TONG_QUAN.md) dẫn tới các bản đồ theo mảng, trong đó [bản đồ vận hành](BAN_DO/VAN_HANH.md) liệt kê vai trò từng tệp mã. Một số đường dẫn trong bản đồ chỉ có trong kho gốc của nhóm.

## 4. Hợp đồng dữ liệu

Kiểu dữ liệu nội bộ nằm ở [backend/app/hop_dong.py](backend/app/hop_dong.py), kiểm bằng Pydantic.

| Kiểu | Trường chính | Ràng buộc đáng chú ý |
|---|---|---|
| `NewsDocument` | `normalized_text`, `blocks`, `scope`, `source_url` | `scope` ghi rõ đọc đủ hay chỉ đọc một phần |
| `Claim` | `original_text`, `normalized_claim`, `checkability_status`, `selected`, `warnings` | Giữ vị trí câu trong văn bản gốc. Trạng thái gồm `CHECKABLE`, `CONTEXT_REQUIRED`, `NON_CHECKABLE`, `UNSUPPORTED` |
| `Evidence` | `passage_text`, `source_id`, `passage_span` | Đoạn trích phải lấy từ nội dung đã đọc được |
| `Verification` | `probabilities`, `model_id`, `status` | Ba xác suất theo thứ tự SUPPORTED, REFUTED, NEI. Lỗi thì để trống, không tự gán NEI |

Hàm `kiem_tin.check(content, online=False)` trả một từ điển cho trang web:

| Trường | Ý nghĩa |
|---|---|
| `claims[].label` | Kết luận của hệ thống: `SUPPORTED`, `REFUTED`, `NEI` hoặc `UNASSESSED` khi chưa có nguồn. Các báo trái nhau thì ghi `NEI` kèm `conflict` |
| `claims[].model_label` | Riêng dự đoán của AI. Với số liệu thống kê, giá trị này chỉ để tham khảo |
| `claims[].evidence[]` | Đoạn dùng để kết luận, kèm `url`, `title`, `date`, `passage` |
| `claims[].confidence` | Độ chắc chắn của AI với cặp câu và đoạn |
| `content_score` | Điểm phần đã kiểm, luôn đi kèm `coverage`. Để trống khi không đủ căn cứ |
| `document_score` | Điểm toàn bài. Bản trình diễn luôn để trống vì chỉ kiểm được một phần bài |
| `warnings` | Phần bị bỏ qua, nguồn không đọc được |

## 5. Chạy trên máy đã cài

Máy dự án chạy Windows 11, Python 3.13, PyTorch 2.11 (CUDA 12.8), Transformers 5.27, GPU 8 GB. Mở `Mo-Kiem-Tin.cmd`, trình duyệt tự mở. Thêm `--offline` khi không có mạng.

Kiểm thử, chạy tại thư mục gốc:

```powershell
runtime\env\py\Scripts\python.exe -B -X utf8 M03\kiem_tra.py tests\test_quan_he_so.py
```

Bỏ tên tệp để chạy toàn bộ. Nhiều ca cần dữ liệu và trọng số bên dưới.

## 6. Phần không kèm trong gói mã

| Phần | Vị trí trên máy dự án | Lý do và cách có lại |
|---|---|---|
| Môi trường Python | `runtime/env/py` | Vài GB, tạo lại theo [M02/env/requirements.txt](M02/env/requirements.txt) |
| Trọng số PhoBERT đã huấn luyện | `runtime/`, dấu ghim ở [M04/mo_hinh.json](M04/mo_hinh.json) | Huấn luyện lại bằng `evaluation/toan_bo.py` |
| Trọng số mDeBERTa đọc báo | `runtime/mo-hinh-doc`, dấu ghim ở [M04/mo_hinh_doc.json](M04/mo_hinh_doc.json) | Huấn luyện lại bằng `evaluation/hoc_doan_tim.py` |
| Bộ dữ liệu ViFactCheck và kho 832 bài | `runtime/` | Nhóm không phát tán lại nội dung bài báo. Xin từ tác giả bộ dữ liệu |
| Chỉ mục địa chỉ bài của hai mươi trang | `runtime/bao` | Dựng lại bằng `backend/app/chi_muc_bao.py` |
| Khóa Tavily | Không bao giờ nằm trong mã | Người dùng tự nhập bằng `TAI_NGUYEN/lenh_mo/Mo-Nhap-Khoa-Tavily.cmd`. Thiếu khóa thì hệ thống dùng chỉ mục địa chỉ bài |

Vì vậy gói mã dùng để đọc và chấm. Nhóm có một gói chạy riêng, giải nén là dùng được trên Windows 64-bit và cần mạng để tìm bài. Gói đó dựng bằng `M04/dong_goi.py`, chưa thử trên máy ngoài nhóm.

## 7. Giới hạn

- Kết luận dựa trên đoạn báo tìm được. Một đoạn báo không đủ để khẳng định tin đúng ngoài đời.
- Nhiều câu trả về "chưa đủ bằng chứng". Nhóm chọn không kết luận thay vì đoán.
- Kiến thức phổ thông và quan hệ nhân quả có thể bị kết luận nhầm. Câu dự báo và câu ghép dài thường không có kết luận.
- Số liệu thống kê gồm tám chỉ tiêu của Việt Nam, năm 2019 đến 2024.
- Số đo và phân tích lỗi nằm ở chương 4 của [báo cáo](TAI_NGUYEN/bao_cao/bao_cao.md).
