# Chạy dự án từ kho này

Kho chứa mã, giao diện, bảng số liệu mở, ca kiểm và cấu hình. Trọng số mô hình, chỉ mục bài báo, Python và Java không nằm trong Git vì quá lớn. Chúng đều ở trong thư mục `runtime` của gói chạy `KiemTin-Nhom23.zip` do nhóm giữ.

## Cách nhanh, Windows 64-bit

1. Tải kho này về một đường dẫn ngắn, không dấu, ví dụ `D:\KiemTin`.
2. Giải nén gói chạy, chép nguyên thư mục `runtime` của nó vào gốc kho.
3. Mở PowerShell ở gốc kho rồi chạy:

```powershell
$env:PATH = "$PWD\runtime\java\bin;$env:PATH"; .\runtime\python\python.exe -I -X utf8 M03\demo.py --m04
```

Trình duyệt tự mở. Thêm `--offline` khi không có mạng. `Mo-Kiem-Tin.cmd` trong kho dành cho máy của nhóm, nó tìm Python ở `runtime\env\py`.

## Tự dựng môi trường

1. Cài Python 3.13 và JDK 21, tạo môi trường tại `runtime\env\py`, cài theo `M02\env\requirements.txt`.
2. Lấy `runtime\mo-hinh`, `mo-hinh-doc`, `lab\nli`, `f09\vnc`, `env\hf-auth`, `kho-bao` và `bao` từ gói chạy. Dấu ghim nằm ở `M04\mo_hinh.json`, `M04\mo_hinh_doc.json`, `M02\lab\nli.json`. Sai dấu thì chương trình không nạp.
3. Chỉ mục bài báo dựng lại được bằng `backend\app\chi_muc_bao.py`, cần mạng.

Thiếu `runtime` thì vẫn đọc được mã và chạy phần lớn ca kiểm. Đo ngày 27/12/2026 trên bản này: 904 ca đạt, 28 ca hỏng hoặc lỗi vì cần kho bài, trọng số hoặc dữ liệu không kèm.

## Không có trong kho

- Bài báo và nhãn ViFactCheck. Xin từ tác giả bộ dữ liệu.
- Khóa Tavily. Nhập khóa riêng bằng `TAI_NGUYEN\lenh_mo\Mo-Nhap-Khoa-Tavily.cmd`, không bắt buộc.
- Đặc tả, phiếu người chấm, báo cáo và hồ sơ nội bộ của nhóm. Một số liên kết trong tài liệu trỏ tới các phần này nên không mở được.
