# Bản đồ tổng quan DATTNT V2

Trang này chỉ dẫn đường. Chi tiết nằm ở năm bản đồ chuyên sâu, mỗi tệp được mô tả đúng một lần.

## 1. Bốn khu của dự án

```text
V2/
├─ Phần vận hành, giữ nguyên chỗ
│  ├─ backend/  M03/  M04/  tests/    mã sản phẩm, máy chủ, giao diện, ca kiểm
│  ├─ evaluation/  M02/               huấn luyện, đánh giá, dữ liệu, sổ quyết định
│  └─ runtime/                        môi trường, mô hình, dữ liệu, thí nghiệm khóa, ngoài Git
├─ THANH_PHAM/                        bản chính thức
│  ├─ goi_chay/  ma_nguon/            gói chạy được và gói mã nguồn
│  ├─ bao_cao/                        báo cáo in
│  ├─ bao_ve/                         tài liệu bảo vệ
│  └─ minh_chung/                     nghiệm thu, bàn giao
├─ TAI_NGUYEN/                        tủ tài nguyên, sản phẩm không đọc
│  ├─ bao_cao/                        bản nguồn báo cáo, hình, các bản in
│  ├─ tai_lieu/                       đặc tả, tiếp nhận, kế hoạch, RTM, cổng duyệt
│  ├─ nghien_cuu/                     gán nhãn, phép đo, kiểm thử, mốc khôi phục của các đợt cũ
│  ├─ dung_goi/                       bộ cài dùng khi dựng gói chạy
│  ├─ ai_agent/                       gói skill gốc, bàn giao cũ giữa các agent
│  ├─ lenh_mo/                        tệp mở phụ, nhập khóa và bật tắt Tavily
│  ├─ luu_tru/                        bản cũ còn giá trị tra cứu
│  ├─ co_the_bo/                      đủ căn cứ tạo lại được, chờ duyệt xóa
│  └─ to_chuc/                        nhật ký vị trí cũ và mới
├─ BAN_DO/                            trang này và năm bản đồ con
└─ Mo-Kiem-Tin.cmd, README.md, AGENTS.md, PROJECT_STATE.md
```

| Khu | Quy tắc |
|---|---|
| Phần vận hành | Mã đọc theo đường dẫn. Không dời, không đổi tên. Kết quả trong `evaluation` đã khóa, chỉ đọc |
| [THANH_PHAM](../THANH_PHAM/README.md) | Chỉ chứa bản đã kiểm. Bản nháp không vào đây |
| [TAI_NGUYEN](../TAI_NGUYEN/README.md) | Mọi thứ không tham gia vận hành |
| `BAN_DO` | Chỉ dẫn đường, không chép lại nội dung |
| `.agents`, `.claude`, `AGENTS.md`, `PROJECT_STATE.md` | Công cụ agent tự tìm theo vị trí này nên phải ở gốc |

### `runtime` còn 18 mục

| Nhóm | Mục | Vì sao ở đây |
|---|---|---|
| Sản phẩm đọc khi chạy | `env`, `access`, `bao`, `f09`, `kho-bao`, `lab`, `mo-hinh`, `mo-hinh-doc`, `v1` | Xem [bản đồ vận hành, mục 2](VAN_HANH.md) |
| Lệnh thử M03 | `m03` | Cơ sở dữ liệu giả lập của `M03/chay.py` |
| Thí nghiệm khóa | `data`, `dual-v1`, `phan_xu`, `huan-luyen-H19`, `huan-luyen-H25`, `xlmr-H27`, `test-H28`, `hoc-doan-H31` | Mã đọc chúng bị khóa băm trong giao thức H25, H27, H28, H31. Dời là phải sửa mã đã khóa |

## 2. Đang cần gì thì mở bản đồ nào

| Việc | Mở | Kiểm bằng |
|---|---|---|
| Chạy sản phẩm, xem module | [Vận hành, mục 1–3](VAN_HANH.md) | `Mo-Kiem-Tin.cmd --offline` |
| Kết quả sai, sửa lỗi, thêm chức năng | [Vận hành, mục 4](VAN_HANH.md#4-tra-cứu-khi-có-lỗi) | `runtime/env/py/Scripts/python.exe -B -X utf8 M03/kiem_tra.py <tệp kiểm>` |
| Truy một con số, dữ liệu, mô hình | [Tài nguyên và thực nghiệm](THUC_NGHIEM.md) | `runtime/env/py/Scripts/python.exe -I -B -X utf8 M04/doi_chieu.py` |
| Báo cáo, đặc tả, minh chứng, thành phẩm | [Tài liệu và thành phẩm](TAI_LIEU.md) | `kiem_lien_ket.py` |
| Mở phiên, chọn skill, giao agent, phục hồi | [AI Agent](AI_AGENT.md) | `git status`, mốc mới nhất |
| Đồ cũ, bản trùng, thứ có thể xóa | [Lưu trữ](LUU_TRU.md) | `kiem_ke.py --trung 5` |

## 3. Danh mục

Vai trò: RUN và TOOL để chạy, VERIFY để kiểm, SPEC và MANAGE là yêu cầu và quản lý, EXP và DATA là thí nghiệm và đầu vào, REPORT là báo cáo, ARTIFACT là bằng chứng cần giữ, GENERATED sinh lại được, MAP là bản đồ con.

<!-- map:begin -->
- [BAN_DO/VAN_HANH.md](<VAN_HANH.md>) — [MAP] Sản phẩm: điểm chạy, module, dữ liệu bắt buộc, tra lỗi, vùng ảnh hưởng.
- [BAN_DO/THUC_NGHIEM.md](<THUC_NGHIEM.md>) — [MAP] Dữ liệu, mô hình, giao thức, kết quả và kho ngoài Git.
- [BAN_DO/TAI_LIEU.md](<TAI_LIEU.md>) — [MAP] Báo cáo, đặc tả, truy vết, minh chứng kiểm thử.
- [BAN_DO/AI_AGENT.md](<AI_AGENT.md>) — [MAP] Thứ tự đọc, chọn skill, hồ sơ và mốc khôi phục.
- [BAN_DO/LUU_TRU.md](<LUU_TRU.md>) — [MAP] Đồ lưu trữ, đề xuất xóa, thứ phải giữ và lý do.
- [TAI_NGUYEN/README.md](<../TAI_NGUYEN/README.md>) — [MANAGE] Quy tắc của từng ngăn trong tủ tài nguyên.
- [TAI_NGUYEN/to_chuc/nhat_ky.json](<../TAI_NGUYEN/to_chuc/nhat_ky.json>) — [ARTIFACT] Vị trí cũ và mới, lý do, mã băm của 188 mục đã dời. Dùng để đảo ngược.
<!-- map:end -->

## 4. Bảo trì

- Thêm tệp hoặc đổi vai trò thì sửa đúng một dòng ở bản đồ con tương ứng. Kiểm bằng `python -I -B -X utf8 .agents/skills/tu-project-layout/scripts/check_map.py --root . --all-tracked`.
- Gốc kho chỉ giữ sáu tệp: `Mo-Kiem-Tin.cmd`, `README.md`, `AGENTS.md`, `PROJECT_STATE.md` và hai tệp cấu hình Git. Tệp mới không đặt ở gốc.
- Dời tệp thì dùng `.agents/skills/tu-project-stewardship/scripts/sap_xep.py`, không dời tay. Công cụ từ chối khi mã còn nhắc tới tệp.
- Bộ kiểm chỉ xác nhận đường dẫn. Ý nghĩa mô tả vẫn phải đối chiếu với mã.
- Hồ sơ cá nhân (`TAI_NGUYEN/nghien_cuu/kiem_thu/m03/kiem-H17/Cam_Ket.pdf`, phiếu người chấm) không đưa vào Git, log hoặc gói.
