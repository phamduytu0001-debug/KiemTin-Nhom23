# M04 · Kiểm Tin số 7

## Tách ý, bài gần nhất và Tavily · H30 · 25/12/2026

Câu ghép được tìm và kết luận theo từng ý. Khi chưa đủ căn cứ, trang hiện **Bài gần nhất đã đọc**, không gán nhãn. Muốn tìm thêm qua Tavily, chạy `.\Mo-Nhap-Khoa-Tavily.cmd` rồi tự nhập khóa: sao chép khóa, quay lại cửa sổ và nhấn Enter, hoặc dán bằng Ctrl+V. Khóa được mã hóa cho tài khoản Windows hiện tại ở `runtime/access/tavily.dpapi`, ngoài Git. Xóa bằng `.\Mo-Nhap-Khoa-Tavily.cmd --xoa`. Hệ thống tự dừng ở 950 lượt mỗi tháng, đếm trên máy, và nhớ kết quả ba ngày để chạy lại cùng câu không tốn lượt. Giữ tắt Pay-as-you-go trên trang Tavily. Số đo ở [kết quả H30](../evaluation/ket_qua_h30.json).

## Tra cứu trực tuyến và nhận báo bất kỳ · H29 · 25/12/2026

Chạy `.\Mo-Kiem-Tin.cmd`, bật **Tra cứu trực tuyến**, nhập câu bất kỳ hoặc dán địa chỉ một bài báo công khai. Hệ thống tìm trên hai mươi trang báo và trang chính thức, đọc tối đa mười hai trang mỗi câu, rồi PhoBERT, mDeBERTa và phép kiểm số, tên, ngày cùng quyết định nhãn. Mỗi câu hiện một nguồn chính và mục **Các báo khác đã đọc**. Trang báo không nhận câu của bạn. Wikipedia chỉ nhận từ khóa khi không báo nào có bài phù hợp. Số đo và giới hạn ở [kết quả H29](../evaluation/ket_qua_h29.json) và [bộ bảo vệ](../THANH_PHAM/bao_ve/BAO_VE.md).

## Kiểm tin tức bằng kho báo trên máy · 25/12/2026

Chạy `.\Mo-Kiem-Tin.cmd --offline`, chọn ví dụ **Tin tức đúng và sai** rồi bấm **Kiểm chứng**. Câu có chỉ tiêu, năm và số được đối chiếu với World Bank. Câu khác được so với đoạn gần nhất trong 832 bài ViFactCheck trên máy, kết luận là dự đoán của PhoBERT-base (M09) do nhóm huấn luyện ở H25. Gói mô hình ở `runtime/mo-hinh/`, dấu ghim ở [mo_hinh.json](mo_hinh.json). Nếu thiếu gói, chạy `evaluation/kiem_kho_bao.py --cai`. Bước tách từ dùng một tiến trình Java, nên máy cần có Java. Phần suy luận trong `backend/app/phobert_demo.py` khớp nhãn 705/705 với lúc huấn luyện, xác suất lệch tối đa 4,2e-6. Không đủ liên quan thì báo chưa kiểm chứng. Điểm nội dung chỉ tính phần đã kiểm, không phải điểm toàn bài. Kịch bản, hỏi đáp và số cần nhớ ở [bộ bảo vệ](../THANH_PHAM/bao_ve/BAO_VE.md).

## H24 · 25/12/2026 · Kịch bản một nút và chế độ ngoại tuyến

Từ V2 chạy `.\Mo-Kiem-Tin.cmd --offline`. Bấm **Thử cặp câu trên / dưới**, rồi **Kiểm chứng** hoặc Ctrl+Enter. Nút chỉ điền hai câu của kịch bản H22 bên dưới, không tự chạy. Bảng **Đối chiếu số liệu và dự đoán AI** đặt hai cách đọc cạnh nhau, dự đoán khác kết quả đối chiếu được tô đỏ. Bảng lấy nhãn từ lượt chạy thật và chỉ hiện khi có ít nhất hai câu đủ cả hai kết quả.

`--offline` khóa tra cứu trực tuyến và URL ở máy chủ, không cho thư viện mô hình tải từ mạng. Mở tệp cmd không kèm tham số thì giữ cách chạy cũ. Khi đóng, máy chủ chờ bước đang chạy dừng an toàn. Nếu AI không nạp được, thiếu bộ nhớ hoặc cặp quá dài, trang báo đúng lý do và vẫn đối chiếu số khi đủ căn cứ.

Tại 2a7e625, 468/468 ca M03 đạt. Chrome cục bộ 1280, 1024, 768, 375 và 320 px không lỗi JavaScript, không gọi ra ngoài. Lượt đầu nạp mô hình mất khoảng 9 giây trên máy dự án. Chứng cứ tại `TAI_NGUYEN/nghien_cuu/kiem_thu/m04/H24/`. Chưa thử với người dùng thực và chưa chạy trên máy khác.

## Trình diễn khi bảo vệ · H22

Mở [Kiểm Tin](../Mo-Kiem-Tin.cmd), chọn văn bản và dán cùng lúc hai câu sau, sau đó bấm **Kiểm chứng**.

> Dân số của Việt Nam năm 2019 trên 97,5 triệu người. Dân số của Việt Nam năm 2019 dưới 97,5 triệu người.

Đối chiếu với số liệu World Bank 97,174 triệu người. Câu đầu **Bác bỏ**, câu sau **Ủng hộ**. Mở **Dự đoán của mô hình** ở từng câu. Trong lần kiểm trên máy dự án, AI gợi ý ngược cả hai lần. Chính phép so sánh số quyết định kết luận ở đây. Chuyển qua **Mô hình** để minh họa các lỗi theo lớp của 10 mô hình đã học ở lượt khác. Giữ nguyên giới hạn thử nghiệm trong phần trả lời hội đồng.

Hai câu đầu theo thứ tự bộ WDI-H22-v1, kiểm cùng lúc trên Chrome cục bộ, không gọi ngoài. [Ảnh kiểm tra](../TAI_NGUYEN/nghien_cuu/kiem_thu/m04/H22/demo.png) · [Kết quả 96 câu](../evaluation/HUAN_LUYEN.md).

## H22 · 25/12/2026 · Trình diễn lỗi của từng mô hình

Mở [Kiểm Tin](../Mo-Kiem-Tin.cmd) → **Mô hình** → **Danh mục thực nghiệm**. Chọn độ đo rồi chọn thanh của mô hình. Khi bảo vệ, có thể chọn **F1 Macro** và giữ M09 đang chọn sẵn. Đọc hàng **Bác bỏ** của ma trận theo chiều ngang. Trang mở sẵn thẻ **Kiểm tra cuối**. Trong 469 cặp, 386 cặp đoán đúng, 59 cặp bị đoán là ủng hộ, 24 cặp bị đoán là chưa đủ thông tin. Chuyển sang M10 để thấy mọi dự đoán của lượt H25 rơi vào lớp ủng hộ. Mở **Chỉ số từng lớp và thông tin mô hình** để xem từng tỷ lệ, nguyên lý, thiết bị và dấu gói tương ứng. Thẻ **Phát triển** giữ kết quả dùng khi chọn mô hình.

Chọn thanh chỉ đổi nội dung đang xem, không đổi mô hình của demo. Từ V2 chạy `runtime/env/py/Scripts/python.exe -I -B -X utf8 M04/doi_chieu.py` để kiểm phần số liệu nhúng với [kết quả phát triển](../evaluation/ket_qua_h25.json) và [kết quả kiểm tra](../evaluation/ket_qua_h28.json). Thêm `--ghi` để tái tạo riêng các hằng tổng hợp từ hai hồ sơ đó. Không đưa văn bản hay dự đoán từng cặp vào trang.

Đã kiểm qua `M03/kiem_tra.py` với năm tệp `tests/test_{giao_dien_m04,h20,may_chu_demo,nli_demo,url_demo}.py` đạt 52/52, chạy lại bảy ca giao diện sau khi thêm diễn giải và cuộn trên màn hình nhỏ đạt 7/7. Chrome cục bộ 1280, 768, 375 và 320 px đối chiếu 50 giá trị bảng, 50 nhãn và chiều dài thanh, 90 ô ma trận, 30 trung bình theo lớp và 10 dấu gói, không lỗi JavaScript, không gọi ra ngoài. Bằng chứng và kịch bản tại `TAI_NGUYEN/nghien_cuu/kiem_thu/m04/H22/`. Chưa thử với người dùng thực, chưa đo độc lập hay nghiệm thu hệ thống.

## H20 · 25/12/2026 · Kết quả đo trên 9 cặp phát triển

Mở [Kiểm Tin](../Mo-Kiem-Tin.cmd), chọn **Mô hình**, mở **Danh mục thực nghiệm**. Thẻ **Phát triển · 9 cặp** có 50 giá trị từ [lượt chạy H20](../evaluation/ket_qua_h20.json). Chọn từng mô hình dưới bảng để xem số đúng trên ba lớp. Thẻ **Test cuối** để trống. Mặc định xem kết quả Linear SVM, không đổi mô hình đang phục vụ demo. Không chuyển dữ liệu chấm cho trình duyệt. Đã kiểm 50 ô, đổi thẻ, số đúng theo lớp và bố cục 1280, 375, 320 px trong Chrome. Ảnh và biên bản trong `TAI_NGUYEN/nghien_cuu/gan_nhan/nhom-H20/`. Phần H19 bên dưới ghi trạng thái trước khi huấn luyện.

## H19 · 25/12/2026 · Bản trình diễn cục bộ

Mở [Mo-Kiem-Tin.cmd](../Mo-Kiem-Tin.cmd) và chọn **Kiểm nhiều câu**. Bấm **Kiểm chứng**. Theo dõi lúc nạp mô hình và phân tích. Nếu cần dừng, bấm hủy và chờ hệ thống xác nhận. Chỉ một lượt chạy tại một thời điểm. Có thể chạy lại với ví dụ khác.

- Mở từng câu, lọc theo trạng thái, so sánh số trong câu và số ở bằng chứng. Các câu ngoài năm câu ưu tiên vẫn hiển thị. Mẫu ba câu có hai câu đối chiếu được số liệu và một câu ngoài phạm vi. Phân biệt số câu được xử lý với số cặp mà AI dự đoán được.
- Chỉ tải TXT theo thao tác của người dùng khi kiểm văn bản có bằng chứng. Tải lại trang có thể lấy kết quả văn bản bằng mã phiên trên cùng tab, tối đa 5 phút trong RAM hoặc đến lượt mới. Nội dung từ URL chỉ chuyển một lần, không phục hồi hoặc tải TXT. Không bật tra cứu trực tuyến.
- Bảng mô hình có đủ 10 dòng × 5 chỉ số. Ô chưa có kết quả chính thức để trống. Dự đoán của mô hình tham chiếu tách khỏi bảng này.

Đã kiểm 55 trường hợp Python liên quan, chạy 13 thao tác Chrome trên các chiều rộng 320, 375, 768, 1280, 1920 px. Đã kiểm hủy, tải lại, ngắt truy vấn trạng thái lần đầu, lọc và tải TXT. Kịch bản URL dùng dữ liệu mô phỏng. Không có yêu cầu mạng ngoài hay lỗi JavaScript trong lượt kiểm. Chứng cứ tại `TAI_NGUYEN/nghien_cuu/kiem_thu/m04/H19/kiem-h19.json`. Chưa nghiệm thu M04.

Theo [H-17](../M02/dual/DECISIONS.md), M04 bắt đầu bằng giao diện phục vụ vận hành và demo. [GATE-03](../TAI_NGUYEN/tai_lieu/ho_so/GATE-03.md) vẫn chờ. Máy chủ nghe trên 127.0.0.1, chọn cổng tự động. Không gửi dữ liệu chấm hoặc đáp án pilot cho trình duyệt kiểm tin.

## Dùng trên máy dự án

1. Mở [Mo-Kiem-Tin.cmd](../Mo-Kiem-Tin.cmd). Máy cần có môi trường Python dự án. Không mở trực tiếp HTML. Dùng [Mo-Demo.cmd](../TAI_NGUYEN/lenh_mo/Mo-Demo.cmd) nếu muốn trở về giao diện H17.
2. Chọn **Kiểm nhiều câu**, bấm **Kiểm chứng** hoặc Ctrl+Enter. Chờ nạp mô hình cục bộ ở lượt đầu. Thử mở bằng chứng, đọc lý do làm tròn và so với dự đoán AI. Kịch bản trả một câu được ủng hộ, một câu bị bác bỏ và một câu ngoài kỳ số liệu.
3. Nếu cần kiểm bài được phép, chọn **Đường dẫn**, bật tra trực tuyến, nhập HTTPS hợp lệ và đọc phần trích rồi mới xác nhận. Mã xác nhận chỉ dùng một lần. Xem [nguồn, phạm vi và các lỗi đã gặp](../M03/README.md).
4. Xem **Mô hình** và mở **Danh mục thực nghiệm** để tra 10 mô hình bắt buộc. Không chọn mô hình chưa có trọng số và đánh giá được duyệt. Dừng máy chủ bằng Ctrl+C khi xong.

## Phạm vi S09 hiện tại

| Luồng | Đã làm đến H19 | Còn thiếu |
|---|---|---|
| UI01–02 | Văn bản, URL, xem trước và xác nhận, theo dõi giai đoạn và hủy trên máy chủ | Kiểm luồng URL thực đầu cuối trong điều kiện được phép |
| UI03 | Nhận định, bằng chứng và dự đoán từng câu, lọc, tải TXT văn bản và xem phạm vi đã xử lý | Tổng hợp độ tin cậy toàn bài, kiểm chứng đa chủ đề |
| UI04–05 | Điều hướng tới hướng dẫn và phương pháp | Kiểm mức hiểu với người dùng |
| UI06 | Thông tin mô hình đang chạy, bảng 10 mô hình và 5 chỉ số từ [giao thức](../evaluation/thuc_nghiem.py) | Kết quả chính thức 10 mô hình và điều kiện chọn mô hình |

Vẫn dùng mDeBERTa bổ sung và World Bank Việt Nam 2019–2024. Chưa triển khai Live toàn diện, chưa có điểm nghiệm thu. Mở M04 không thay đổi nhãn, luồng huấn luyện hoặc khóa test.

## Thiết kế và nguồn tham khảo

Tại dcd1b45, hồi quy bằng Python dự án `-I -B -X utf8 M03/kiem_tra.py --phuc-hoi` đạt 401/401, gồm 5 ca M04. Bản đầu thử Chrome ở 10 độ rộng từ 320 đến 1920 px, phóng bằng CSS 200%, ô trống, URL sai, xem trước giả lập và Ctrl+Enter chạy ví dụ 3 câu ngoại tuyến. Sau khi thêm danh mục 10 mô hình, thử lại bằng điểm vào `--m04 --no-browser` ở 375/768/1280/1920 px. Trang trả đúng 10 tên, không tràn ngang, không lỗi JavaScript, từ chối câu GDP thực sai phạm vi. Bằng chứng `TAI_NGUYEN/nghien_cuu/kiem_thu/m04/H18/kiem-mo.json`, các ảnh cùng thư mục và `TAI_NGUYEN/nghien_cuu/gan_nhan/nhom-H18/kiem/m03-dcd1b45.log`.

Hình Ronaldo số 7, sân bóng và áo thi đấu được vẽ tĩnh bằng SVG trong trang, không dùng ảnh hoặc phông từ xa. Tập trung vào ô nhập, tương phản, phím điều khiển, trạng thái đang chờ, lỗi và bố cục nhỏ. Không hàm ý người được minh họa xác nhận sản phẩm.

[unslop-anything của Erkam Yaman](https://github.com/erkamyaman/unslop-anything/tree/21f37a35c4c18e6cc42527b94d15b226e078547b/skills/unslop-anything) · MIT · REFERENCE_ONLY. Đã đọc tĩnh hướng dẫn và mục web tại revision này qua GitHub. Chỉ vận dụng nguyên tắc thiết kế và thử thao tác. Không cài đặt, không chạy trình cài hoặc bộ dò bên ngoài, không thêm phụ thuộc. Hạn chế kiểm thử gồm phản hồi URL giả lập trên M04, chưa nghiệm thu khả năng tiếp cận với trình đọc màn hình hoặc trên máy di động thật.
