# M03 · Lõi kiểm chứng DATTNT V2

## H20 · 25/12/2026 · Thực nghiệm C2-H20-v1

[H-20](../M02/dual/DECISIONS.md) cho phép 10 mô hình trên đúng dữ liệu nội bộ được duyệt. Lượt `CONTROLLED_DEV_ONLY-20261225T032634620110Z` từ 68c827c đã hoàn thành. [Dữ liệu tổng hợp](../evaluation/ket_qua_h20.json) và [mã kiểm](../evaluation/doi_chieu_h20.py). Đủ 90 dự đoán, 50 giá trị khớp khi tính lại từ xác suất, 10 ma trận nhầm lẫn và 10 checkpoint đã kiểm. Nhãn theo thứ tự ủng hộ, bác bỏ, chưa đủ thông tin. Hàng là tham chiếu, cột là dự đoán.

Linear SVM có 4/9 đúng và F1 macro 33,33%. Mô hình này nhận đúng 1/3 câu ủng hộ, 0/3 câu bác bỏ và 3/3 câu thiếu thông tin. Sáu mô hình M01, M02, M05, M08, M09, M10 chỉ dự đoán nhãn thiếu thông tin. Tất cả mô hình đều bỏ sót ít nhất một lớp trong các nhãn dự đoán. M07 chưa hội tụ sau 50 vòng. Phần học có 6/9 câu thiếu thông tin và chỉ 1 câu ủng hộ. Chưa đủ căn cứ quy lỗi cho một nguyên nhân, xếp hạng ổn định hoặc chọn triển khai. D216 chưa có mô hình nào được duyệt.

Không sửa mô hình, mẫu hoặc ngưỡng sau khi đo. D09 là tập phát triển đã tiếp xúc. Không so trực tiếp với H16, WDI hay điểm test cuối. Hệ thống demo giữ mô hình tham chiếu như trước.

## H19 · 25/12/2026

Tại 0c8af04, `runtime/env/py/Scripts/python.exe -I -B -X utf8 M03/kiem_tra.py --phuc-hoi` đạt 436/436. Có kiểm phục hồi và ánh xạ đường dẫn trước pytest. Ghi tại `TAI_NGUYEN/nghien_cuu/gan_nhan/nhom-H19/m03-0c8af04.log`. [Bản trình diễn số 7](../M04/README.md) dùng máy chủ cục bộ với tiến trình xử lý, hủy và giữ tạm kết quả văn bản. [Huấn luyện và đánh giá](../evaluation/HUAN_LUYEN.md) tách hẳn khỏi máy chủ. Không dùng kết quả thử kỹ thuật để chọn mô hình triển khai.

## Trình diễn H17 trên máy dự án

1. Mở [Mo-Demo.cmd](../TAI_NGUYEN/lenh_mo/Mo-Demo.cmd) tại V2. Dùng môi trường, dữ liệu và trọng số đã có trên máy. Máy chủ tự chọn cổng trên 127.0.0.1. Không cần bật tra cứu trực tuyến.
2. Bấm **Kiểm nhiều câu**, rồi **Kiểm chứng**. Lần thử thực tế đầu dùng CUDA mất 12,572 giây. Đối chiếu lạm phát 2023 khớp khi làm tròn, dân số 85 triệu khác nguồn, năm 2030 ngoài phạm vi. Mở dự đoán AI để xem trường hợp đồng ý hoặc khác kết luận theo số. Mỗi câu cần chỉ tiêu, năm, Việt Nam, con số và đơn vị. Không kết luận mức độ đúng của toàn bài.
3. Có thể thử câu mới như “GDP thực của Việt Nam năm 2024 là 476 tỷ USD.” Hệ thống từ chối vì chỉ có chuỗi USD theo giá hiện hành. Với số liệu công khai, bật tra cứu trực tuyến để lấy dữ kiện theo mã chỉ tiêu. Khi lỗi có cảnh báo và dùng bản ghim. Nếu thiếu trọng số, chỉ hiện đối chiếu số. Không sử dụng Tavily.
4. Với bài HTTPS được phép, chọn **Đường dẫn**, bật tra cứu và bấm **Đọc phần trích**. Kiểm tra văn bản trước khi tích xác nhận. Chỉ một phần trích trong RAM tối đa 5 phút. Mã dùng một lần. Dừng khi truy cập bị hạn chế hoặc thiếu ngữ cảnh. Chỉ dán văn bản có quyền sử dụng. Đóng máy chủ bằng Ctrl+C.

### Kiểm tích hợp

Mã tại 64615e3. Tệp bằng chứng trong `TAI_NGUYEN/nghien_cuu/kiem_thu/m03/kiem-H17/`. Chrome qua máy chủ cục bộ với Playwright, ảnh `demo.png` và `trinh-duyet.json` cho thấy ba kết quả, không lỗi JavaScript, không tràn ngang khi thử 1320 và 390 px. Chặn tên miền ngoài và mã dùng lại bằng HTTP 400. Xác nhận không đánh dấu không thể gửi. Từ chối GDP thực như dự kiến. Mất kết nối WDI và thiếu mô hình được kiểm riêng bằng lỗi mô phỏng.

* Lượt kiểm API World Bank trong môi trường hạn chế gặp lỗi DNS. Lượt được phép qua mạng ngoài đối chiếu SP.POP.TOTL trùng 6/6 năm, mốc dữ liệu 16/12/2026, lưu `kiem-wdi-online.json`. Chỉ tải mã chỉ tiêu, không gửi văn bản cho World Bank.
* [Báo Chính phủ](https://baochinhphu.vn/nen-kinh-te-phuc-hoi-tich-cuc-voi-muc-tang-gdp-uoc-dat-709-102250106095455418.htm) ban đầu bị từ chối do cấu trúc. Sau bổ sung đúng mẫu cho host này, lần đo cuối đọc một lần, 3.925 ký tự trong 17 khối. Không tách mệnh đề trước xác nhận, không tải lại khi xác nhận. 5 mệnh đề đã chọn đều ngoài khả năng so WDI, không chạy NLI. [Cục Thống kê](https://www.nso.gov.vn/du-lieu-va-so-lieu-thong-ke/2025/01/hop-bao-cong-bo-so-lieu-thong-ke-kinh-te-xa-hoi-quy-iv-va-nam-2024/) bị chặn do dấu hạn chế truy cập. Tệp `kiem-url.json` lưu thông số, không lưu bài. 1/2 URL đọc được, chưa chứng minh độ chính xác trên báo chí.
* Tại 64615e3, lệnh ghép cờ `--tb=short` với `--phuc-hoi` bị từ chối. Lần chỉ dùng cờ phục hồi phát hiện PDF riêng chưa nằm trong bản đồ. Giữ cả hai nhật ký. Tại e3628d9, đã tách hồ sơ cá nhân khỏi Git, kiểm riêng dấu hai bản. Chạy từ V2 `runtime\env\py\Scripts\python.exe -I -B -X utf8 M03/kiem_tra.py --phuc-hoi` đạt kiểm nguồn, bản đồ và 396/396 ca trong 22,95 giây kiểm thử. SQLite giữ 6 lượt MOCK cũ kết thúc có cảnh báo, không có lượt chờ. Xem `phuc-hoi-e3628d9.log`.

## H17 · 21/12/2026 · Kết quả giữ nguyên theo quy ước trước chạy

* **Dữ liệu thật, phép đo phát triển H16.** [Đối chiếu](../evaluation/doi_chieu_nli.py) dùng mDeBERTa phiên bản 8adb042 trên CUDA và cặp mệnh đề – bằng chứng gốc. 576 dòng, 104 nhóm đã dùng, một đầu vào vượt giới hạn 512 token. So với nhãn nguồn chưa duyệt, 424/575 khớp, Accuracy 73,74%, F1 macro 72,74%, Log Loss 1,427064. Chỉ nhận ra 93/201 REFUTED. Giữ riêng bốn dự đoán thay đổi so với bản cũ. Không suy rộng lên cả 576 hay tin ngoài Internet. Minh chứng `TAI_NGUYEN/nghien_cuu/kiem_thu/m03/kiem-H16/doi-chieu-nli-moi.json`, SHA-256 `b9fbaaf9e9836d862d3959011bcf7b602a2a13297b72120218a6f6053114c574`.
* **Chức năng H16.** [24 câu phát triển](../evaluation/ca_demo.json) tự tạo, ghim tại 3899a17. Đối chiếu số khớp 24/24, AI khớp 16/16 câu có số liệu, 8 câu từ chối. Giữ kết quả `TAI_NGUYEN/nghien_cuu/kiem_thu/m03/kiem-H16/ca-demo.json`. Không gộp với H17.
* **Bộ kiểm chức năng chính H17-v1.** Ghim [32 câu và quy tắc](../evaluation/wdi_h17.json) tại 142d1d8 trước khi chạy Python dự án `-I -B -X utf8 evaluation/kiem_wdi.py` ngoại tuyến. Cùng 8 chỉ tiêu World Bank, thay năm và tình huống so với H16. Có 12 câu dự kiến khớp, 12 khác nguồn và 8 ngoài phạm vi. Kiểm cả mã, năm, số gốc và quyết định. Đối chiếu số khớp 31/32 gồm 8/8 từ chối. AI khớp 14/24, trong đó 8/12 SUPPORTED và 6/12 REFUTED. Không thiếu dự đoán. Lưu lần đầu tại `TAI_NGUYEN/nghien_cuu/kiem_thu/m03/kiem-H17/wdi-v1.json`, SHA-256 `31b7cf8fe5b7066c9be3496000b20049c3ad41d446ffab1d31d9c80c7fe33d60`.
* **Lỗi ở nhãn kỳ vọng 6c.** Tỷ lệ dân số thành thị 2021 theo SP.URB.TOTL.IN.ZS là 36,6540656426603%. Làm tròn một chữ số cho 36,7% đúng như câu nhập. Cả hai cho SUPPORTED, tệp ghim ghi REFUTED. Giữ nguyên tệp, mẫu số và điểm gốc. Không dùng bộ này làm test độc lập, thay pilot báo chí hay xác nhận mô hình đủ chuẩn. Các cặp cùng chỉ tiêu có tương quan. NLI chưa hiệu chỉnh và chỉ hiển thị riêng.

## Sổ đối chiếu H15 tại e087f6b · 21/12/2026

Python 3.13 trên Windows từ V2, `runtime/env/py/Scripts/python.exe -I -B -X utf8 M03/kiem_tra.py --phuc-hoi`. Đạt 345/345 phép thử phần mềm M03 sau tích hợp, tăng 78 so với H14. Đã kiểm đối chiếu kho MOCK cũ còn 6 lượt kết thúc có cảnh báo, chi phí và khoản giữ của kho này bằng 0. Sổ Basic của nhà cung cấp tách riêng, còn 2 lượt chưa đối soát. Nhật ký riêng `TAI_NGUYEN/nghien_cuu/kiem_thu/m03/kiem-H15/phuc-hoi-e087f6b.log` có SHA-256 `A66ACB5EF08DD04615A9D07FDD2FE63BFD25E27172724FB02DE39D0D21BB78B0`.

| Cụm [RTM](../TAI_NGUYEN/tai_lieu/ho_so/RTM.md), nghĩa vụ liên quan | Thực thi và kiểm thử | Kỳ vọng và kết quả trong phạm vi đã chạy |
|---|---|---|
| S04@299, S04@917 · D45–48, TC-S04-01, 08, 10 | T02–03 · [screen_pool, _stat_checks, _origin_issues](../backend/app/doi_soat_nguon.py) · [ca thống kê và truy nguyên](../tests/test_doi_soat_nguon.py) | PASS trên dữ kiện giả. Chỉ đối chiếu đúng thuộc tính và đơn vị, không nâng hạng do dẫn vòng hay đích mơ hồ. |
| S08@303 · D178–180, DEP-21, TC-S08-14–17 | T03–04, T07 · [ModelRegistry](../backend/app/xac_minh.py) · [test_replay_queue_gpu_oom_and_reload](../tests/test_thuc_nghiem.py) | PASS với bộ nạp giả. Giữ dấu thiết bị, chỉ thử lại theo quyền với cùng checkpoint, không biến lỗi thành xác suất. |
| S08@164, S08@555 · D170–172, D206, TC-S08-10–13, 36 | T04, T07 · [Worker.session](../backend/app/worker.py), [checked_report](../backend/app/tac_vu.py) · [ca phục hồi](../tests/test_phat_lai.py) | PASS trên SQLite tạm. Một worker mỗi kho, giữ S01 và xác nhận, hủy hoặc ngắt không phát lại ngầm. |
| S08@574 · D207, DEP-20, TC-S08-25–27, 29 | T03–05, T07 · [Replay.open, View.public](../backend/app/phat_lai.py) · [API và CLI](../tests/test_phat_lai.py) | PASS trong kho tự tạo. Hiển thị REPLAY và ngày thu, không gọi Search. Chặn nhãn lạ, thay quyền, thay nguồn và sai dấu. Kiểm CLI qua tiến trình riêng tại 2c1be13. |

PASS chỉ mô tả các hành vi đã chạy ở trên. T06 trên mô hình, nguồn thật và benchmark-dev chuẩn còn BLOCKED. T08 chưa chạy. Các ca thiết kế trong ma trận ban đầu chưa được nghiệm thu theo nhóm chỉ vì có kiểm thử phần mềm. [Hồ sơ GATE-03](../TAI_NGUYEN/tai_lieu/ho_so/GATE-03.md).

## H15 · 21/12/2026 · REPLAY nội bộ, S04, S05 và S08

**Bổ sung sau 2c1be13.** S08 §§10–11, TC-S08-12–17, 25–27, 36. Một kho chỉ có một worker kể cả khi các bản chụp dùng tệp SQLite riêng. Lượt đang xử lý bị ngắt chuyển sang INTERRUPTED khi khởi động lại đúng hàng đợi. Không tự chạy lại. Quyền đọc bị rút thì trạng thái xử lý cũ vẫn còn, nhưng `report_available` chuyển thành false và API từ chối đọc nội dung. Trường `allow_internal_report` chỉ nhận giá trị JSON `true`. Thư viện mặc định coi 1 bằng true nên đã thêm kiểm tra trước chuyển kiểu.

Kiểm 11/11 ca thiết bị, khóa, gián đoạn và quyền đọc cùng 4/4 ca từ chối giá trị sai kiểu hoặc thiếu đồng ý. Dùng [danh mục thử M09](../tests/test_thuc_nghiem.py) trong SQLite tạm với bộ nạp giả, không có trọng số chính thức. Hết bộ nhớ GPU khi có phê duyệt thì chuyển cùng checkpoint sang CPU và giữ cảnh báo sau khi mở lại. Thiếu quyền thì giữ lỗi, không sinh nhãn, xác suất hay điểm. Đọc lại không gọi thêm mô hình. Nhật ký `TAI_NGUYEN/nghien_cuu/kiem_thu/m03/kiem-H15/worker.log` và `permit.log`. Các số kiểm riêng bên dưới gắn với mốc 2c1be13.

[Quyết định H-13](../M02/dual/DECISIONS.md) · S08-SCOPE-01, TC-S08-26, TC-S08-32, DEP-18–22. Từ V2 dùng Python `runtime/env/py/Scripts/python.exe` với `-I -B -X utf8`. Chỉ vận hành nội bộ trên dữ liệu được phép. Máy chủ giữ một bản chụp REPLAY ở `runtime/m03/ban_chup/<sha256>.json` và [Permit](../backend/app/phat_lai.py) ở `runtime/m03/phep_phat_lai/<sha256>.json`. Mã là SHA-256 của đúng byte bản chụp. Biên nhận phải khớp kho, quyền từng trang và thời hạn, cho phép xem báo cáo nội bộ. Đầu vào gồm văn bản và dấu phần trích hoặc bài URL đã lưu kèm quyền riêng. Không được lấy tài liệu pilot hay nhãn chuẩn để chạy. Bên vận hành chịu trách nhiệm cấp và bảo vệ hai thư mục. Dấu băm chỉ phát hiện sai khác.

| Thao tác | Tham số sau Python và các cờ trên |
|---|---|
| Khởi tạo lượt | `M03/chay.py phat-lai --ban-chup <sha256>` |
| Xem trạng thái, nội dung cần xác nhận | `M03/chay.py status <id> --ban-chup <sha256>` |
| Đồng ý sau khi xem đúng đoạn | `M03/chay.py confirm <id> --token <token> --ban-chup <sha256>` |
| Hủy khi đang chờ | `M03/chay.py cancel <id> --ban-chup <sha256>` |
| Đọc kết quả nội bộ | `M03/chay.py report <id> --ban-chup <sha256>` |

Mỗi mã có SQLite riêng dưới `phat_lai/`. Có thể dùng cùng `--phien-thu <mã>` cho mọi lệnh trong kho thử tách biệt `runtime/m03/kiem-<mã>/`. Lệnh tạo lượt và xác nhận gọi một lượt worker. Không tự chạy lại sau gián đoạn. CLI chưa nạp mô hình thật. API và worker phải nhận cùng cấu hình Replay từ máy chủ. Khi có mô hình, phải có registry và checkpoint được duyệt. Không tự chuyển sang MOCK hoặc LIVE.

Hàng đợi lưu cấu hình, dấu vết S01–S05, dự đoán và tổng hợp. Nội dung bài và bằng chứng nằm ở kho riêng. Mất dấu S01 hoặc sai biên nhận thì dừng trước S02. Khi đọc lại, hệ thống dựng lại các bước từ đúng kho, dùng dự đoán đã lưu, kiểm nhật ký và quyền hiện hành trước khi xuất. Bài URL thiếu xác minh toàn văn phải chờ xác nhận, luôn giữ phạm vi một phần.

**Bằng chứng giới hạn.** [41/41 kiểm thử](../tests/test_phat_lai.py) từ `M03/kiem_tra.py tests/test_phat_lai.py tests/test_tac_vu.py -x --tb=short` sau sửa, gồm 27 ca REPLAY và 14 ca hàng đợi. Kho URL tự tạo qua bốn lệnh riêng cho WAITING_USER rồi PARTIAL_RESULT, đủ 5 dấu bước, không gọi mạng, không tính điểm toàn bài. Thiếu mô hình thì S05 báo FAILED. Xem `TAI_NGUYEN/nghien_cuu/kiem_thu/m03/kiem-H15/replay-s08.log` và `cli.json`. Chưa có bài thực đã cấp quyền cho lần chạy này.

[S04](../backend/app/doi_soat_nguon.py) kiểm địa bàn, thời kỳ, đơn vị của số liệu dân số và thất nghiệp, xử lý dẫn vòng và nhiều nguồn cùng đích. [S05](../backend/app/xac_minh.py) chặn thiếu checkpoint, chỉ thử lại một lần trên CPU sau lỗi hết bộ nhớ GPU nếu cùng mô hình, adapter, checkpoint và có phê duyệt cùng bằng chứng chạy thử khớp. Ghi thiết bị thực tế và cảnh báo. H15b đã kiểm riêng 56 ca S04 cùng hồi quy liên quan S04–06. Đây là ca giả lập, chưa đo độ chính xác, mức dùng bộ nhớ hoặc thời gian trên thiết bị thật.

## H14 · 21/12/2026 · S08-SCOPE-01, TC-S08-32, S01 §§8–9, S03, S05–06

Kế thừa H13, [run_online](../backend/app/dieu_phoi.py) dừng ở PARTIAL. Nếu là URL, máy chủ có thể giữ bản đã trích bằng save_intake theo mã lượt. Chỉ sau khi người dùng xác nhận, máy chủ đối chiếu sự kiện và cấp [FreePermit](../backend/app/tim_truc_tuyen.py) với confirmation_sha256 tính từ mã lượt và NewsDocument đã xác nhận. Dùng confirmed và saved_intake để nối lại, giữ nguyên đoạn, kiểm quyền và thời gian theo [recheck_intake](../backend/app/nguon_html.py). Cần bên vận hành tin cậy đối chiếu sự kiện trước khi cấp quyền. Băm không xác thực chủ thể. Không có endpoint LIVE công khai hoặc quyền thật được cấp. Kết quả của một phần luôn giữ phạm vi và để trống điểm toàn bài.

Python M02 3.13 với `-I -B -X utf8`. Trước sửa, kiểm âm tại [test_tim_truc_tuyen](../tests/test_tim_truc_tuyen.py) trượt vì sai tên lỗi kỳ vọng, đã đối chiếu lại NEED_USER_ACTION với S02 và 0 truy vấn. Sau sửa, `M03/kiem_tra.py tests/test_tim_truc_tuyen.py tests/test_nguon_html.py tests/test_luong.py --tb=short` đạt 112/112. Hai ca nối lại hợp lệ dùng mạng giả, không tải lại URL. Sai lượt, dấu xác nhận, thời điểm, nội dung, quyền và phạm vi đều bị chặn. Toàn bộ `M03/kiem_tra.py tests --tb=short` đạt 267/267 ca, tăng 14 ca. [Quyết định H-11](../M02/dual/DECISIONS.md).

## H13 · 20/12/2026 · 2b52d1b và ab367c9 · S01–06, S08, DEP-18–22

Đã nối tải URL có kiểm quyền, hai truy vấn, hạn mức bằng SQLite, thẩm định nguồn, [danh mục mô hình](../backend/app/xac_minh.py) và S06 ở máy chủ. Chưa có phê duyệt Live, chưa thử kết nối thật. [Đối soát thực nghiệm](../evaluation/thuc_nghiem.py) với đầu vào trống có 10 dòng NOT_RUN, 5 độ đo trống mỗi dòng. D216 thiếu 4 lựa chọn, chưa có mô hình mặc định. Trước H14 có 253/253 ca kiểm M03 qua phuc-hoi.log.

Hồ sơ `TAI_NGUYEN/nghien_cuu/kiem_thu/m03/kiem-H13` tách khỏi SQLite gốc. Lệnh `M03/chay.py demo --phien-thu H13` tạo ANL9b1701cfce5e4f56a042f057e23b48bd, chấm 2/2, hai điểm 59. Lệnh partial rồi confirm đúng token cùng phiên tạo ANLdbefa214dbf74be3b4104a14a63f710d, WAITING_USER rồi 1/1, điểm phần 95, toàn bài null. Lệnh kho tạo ANLba11c7424aba4cd28eef693babb5bcdd, 0/1, 2 FAILED và 2 SKIPPED, không có điểm. Đã đối chiếu tệp demo, confirm, kho với tiền tố SHA-256 E7C6E2F3AE22EFBB, 1E0E873E33DB5C74, CD4D10F378121BB7. Hình 5.2 dùng ba đầu ra MOCK này. Khi chạy thử mới chọn mã phiên khác để bảo toàn hiện vật. Điểm mô phỏng chỉ kiểm hành vi phần mềm. Các phần dưới lưu lịch sử.

## H11 · 20/12/2026 · S05 §41–42, S06, S08 · Điểm dừng đổi model

[Biên xác minh](../backend/app/xac_minh.py) chuẩn hóa thứ tự SUPPORTED/REFUTED/NEI và kiểm model, checkpoint, hash đúng hai chuỗi, tính toàn vẹn và phân bố. Trường hợp bị S04 loại giữ SKIPPED, thiếu/lỗi model trả FAILED và null, không đưa nhãn chuẩn hay metadata vào predictor. MOCK dùng chung biên, giữ số giả định. [Điều phối kho](../backend/app/dieu_phoi.py) nối S01–04 vào Trace, biên S05 và S06; CLI `M03/chay.py kho` dùng fixture nội bộ hoặc bản cấp quyền theo cơ chế `nguon`. Chưa có checkpoint thật được duyệt nên A/B báo FAILED, C/D SKIPPED. Không dùng benchmark/pilot vào runtime.

46/46 test tập trung, 134/134 toàn bộ. Kiểm âm sai cặp, checkpoint, thứ tự nhãn, mất toàn vẹn, NaN, tổng sai. `TAI_NGUYEN/nghien_cuu/kiem_thu/m03/kiem-H11` lưu 5 kết quả: demo `ANL670bdb19dd4046438aff39f7e8fe841d` = 59; partial/confirm `ANLa64df838127d4fdebf19feb19f9570c2` = WAITING_USER rồi 95 điểm phần, toàn bài null; kho `ANLe2f57ef778494878890c3291e11978bf` = 0/1, 2 FAILED, 2 SKIPPED, 0 kết nối, null điểm. D55 fixture 4 claim, 3 có tham chiếu, 2/3 phục hồi trong nhóm quan sát. [GATE-03](../TAI_NGUYEN/tai_lieu/ho_so/GATE-03.md) đối chiếu từng điều kiện. Dừng theo quản lý, chưa Live hay checkpoint model thật.

## H10 · 20/12/2026 · H-03, S03 và S08 · Quyền từng trang khi phát lại

[ArchiveSearch](../backend/app/ban_chup.py) kiểm băm và biên nhận của cả kho. Mỗi trang có nội dung trong REPLAY cần thêm một PageGrant từ bên vận hành trong Grant.page_grants, cùng source_id, reference tương ứng permission_ref, final_url sau chuyển hướng, body_sha256, scope tương ứng COMPLETE/PARTIAL, valid_from và valid_until có múi giờ. Thời điểm lấy và dùng phải thuộc [valid_from, valid_until). Kiểm lại hạn khi truy vấn và lấy ứng viên. Không lấy quyền do bản chụp tự khai làm phê duyệt ngoài. Kho REPLAY cũ thiếu căn cứ theo trang bị chặn, không tự chuyển đổi. MOCK cũ giữ đường thử không cần cấp quyền thực. Biên nhận do bên vận hành kiểm soát, mô hình dữ liệu không xác thực chủ thể cấp quyền hay thay kiểm tra pháp lý.

[Kiểm](../tests/test_ban_chup.py) trên fixture ngoại tuyến, kể cả trang đổi URL, sai mã/băm/phạm vi, thiếu/thừa quyền, sai thời gian và một kết quả lặp hai lần cùng truy vấn. Từ V2, Python M02 chạy `-I -B -X utf8 M03/kiem_tra.py tests/test_ban_chup.py tests/test_doi_soat_nguon.py tests/test_luong.py` đạt 59/59. Không đọc dữ liệu pilot, không xác nhận có kho REPLAY bên ngoài đủ quyền.

## H7 · 20/12/2026 · từ ce72114 · S03.08, TC-S03-03/04, S04 §23–24, D53

[Truy hồi](../backend/app/truy_hoi.py) ghi từng cặp nguồn cùng cặp bài đầu vào và nguồn (left null). Chuẩn NFC chỉ dùng để so, giữ nguyên văn và vị trí. Tính TF-IDF cosine trên bài và kho đã đọc theo claim, kèm cờ trùng URL, trùng văn bản, thay đổi các số hoặc từ phủ định. Không nâng cờ từ khóa thành phân tích ngữ nghĩa. Bằng chứng trùng văn bản hoặc trùng URL được ghi dấu khi lọc. Chỉ giống từ vựng thì vẫn giữ, không tự nhận định phụ thuộc. Ngưỡng D53 còn chờ benchmark. [S04](../backend/app/doi_soat_nguon.py) đồng bộ mã nhóm của ứng viên sau thẩm định để theo đúng hợp đồng Trace.

[Kiểm S03](../tests/test_ban_chup.py) và [liên kết S04](../tests/test_doi_soat_nguon.py) cùng tests/test_luong.py đạt 52/52. Thử hai bản Unicode cùng nội dung giữ một đại diện. Đảo bên trả và bên nhận có cosine 1 nhưng giữ cả hai. Thay số và thêm phủ định bật cả hai cờ. CLI nguon trên bài MOCK H5 có 10 cặp so văn bản cho mỗi cách xếp, gồm cả đầu vào, khác với 6 cặp giữa 4 đoạn được đánh giá ở H6. Cùng xếp tầng P1/A, P2/B, P3/D, P4/C như trước. Chưa kiểm tỷ lệ báo nhầm thực địa.

## H6 · 20/12/2026 · từ f96bccb · S04 §24/38, S07 §22, S04-IND-01

[Bộ đo](../evaluation/kiem_dinh.py) nhận quan hệ từng cặp sau khi quan sát. Cố định SHA bản lưu dev, ID claim và hai vị trí đoạn (mã nguồn, đầu, cuối). Đảo đầu mút hoặc đổi xếp hạng không đổi cặp. Khóa bảng tham chiếu gồm cả lý do trước khi ghép. Đầu đo không truyền nhãn vào S03/S04. [Mẫu pilot hiện tại](../M02/benchmark/pilot.py) lưu dependency và lý do theo từng đoạn, thiếu khóa đối tượng so sánh riêng. Chỉ dùng cặp đã xác nhận rõ khi đối soát. Không suy từ mã nhóm, số URL hoặc trường relation của S05. Không cần đặt lại phiếu. Chưa có cặp chuẩn được nhóm duyệt.

Quy ước chẩn đoán trên ví dụ dev, chưa khóa cho benchmark. Precision và recall nhị phân chỉ dùng tham chiếu DEPENDENT và INDEPENDENCE_SUPPORTED. Báo riêng bảng đầy đủ, khớp chính xác UNKNOWN và số lần dự đoán độc lập khi chuẩn là UNKNOWN hoặc LIKELY_DEPENDENT. Thiếu đầu ra giữ ID, để trống chỉ số trọn tập. Mẫu số 0 trả null. Tỷ lệ truy vết lấy số đoạn có dấu vết, lý do và vị trí khớp trên số ứng viên, báo riêng lượt rỗng. Truy vết chưa chứng minh đúng ngữ nghĩa.

[3 ca thêm](../tests/test_kiem_dinh.py), lệnh `M03/kiem_tra.py tests/test_kiem_dinh.py tests/test_doi_soat_nguon.py` đạt 24/24. MOCK H5 có 6 cặp, hai cách xếp đều nhận diện 1 cặp cùng gốc, giữ 5 chưa rõ, truy vết 4/4. Không có cặp độc lập chuẩn trong ví dụ này. Ca lỗi riêng có precision, recall và khớp UNKNOWN đều 1/2, hai lần suy độc lập thiếu căn cứ. Python 3.13.7, gọi collect_screening trên offline_example (băm DEMO_SHA) 101 lần mỗi cách, bỏ lần đầu, lấy thứ hạng 50 và 95 trên 100 lần. Riêng screen_pool S04 mất 0,287/0,464 ms sau TF-IDF và 0,299/0,568 ms sau BM25. Chỉ đo lặp trên một claim giả, không gồm tìm kiếm, I/O, S05 hay API. Không dùng để chọn phương pháp hay công bố hiệu năng.

## H5 · 20/12/2026 · từ 6009941 · S04 §7–24, S04-IND-01, TC-S04-01–17 từng phần, D44/D53

[Đối soát S01–04](../backend/app/doi_soat_nguon.py), [quan hệ nguồn](../backend/app/tham_dinh.py), [lệnh ngoại tuyến](chay.py). Chạy `& .\runtime\env\py\Scripts\python.exe -I -B -X utf8 M03/chay.py nguon` từ V2. Không tham số dùng [bài tự tạo](../backend/app/mo_phong.py) trong bộ nhớ. Tách khỏi SQLite, API và kho phiếu. Kết quả gắn chế độ, cấu hình, băm bản chụp và biên nhận, hai bảng xếp hạng, vị trí nguyên văn, lý do, HC, EQ, tầng, nhóm và từng cặp phụ thuộc. Không in bài, URL, đoạn nguồn, thông tin quyền. Không chạy S05, không kết luận hoặc tính điểm S06.

Để đọc nguồn đã duyệt, thêm mã SHA-256 của tệp sau `nguon` và cấp TEXT nguyên văn qua stdin UTF-8 (kể cả xuống dòng). Mã định vị `runtime/m03/ban_chup/<sha256>.json` theo Capture và `runtime/m03/phep/<sha256>.json` theo Receipt. Chỉ dùng kho cục bộ tin cậy do người vận hành quản lý. Biên nhận xác nhận quyền cho đúng toàn bộ bản lưu, hạn, chế độ và danh mục tài liệu đã khảo sát. Biên nhận chưa có chữ ký, không nhận từ người tải bài. REPLAY chỉ dành cho bản thu thật có quyền, không biến bản giả thành dữ liệu thật bằng cách sửa mode. Chưa cấp biên nhận thật. Không mở đường Live.

Bản thử chỉ định tính được câu đơn về doanh thu, doanh số, lợi nhuận theo năm của công ty, đồng/triệu/tỷ đồng. Dùng xuất xứ trong biên nhận theo từng tài liệu, thực thể và vai trò. Tự công bố, chưa rõ nguồn, ngoài mẫu câu, thiếu thời gian hoặc còn ngữ cảnh ngoài đoạn đều không được nâng lên A/B. Năm công bố không thay năm áp dụng. Khác số tiền không làm mất căn cứ, khác chỉ tiêu hoặc kỳ rõ ràng bị loại. Chỉ dùng origin_url khi đã xác định tài liệu gốc của dữ kiện. Cùng gốc dùng chung nhóm, khác nhóm chưa xác nhận độc lập. Chưa giải quyết bí danh, hiệu lực phức tạp hay ngưỡng gần trùng D53.

[16 ca mới](../tests/test_doi_soat_nguon.py), chạy `M03/kiem_tra.py tests/test_doi_soat_nguon.py` và toàn bộ **119/119 đạt**. CLI MOCK (băm bắt đầu 8c48da50) có 1 claim, 2 truy vấn, 0 kết nối. Cả hai cách xếp giữ P1/A, P2/B chung gốc dù 350 tỷ khác 500 tỷ trong bài, P3/D sai năm, P4/C thiếu năm, P5 chỉ có metadata. Kết quả giả định, chưa suy ra độ chính xác hay quyền dùng nguồn thật.

## H4 · 20/12/2026 · từ 27a7f8e · S03 §3–6, TC-S03-01–13, S08 §24, DEP-01/03/22

[Đọc bản chụp](../backend/app/ban_chup.py) và [truy hồi](../backend/app/truy_hoi.py). Trước đây chỉ có tìm cục bộ. Nay kiểm bản lưu retrieval-1 theo băm đã duyệt riêng, phạm vi đầu vào, truy vấn S02, quyền và hạn dùng. Mỗi nguồn giữ mã, chuỗi URL, thời điểm, trạng thái và băm nội dung nếu được đọc. Tối đa 10 lượt kể cả thử lại, 5 kết quả/truy vấn, 5 lần đọc nguồn/claim và 25/lượt. Loại tự dẫn qua URL trung gian, trùng, snippet và nguồn chưa đọc. Hai cách xếp đoạn có cùng đầu vào. Trả NO_CAPTURE khi thiếu truy vấn. Không truy cập mạng để tìm bù.

[19 ca giả](../tests/test_ban_chup.py) qua `M03/kiem_tra.py tests/test_ban_chup.py`. Giữ 2 nguồn có văn bản trên 4 nguồn, đánh dấu METADATA_ONLY và TIMEOUT, từ chối sai băm, sai quyền, gắn lại nhãn chế độ và trộn đáp án. Ban đầu ca đoạn trích bị S02 chặn sớm, đã sửa cách dựng mẫu để thử đúng lớp. Tổng hồi quy 103/103 đạt. Băm xác nhận toàn vẹn trên danh mục được tin cậy. Người vận hành phải xác minh quyền và nguồn gốc trước khi lập biên nhận. basic02 không chứa nội dung từng bài và truy vấn, chưa đủ cho REPLAY thật. Không dùng kết quả này làm hiệu năng thực địa.

## H3 · 20/12/2026 · từ 2afd8e9 · S01 §10, S02 §8, S04 §38, S07 §28

[Kiểm định ngoại tuyến](../evaluation/kiem_dinh.py) dùng lại [bộ đo M02](../M02/benchmark/measures.py) và kết quả S01–02. Khóa SHA danh sách dev trước khi tính. Chỉ nhận các cặp ghép claim một-một đã xác nhận, chỉ số từ 0 trên các claim trừ NON_CHECKABLE. So khối văn bản theo số lần xuất hiện hoặc căn cứ ghép đã cho. Bài lỗi và thiếu vẫn trong mẫu số. Kiểm riêng thông tin tiêu đề URL, bảo toàn dữ kiện đầu vào, dữ kiện trong claim đã ghép và tỷ lệ tìm đủ claim quan trọng trong Top-5. Khi chưa đánh giá bảo toàn, trả null. Không tự coi trích ra được văn bản là thành công. Tách URL và TEXT.

Chẩn đoán S04 dùng lớp dương ELIGIBLE và âm REJECTED. Báo riêng tham chiếu CONDITIONAL, UNKNOWN và N/A ngoài mẫu số nhị phân. Dự đoán CONDITIONAL không được tính là đã loại đúng. Có ma trận A/B/C/D, macro bốn lớp (0 khi không có mẫu số, chỉ rõ lớp vắng), giữ ID thiếu và không trả chỉ số trọn tập nếu thiếu kết quả. Đây là quy ước chẩn đoán trên mẫu tự tạo, cần đối chiếu trước khi khóa giao thức thật.

[5 ca mới](../tests/test_kiem_dinh.py) qua `M03/kiem_tra.py tests/test_kiem_dinh.py`. S01 khớp 18/19 đoạn lấy được và 18/20 đoạn chuẩn. S02 đúng 8/9 đầu ra, 8/10 tham chiếu, F1 16/19, quan trọng 1/2. Thử 3 URL gồm 1 lỗi, 1 thiếu cho recall 1/3. S04 trên 100 cặp giả, precision 54/58, recall 54/60, loại đúng 36/40. Tổng kiểm M03 84/84 PASS. Không lấy phiếu của nhóm, không suy ra hiệu năng hay đạt gate từ bộ ví dụ. Chưa có đối chiếu ngữ nghĩa, quan hệ nguồn và độ trễ trên corpus thật.

## G8 · 19/12/2026 · từ 13f1bab · S03, S07 §28–30, D55

[Đo ngoại tuyến](../evaluation/truy_hoi.py) bằng `M03/kiem_tra.py --d55` với Python M02, [hai ca bổ sung](../tests/test_chi_so.py). **79/79 PASS** trên mẫu tự tạo. Hai cách xếp dùng chung [bộ chia, điểm và thứ tự](../backend/app/truy_hoi.py). Danh sách tham chiếu xác lập trước, không truyền cho hàm tìm kiếm hoặc thẩm định. Cả hai trả vị trí đầu đủ điều kiện lần lượt 1, 6, 8 và không có. Tách 1 ca thiếu chuẩn khỏi độ đo truy hồi. Trên 3 ca có chuẩn, Hit@5, Recall@5 trung bình và MRR@5 đều 1/3, Precision@5 là 1/15 gồm cả vị trí trống.

D55 chỉ đo sau Top-5 trên tài liệu đã đọc. N=4, N0=3 chưa có A/B, R=2 phục hồi, R/N0=2/3, R/N=2/4. Đọc thêm 5 đoạn, thêm 0 Search. Một lượt tại máy Windows, p50/p95 phần xếp và xét đầu, sau đó phần xét thêm (ms) tương ứng TF-IDF 0,2809/0,7103 và 0,0021/0,0077, BM25 0,2006/0,2643 và 0,0021/0,0055. Xét bằng quy tắc MOCK rất hẹp. Thời gian thay đổi theo máy, 4 tình huống cố ý đặt bằng chứng ở các hạng, không dùng để ước lượng hiệu quả, chi phí thực hay chọn thuật toán. Khi thiếu lượt xử lý, giữ ID và khóa tỷ lệ phục hồi trọn tập. N0 bằng 0 trả null cho R/N0. D55 chưa bật trong CORE.

**Tiếp tục theo phụ thuộc.** Trước số đo thật cần chuẩn tham chiếu đã duyệt, kiểm quyền nguồn và tách tập. Data Gate vẫn NEED_REMEDIATION, xem [bản C2](../M02/lab/DATA.md). Trước Live cần đối soát riêng dự phòng, triển khai và kiểm kết nối có kiểm soát. Không nâng trạng thái GATE-03 từ thử nghiệm MOCK.

## G7 · 19/12/2026 · từ 1228d02 · m03-g7-v1

**Đang thực hiện M03 theo G-01, chưa trình nghiệm thu GATE-03.** S01 §4–9, SEC-01–06, S03 §5, S08 §13/17/23. [Biên HTML](../backend/app/nguon_html.py) kiểm URL, toàn bộ địa chỉ cho sẵn, đích, chuyển hướng, MIME, 5 MB sau giải nén và 15 giây tổng trong kho mô phỏng. Chỉ nhận cấu trúc article hẹp, UTF-8 và nguồn được thử, dừng khi thiếu nội dung hoặc có dấu hiệu chặn. Giữ nguyên bản trích, phần đính chính cuối, URL đầu và cuối cùng thời gian giả lập. Dữ liệu nhập và biên nhận có thể chứa nội dung nội bộ, không đẩy runtime lên Git. [23 ca ngoại tuyến](../tests/test_nguon_html.py) và 2 ca kiểm mất artifact/sự kiện trong [tác vụ](../tests/test_tac_vu.py) đưa tổng lên **77/77 PASS**. Đã chạy CLI ANLa35eed9ee92840fd96c25441eff5529d, 2/2 và điểm giả lập 59. Chưa thử kết nối, bảo vệ DNS/TLS, thời gian thực, độ đủ và quyền từng website.

**Phục hồi.** Đối chiếu Git, diff, tiến trình và trạng thái nhóm trước. Từ V2 chạy dưới đây. Lệnh kiểm sổ M02, C2, bản đồ, SQLite sẵn có ở chế độ đọc và pytest trên dữ liệu giả. Không tự phát lại job. Cần bản sao runtime riêng để kiểm đầy đủ. Với thay đổi chưa lưu, chỉ kiểm phần liên quan sau khi xem diff.

~~~powershell
& .\runtime\env\py\Scripts\python.exe -I -B -X utf8 M03/kiem_tra.py --phuc-hoi
~~~

**Đối chiếu GATE-03.** Đã có đường chạy MOCK và bằng chứng kiểm logic, chưa nghiệm thu CORE. Tiếp theo đo S01–04, D55 và lỗi xuyên suốt trên dữ liệu đúng quyền. Chưa có benchmark người hoàn chỉnh. Chưa có mô hình đủ điều kiện D216, 10 artifact và bảng dev thật do chờ Data Gate. Chưa mở Live, đối soát từng lượt cũ còn thiếu. Chưa mở test cuối. Không dùng 77 kiểm thử thay 302 ca thiết kế. Không sửa giao diện ngoài phạm vi.

**G6 · 19/12/2026 · nền 5e0583f · m03-g6-v1.** S02 §4/Top-5, S03 §4–5, S04 §7–20. [Tách có giới hạn](../backend/app/van_ban.py) giữ nguồn, năm, dự kiến, chỉ tiêu độc lập và vị trí lặp. Không tách mẫu có phủ định hay điều kiện chưa xử lý được. [Truy hồi](../backend/app/truy_hoi.py) giữ năm trong truy vấn trung lập, loại URL trùng chuẩn hóa và nội dung trùng hệt, so hai cách xếp trên cùng kho và cửa sổ hai câu liền nhau trong đoạn. [Phân tầng S04](../backend/app/tham_dinh.py) dùng nhận xét HC/EQ được cung cấp, chặn điều kiện hỏng hoặc chưa xác định, chỉ cho B khi đủ phạm vi. Mức ánh xạ thử cần kiểm trên dev. Chưa có bộ suy diễn HC/EQ tự động cho nguồn thực. [Ba ca bổ sung](../tests/test_luong.py), 52/52 PASS. Lượt CLI mới ANLfcc48fe357c643a282e1f6b3b5919321 cho 59, ANL8184ad80e6fb4ea9bee165b9b11ce642 dừng WAITING_USER, qua xác nhận thử cho điểm phần 95 và toàn bài null. Đã đọc lại lượt G3 cấu hình cũ, giữ 59. Tất cả là số giả định, không phải kết quả đo trên tin thật.

**G4 · 19/12/2026 · nền 2a28428 · Q3–Q5.** S05 §35, S06@554/564, S07@262/399/411/413/441, S08@317. [Chỉ số ngoại tuyến](../evaluation/chi_so.py) · [kiểm độc lập](../tests/test_chi_so.py). 49/49 PASS. Cố định danh sách và SHA trước khi ghép. Đối chiếu scikit-learn trên 97 hàng giả, seed 20261219, 3 lớp cố định, argmax theo thứ tự, log tự nhiên chặn biên bằng epsilon float64, chia cho 0 trả 0 kèm cảnh báo. Thiếu dự đoán giữ ID và lỗi, để trống cả 5 chỉ số trọn tập. URL mô phỏng có 8 toàn bài, 9 phần trích, 2 lỗi, 1 thiếu. DSPR 8/20, TEXT riêng 0/1. Kiểm nhập tĩnh và không nhận nhãn trong request, chưa chứng minh không rò trên dữ liệu thực. S06 §54 thiếu tên khi mọi claim bị bác bỏ mà đều xác nhận không trọng tâm. Tạm trả nhận định null kèm cảnh báo rõ và giữ số học, không gọi hỗn hợp. Cần thống nhất mã trước khóa hợp đồng. Không đổi phương pháp.

## Chạy thử từ thư mục V2

~~~powershell
$py = '.\runtime\env\py\Scripts\python.exe'
& $py -I -B -X utf8 M03/chay.py demo
& $py -I -B -X utf8 M03/chay.py partial
~~~

- `demo` chạy bài giả định trong kho riêng, trả mã lượt và tóm tắt. `partial` dừng ở WAITING_USER. Xem nội dung rồi dùng `confirm <analysis_id> --token <token>` nếu đồng ý chỉ đánh giá phần trích, hoặc `cancel <analysis_id>`. Thay từ cuối `demo` bằng lệnh tương ứng. `status <analysis_id>` đọc lại trạng thái, `report <analysis_id>` đọc chuỗi căn cứ. `text` nhận văn bản UTF-8 từ stdin. Chỉ nhập mẫu nội bộ được phép lưu, không dùng dữ liệu bí mật.
- [Chương trình](chay.py) dùng FastAPI TestClient trong tiến trình, không mở cổng. [Worker](../backend/app/worker.py) Windows chạy riêng, nhận một lượt theo FIFO rồi dừng. Nếu còn QUEUED, dùng lệnh `worker` xử lý tiếp một lượt. Khi cần hủy, gọi từ cửa sổ thứ hai. Lượt gián đoạn không tự thử lại. Mỗi lệnh tạo mới có request_id mới. Tích hợp qua API cần dùng lại key khi nhấn trùng, đổi key khi chủ đích tạo lượt khác. Giới hạn thử 10 lượt đang chờ, tối đa một lượt RUNNING.
- SQLite tại `runtime/m03/mock.sqlite` ngoài Git lưu đầu vào đang chờ, nội dung chuẩn hóa, kết quả từng bước và biên nhận phạm vi. Dọn payload sau trạng thái cuối. Sự kiện ghi ID và tiến độ, không lưu toàn văn trong log. Mã băm giúp phát hiện sai lệch, không phải chữ ký. Chưa triển khai vòng đời xóa dữ liệu thật hoặc dịch vụ mạng. Chỉ sử dụng kho giả lập.
- **G3 · 19/12/2026 · nền 6e538bb · T01–03.** S08@164/205/241/275/303/317/331/345/372/394/417/555/574. [7 tuyến API](../backend/app/api.py) → [trạng thái](../backend/app/tac_vu.py) → [kho](../backend/app/kho.py) → [kiểm tác vụ](../tests/test_tac_vu.py) và [chi phí](../tests/test_chi_phi.py). 43/43 PASS gồm 12 ca bổ sung API/worker và 5 ca sổ chi phí. Child process thử thoát mã 12 sau S02 còn đúng hai artifact và giữ 60/100 giả định. Thử 12 yêu cầu cùng key, 6 tranh giữ 51/100, hủy ở ranh giới cuối, xác nhận phạm vi qua restart và báo cáo sai điểm dù sửa hash. Smoke 2 tiến trình `ANLb8f036034c2e4f60b011df9dafaf731e` trả COMPLETED_WITH_WARNING, 2/2, 59, MIXED_ACCURACY. Chưa mở cổng hay xác minh dịch vụ mạng. Hạn mức chi thực trong mã bằng 0. Chỉ ledger thử cho MOCK_SEARCH, tách khỏi các dự phòng Tavily cũ. Registry triển khai trống.

- **G2 · 19/12/2026 · nền 6c6b556 · T01–03.** S01@001/040/055/083/098/115, S02@001/033/041/067/091, S03@060/084/101, S04@093/187/255/363/413/581, S05@065/107/537, S08@104/128/574. [Nhận và tách TEXT](../backend/app/van_ban.py) → [TF-IDF và BM25 cùng kho](../backend/app/truy_hoi.py) → [nguồn, thẩm định và mô hình giả lập](../backend/app/mo_phong.py) → [điều phối](../backend/app/dieu_phoi.py) → [11 ca mới](../tests/test_luong.py). 26/26 PASS. Bài đảo Giả Lập có 2 nhận định, một được hỗ trợ và một bị bác bỏ, điểm thử 59. Tình huống 9 claim chỉ chọn 5, 0 được chấm. Đã thử bảo toàn nội dung và phạm vi, từ chối nhãn chuẩn, sai model và URL ngoài danh sách, lỗi cục bộ và nạp lại báo cáo. Tách câu theo quy tắc còn hạn chế với câu ghép. Chưa có trình tải web, chưa xác minh S04/S05 thật.

[Quyền thực hiện](../TAI_NGUYEN/tai_lieu/ho_so/GATE-02.md) · [Nguồn yêu cầu](../TAI_NGUYEN/tai_lieu/ho_so/RTM.md) · [Điều hướng](../BAN_DO/TONG_QUAN.md). Đợt G dùng dữ liệu giả định riêng, không mở nguồn benchmark, test hoặc cache AI. Không dùng kết quả MOCK để đánh giá tin thật.

## Sổ thực thi nối RTM

Các ID dẫn về nhóm dòng trong TAI_NGUYEN/tai_lieu/M01/trace. Chỉ kiểm đường mã ghi bên dưới. Chưa xác nhận ca nghiệm thu CORE toàn phần. Tại V2, dùng PowerShell với Python môi trường đã kiểm ở M02.

~~~powershell
& .\runtime\env\py\Scripts\python.exe -I -B -X utf8 M03/kiem_tra.py
~~~

- **G1 · 19/12/2026 · nền 250f13d · T01/T02/T03.** S08@241, S05@537, S06@147/200/233/266/309/330/367/395/417/443/486/524/554/672/883, Q3. [Hợp đồng](../backend/app/hop_dong.py) → [assess và report](../backend/app/tong_hop.py) → [15 ca pytest](../tests/test_tong_hop.py). PASS trên fixture. TC-S06-01–15, 17–21, 25–26, 31, 33–39 có đối chiếu từng phần. 95 và 5 cho A hai chiều, hai B có quan hệ độc lập cho 77, cùng nhóm hoặc UNKNOWN không đủ. Xung đột hai chiều không điểm. Giữ 61,25 với cảnh báo, 5/10 chỉ có điểm phần, 4/4 trên phần trích chưa có điểm toàn bài. Chưa đo tính đúng của phân tầng, xác suất hay rubric trên bài báo.
