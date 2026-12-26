# Huấn luyện và đánh giá mười mô hình xác minh từng cặp

## H25 · Toàn bộ ViFactCheck theo bài báo, đã huấn luyện, test đã chấm một lần

**Kết quả ngày 25/12/2026.** Lượt `CONTROLLED_DEV_ONLY-20261225T104619474964Z` đủ 10/10 mô hình trong 19 phút. [Bảng số](ket_qua_h25.json). M09 PhoBERT-base được chọn theo quy tắc đã khóa, F1 macro 0,8104, khoảng 95% 0,778–0,843, đúng 571/705. Thứ hai là M05, 0,5162. Baseline 0,1719. Bỏ 21 dòng HOLD_C, M09 đạt 0,8201. **M10 sụp khi học**, xác suất giống nhau trên mọi cặp, bằng baseline. Không học lại theo H25.

**Lượt bổ sung H27 cho M10.** [Giao thức](giao_thuc_h27.json) khóa trước, [kết quả](ket_qua_h27.json), công cụ [xlmr_h27.py](xlmr_h27.py). Trên 467 cặp tách từ phần học, cấu hình gốc đạt 0,1629, A đạt 0,7395, B đạt 0,7250. A học đủ 4.667 cặp trong 478 giây, dev F1 macro 0,7098, khoảng 95% 0,670–0,752, đúng 499/705. M09 cao hơn 0,066–0,135. Không thay kết quả H25 hay lựa chọn M09.

**Tập kiểm tra cuối H28.** [Giao thức](giao_thuc_h28.json), [kết quả](ket_qua_h28.json), công cụ [cham_test.py](cham_test.py). 1.446 cặp, loại 9 cặp không mã hóa trọn và 3 cặp gần trùng, chấm 1.434. M09 đạt F1 macro 0,8359, khoảng 95% 0,814–0,857. M10 lượt H27 đạt 0,7350, M03 đạt 0,5345, baseline 0,1721. Đã mở một lần, không dùng để chỉnh hay chọn lại.


[Quyết định H-25](../M02/dual/DECISIONS.md) và [giao thức](giao_thuc_h25.json). Gói `runtime/huan-luyen-H25/dau-vao/` có 4.667 cặp học, 360 hiệu chỉnh, 705 dev, tách theo bài báo, dùng nhãn nguồn và đoạn Evidence gốc. Test chưa mở. Từ V2, dùng Python dự án `-I -B -X utf8`.

| Lệnh | Tác dụng |
|---|---|
| `evaluation/toan_bo.py kiem` | Đối chiếu gói và mã với giao thức |
| `evaluation/toan_bo.py thu --model M10` | Đo thời gian, bộ nhớ, lưu và nạp lại trên mẫu nhỏ của phần học. Không chấm điểm, không dùng dev |
| `evaluation/toan_bo.py dung` | Dựng lại gói. Khác bản đã khóa thì dừng |
| `evaluation/toan_bo.py chay` | Huấn luyện đầy đủ theo kế hoạch ghim ở `APPROVED`. Đã chạy một lượt, không cần chạy lại |

Chạy thử ngày 25/12/2026 đạt 10/10, gồm cả lưu và nạp lại 705 cặp thử lấy từ phần học. Thời gian học dưới đây tính cả nạp mô hình.

| Mô hình | Cặp học thử | Giây | VRAM (GB) |
|---|---:|---:|---:|
| M01–M06 | 1.200 | 1,7–5,2 | CPU |
| M07 | 1.200 | 48,8 | CPU |
| M08 | 200 | 10,3 | 0,05 |
| M09 | 200 | 24,6 | 2,33 |
| M10 | 200 | 30,5 | 4,89 |

Lượt đầy đủ thực tế mất 19 phút. RAM đỉnh khi thử khoảng 3,1 GB. Số trên không nói lên chất lượng mô hình. Baseline, khoảng tin cậy theo nhóm bài và phép kiểm bỏ dòng HOLD_C tính bằng `evaluation/phan_tich_h25.py <thư mục lượt chạy> --ghi`.

**Kho báo và xác minh đầu cuối.** `evaluation/kiem_kho_bao.py --ghi` đo trên 705 câu dev với M09, ghi [ket_qua_kho_bao.json](ket_qua_kho_bao.json). Thêm `--mdeberta` để đo [mô hình tham chiếu](ket_qua_kho_bao_mdeberta.json). Đúng bài ở vị trí đầu 680/705. Cấu hình đang chạy trả lời 620/705 câu, M09 đúng 439, mDeBERTa đúng 415. M09 bác bỏ nhầm 71 câu, mDeBERTa 6 câu.

**Tra cứu trực tuyến H29.** Không huấn luyện. [Giao thức](giao_thuc_h29.json), [kết quả](ket_qua_h29.json), [60 câu tự viết](cau_tu_viet_h29.json). Tiêu đề và đoạn báo đã đọc không lưu vào Git. Quy tắc hai mô hình trên 705 câu dev kết luận 232 câu, đúng 194.

**Tách ý H30.** Không huấn luyện. [Giao thức](giao_thuc_h30.json) khóa tại a423acc, ba lần bổ sung ghi rõ lý do. [Kết quả](ket_qua_h30.json), [câu tự viết](cau_tu_viet_h30.json). Lần hai so cùng mã khi có và không có Tavily, khóa tại 140a6a2, 252 lượt miễn phí.

## H22 · Kết quả kiểm chức năng, không dùng chọn mô hình

Từ V2, dùng Python dự án `-I -B -X utf8 evaluation/phan_ung_h22.py` tại 504aed4. Lệnh dùng lại phần đã lưu khớp dấu. [Sổ kết quả](ket_qua_h22.json) cho 1.440 dự đoán có đủ năm độ đo và ma trận từng gói. Dữ liệu từng dòng nằm trong `TAI_NGUYEN/nghien_cuu/thu_nghiem/phan-ung-H22`. Đã đối chiếu xác suất với bộ đo độc lập trong `doi_chieu_h20.independent`, đủ 50 ô, 10 ma trận và ba số đếm trên từng mô hình. Các hàng và cột của ma trận theo thứ tự nhãn trong sổ, hàng là tham chiếu. Mẫu số của both, triple và unchanged là 48 nhóm.

M03 đúng 51/144 cặp, đổi nhãn ở 6/48 nhóm khi đảo chiều. Chín mô hình khác đúng 48/144 mỗi mô hình, không đổi nhãn khi đảo chiều. Không mô hình nào đúng cả hai câu trái chiều trong cùng nhóm. Bảy mô hình chỉ dự đoán NEI trên bộ này. Không quy nguyên nhân chỉ cho benchmark hay coi số câu là số quan sát độc lập.

Lượt demo `--demo` tại 52e3f53 ghi `TAI_NGUYEN/nghien_cuu/thu_nghiem/phan-ung-H22/demo.json`, SHA-256 `7dec6eeb0ebc8587c0006cf5bb1cb15079c954508f2b4c5de23577552367bc23`. Cả 96/96 câu cùng năm khớp bằng đối chiếu số. Mô hình tham chiếu mDeBERTa dự đoán 96/96 và đúng 51/96 (26/48 hỗ trợ, 25/48 bác bỏ). Câu và kết quả đều dựa trên cùng kho WDI, chỉ kiểm dịch vụ xử lý đúng dữ kiện đã lưu. Kết quả này không đo độ tin cậy nguồn, khả năng tìm kiếm Internet hay chất lượng xác minh bài báo.

## WDI-H22-v1 · Khóa quy tắc kiểm chức năng trước khi chạy

Lượt chức năng riêng sau phép thử 10 gói, trước khi chạy demo. Dùng `--demo` kiểm toàn bộ 96 câu đối nhau cùng năm, từng câu văn bản đầu vào qua dịch vụ ngoại tuyến. Chấm khớp khi có đúng một câu, một bằng chứng lưu cục bộ đúng phiên bản, chỉ tiêu, năm, số gốc và quyết định. Tính cả lỗi và ca không xử lý trong mẫu số. Ghi riêng số dự đoán và số khớp của mô hình tham chiếu. 48 ca còn lại yêu cầu giữ cố định đoạn khác năm, không thể áp tiêu chí đó cho demo tự tìm bằng chứng theo năm trong câu. Không so điểm hai giao thức như cùng đầu vào.

Nguồn duy nhất là [WDI Việt Nam](../M03/so_lieu_vn.json) có ghi công, giấy phép và ngày lấy trong tệp. Chuyển thành câu tiếng Việt có dấu phẩy thập phân. Dùng hết 8 chỉ tiêu × 6 năm 2019–2024 theo thứ tự trong tệp. Mỗi nhóm chỉ tiêu và năm có một bằng chứng số thực, hai phát biểu đối nhau về cùng ngưỡng và một câu về năm khác không được bằng chứng đề cập. Ngưỡng bằng phần nguyên của giá trị theo đơn vị trình bày cộng 0,5, nếu trùng thì cộng thêm 0,25. Đổi năm theo vòng sáu năm, giữ nguyên một trong hai phát biểu theo chẵn lẻ chỉ số nhóm. Nhãn NEI xét đúng đoạn đưa cho mô hình, không tra năm khác. Không dùng lại cặp giao cho A/B/C. Nhóm tự xây dựng tình huống kiểm kỹ thuật, không phải mẫu báo chí.

Giữ nguyên cả 144 cặp, 48 cặp mỗi nhãn và ba nhãn theo thứ tự H20. Nạp tuần tự mười gói đã khóa trên CPU, chỉ truyền hai đoạn văn bản. Báo năm độ đo như D09, ma trận, số nhóm đúng cả hai chiều và cả ba trường hợp, số nhóm không đổi dự đoán khi đảo chiều. Mốc đối chiếu luôn trả NEI đúng 48/144, không đúng trọn nhóm nào. Dự đoán thiếu hoặc không hợp lệ phải báo lỗi, không bỏ ca. Không chọn mô hình hoặc đặt ngưỡng theo kết quả, không dùng làm điểm độc lập. Kết quả chỉ mô tả phản ứng với mẫu câu và nguồn số liệu đã biết.

## Đã chạy · C2-H20-v1 · 25/12/2026

Quản lý đã duyệt [H-20](../M02/dual/DECISIONS.md) cho đúng 30 cặp nội bộ. Bản đề xuất mang cờ chưa duyệt được giữ làm lịch sử. Kế hoạch kích hoạt sau đó có SHA-256 `1d37814ca23feda9eed33c89d6929c369f72edd24334ebd6442dd1e80226f9c3`. Lượt duy nhất tại 68c827c dưới `runtime/huan-luyen-H19/CONTROLLED_DEV_ONLY-20261225T032634620110Z/`. Đã huấn luyện và đo 10/10, M01–07 trên CPU, M08–10 dùng CUDA. M09 và M10 dùng trọng số gốc. Không tái chạy để thay điểm. Test cuối chưa mở.

Kiểm lại mà không huấn luyện bằng `runtime/env/py/Scripts/python.exe -I -B -X utf8 evaluation/doi_chieu_h20.py`. [Bảng đã đối chiếu](ket_qua_h20.json) gồm 50 giá trị, ma trận và dấu tệp. Xem [giới hạn diễn giải](../M03/README.md). Các bước chuẩn bị bên dưới lưu vết quá trình, không yêu cầu thao tác lại.

## H20 · Chuẩn bị trên 39 cặp có quyền nội bộ

Đã tải hai tệp gốc từ đúng phiên bản [PhoBERT](https://huggingface.co/vinai/phobert-base/tree/ce23bbd954438fd5299906435183a8f9c93d009a) và [XLM-R](https://huggingface.co/FacebookAI/xlm-roberta-base/tree/e73636d4f797dec63c3081bb6ed5c7b0bb3f2089) vào hai thư mục riêng trong `runtime/huan-luyen-H19/dau-vao`. Nếu di chuyển máy, dùng tài khoản có quyền cho PhoBERT và kiểm [tên, kích thước và SHA-256](trong_so_h20.json) trước khi nạp. Không chuyển thông tin đăng nhập. Lệnh `evaluation/kiem_nen.py` kiểm encoder trên CPU bằng câu tự tạo, không huấn luyện.

N12, K18 và D09 là các phần đã được tách từ C2, tương ứng học, hiệu chỉnh và đo phát triển. Các mã này nói về số ứng viên. Chỉ cặp đạt VALID theo đúng phiên bản mới được đưa vào hồ sơ trình duyệt. D09 có 9 cặp từng được C xác minh trên dev, mỗi lớp 3 cặp, không đại diện cho tập test. Một dự đoán sai làm thay đổi Accuracy khoảng 11,11 điểm phần trăm trên tập này.

~~~powershell
$py = '.\runtime\env\py\Scripts\python.exe'
& $py -I -B -X utf8 evaluation/tiep_nhan_h20.py kiem
~~~

Lần đầu dựng hoặc kiểm thay đổi dùng `kiem-token`. Đã kiểm thành công 39/39 với từng bộ mã hóa, M09 từ 31 đến 168 token, M10 từ 41 đến 226 token. Kết quả cục bộ được ghim và mã hóa. Khi C đã hoàn tất cả hai bàn, dùng `de-xuat` để tạo hồ sơ mã hóa chỉ trên máy dự án. Chế độ `ghi-nhan` ghi thêm bản tổng hợp không có câu gốc. Không lệnh nào cấp PASS cho dữ liệu, chạy huấn luyện, đọc test hoặc đưa kết quả vào ứng dụng.

**H19 · Chạy thử được trên CPU. Chưa có kết quả huấn luyện chính thức.** Một mẫu gồm một phát biểu, một đoạn bằng chứng và nhãn quan hệ giữa hai đoạn. Mỗi mô hình nhận cùng văn bản, chỉ số và thứ tự nhãn `SUPPORTED`, `REFUTED`, `NEI`. Xác suất mô tả quan hệ trên cặp này. Khâu đánh giá độ tin cậy của cả bài thuộc S06.

Sau khi khóa hồ sơ, chạy `evaluation/ho_so_h20.py` để đối chiếu từng mã và dựng `TAI_NGUYEN/nghien_cuu/gan_nhan/nhom-H20/Ket-qua-H20.html` cùng `doi-chieu.json`. Dấu ba phần được tính từ đúng các cặp VALID đã khóa. Nếu được duyệt theo S07, đặt bản đã duyệt vào `TAI_NGUYEN/nghien_cuu/gan_nhan/nhom-H20/ke-hoach-da-duyet.json`, ghim SHA-256 theo mục dưới và chạy `evaluation/ho_so_h20.py ban-giao`. Lệnh từ chối nếu chưa có quyết định, thiếu lớp, thiếu số mẫu, sai phiên bản, sai dấu hoặc khác với gói đang có. Không có tham số dòng lệnh tự cấp quyền.

## Chạy thử từ Git root V2

Dùng PowerShell, môi trường [M02](../M02/env/README.md), JDK và các tệp bộ tách từ cục bộ đã kiểm dấu. Lệnh dưới tự tạo 15 hội hư cấu, mỗi hội ba cặp. Chín hội dành cho huấn luyện, ba hội cho hiệu chỉnh xác suất và ba hội cho đánh giá phát triển (dev). Không đọc hồ sơ chấm, nội dung báo, bộ ViFactCheck hay test cuối. Không tải tài nguyên.

~~~powershell
$py = '.\runtime\env\py\Scripts\python.exe'
& $py -I -B -X utf8 evaluation/huan_luyen.py thu
~~~

Mở thư mục cùng cấp với `ket-qua.json` trong đường dẫn vừa in. Mỗi lần tạo một thư mục mới dưới `runtime/huan-luyen-H19/`. Mã thoát 0 cho biết đã chạy đủ mười quy trình. Mã 1 cho biết có mô hình gặp lỗi. Mã 2 báo thiếu quyền hoặc đầu vào không hợp lệ. Xem `errors` và `warnings` trước khi đọc điểm.

* **`bang.csv`** có 10 dòng. Mỗi dòng ghi phạm vi, tên mô hình, tình trạng, số cặp dev và năm chỉ số. Lần thử luôn ghi `SYNTHETIC_ONLY`. Không chuyển gói này vào sổ nghiệm thu, bộ chọn mô hình hoặc bảng so sánh chính thức.
* **`ket-qua.json`** lưu kết quả và dấu SHA-256 để đối chiếu các tệp. Với từng mô hình, xem `evaluation` trong `models` của lần thử hoặc trong `attempts` của lần dev đã đối soát. Ma trận nhầm lẫn theo hàng nhãn chuẩn và cột dự đoán. Bảng từng lớp kèm số mẫu. Mất dự đoán thì giữ ID lỗi và mẫu số, để trống cả năm điểm chung.
* **`giao-thuc.json`** ghi thứ tự nhãn chuẩn theo ID, dấu cặp trước khi mã hóa, số lượng mỗi lớp, cấu hình chia và phạm vi. **`moi-truong.json`** ghi Python, phiên bản gói và dấu mã nguồn. Đối chiếu theo `input_summary_sha256` và `environment_lock_hash`.
* **`runs/<run_sha256>.json`** chứa cấu hình, seed 42, thời gian, thiết bị, tài nguyên, cảnh báo, dự đoán theo ID và dấu checkpoint. Gói **`checkpoints/<checkpoint_sha256>.bin`** là ZIP chứa mô hình và thông tin bộ mã hóa. Chương trình nạp lại tệp vừa tự tạo, đòi cùng nhãn và xác suất khớp trong sai số số học trước khi đóng gói. Không nạp tệp joblib của bên ngoài. Giữ đầu vào, checkpoint và kết quả trong kho nội bộ ngoài Git.

Đo bộ nhớ RAM theo mức đỉnh của tiến trình Python trên Windows đến khi dự đoán xong, không cộng tiến trình Java riêng. VRAM là bộ nhớ đỉnh PyTorch đã cấp phát nếu chạy CUDA. Thời gian bao gồm chi phí khởi tạo và có thể gồm tải thư viện cục bộ. Chưa dùng các số này để xếp hạng tốc độ.

## Mô hình đã chạy như thế nào

| Mã | Phương pháp | Đặc điểm cần kiểm |
|---|---|---|
| M01, M02 | Logistic Regression và Multinomial Naive Bayes | Xác suất gốc, đặc trưng không âm |
| M03 | Linear SVM | Khóa bộ mã hóa và SVM sau khi học trên train. Chỉ học phép đổi điểm thành xác suất Platt trên tập hiệu chỉnh tách nhóm theo QD04 |
| M04, M05 | Decision Tree và Random Forest | Thử rừng 12 cây. Cấu hình dev 100 cây |
| M06 | K-Nearest Neighbors | Năm láng giềng, khoảng cách cosine |
| M07 | Multi-Layer Perceptron | Hai lớp ẩn 16 và 8, giới hạn 12 vòng khi thử. Dev dùng 128 và 64, tối đa 50 vòng |
| M08 | BiLSTM | Hai nhánh dùng chung bộ mã hóa hai chiều. Từ vựng học từ train. Thử một vòng trên mạng thu nhỏ |
| M09 | PhoBERT-base | Tách từ tiếng Việt bằng VnCoreNLP, bộ mã hóa PhoBERT, tối đa 256 token cả cặp |
| M10 | XLM-RoBERTa-base | Bộ mã hóa XLM-R riêng, tối đa 512 token cả cặp |

M01–M07 dùng [PairFeatures](dac_trung.py). Bộ TF-IDF học tối đa 20.000 đặc trưng từ một hoặc hai đơn vị liền nhau, chỉ từ văn bản train. Với hai vectơ u và v cùng từ vựng, mô hình nhận u, v, trị tuyệt đối hiệu và tích từng phần tử. Giữ ma trận thưa để tiết kiệm RAM. ID, nguồn và nhãn không phải đặc trưng.

[M08–M10](mang.py) ghi số token, dấu chuỗi token, số token lạ và trạng thái cắt. M09–M10 từ chối vượt giới hạn, token lạ hoặc biến dạng không được phép. **Bản thử M09–M10 dùng bộ tách từ thật và mạng thu nhỏ một tầng với trọng số ngẫu nhiên.** Chỉ kiểm được luồng lan truyền, cập nhật tham số, lưu, nạp và dự đoán. Phải có trọng số gốc được quyền dùng để tinh chỉnh bản base. Không dùng điểm thử để chọn mô hình hoặc suy ra năng lực trên báo tiếng Việt.

## Đầu vào sau khi nhóm phê duyệt

[Data Gate](../M02/data/GATE.md) và [quyết định QD04, H-20](../M02/dual/DECISIONS.md) chi phối quyền huấn luyện. `APPROVED_PLAN_SHA256` trong [huan_luyen.py](huan_luyen.py) chỉ ghim đúng C2-H20-v1. Khi chưa duyệt, giá trị là `None`, hai lệnh `kiem-tra` và `chay-dev` dừng với `TRAINING_NOT_APPROVED` trước khi mở dữ liệu. Lệnh `mau` in kiểu dữ liệu, trường bắt buộc và danh sách mô hình.

~~~powershell
& $py -I -B -X utf8 evaluation/huan_luyen.py mau
~~~

Người giữ dữ liệu xuất một gói mới tại `runtime/huan-luyen-H19/dau-vao/` sau khi xác minh quyền, nhãn của đúng hai chuỗi, cụm nguồn và đối chiếu gần trùng xuyên tài nguyên kể cả tập kín. Giữ hồ sơ nguồn, vị trí trích, quyết định loại và lịch sử sửa theo `pair_id` bên phía quản lý. Không đưa test, phiếu pilot, các dòng chờ quyền hoặc phần giải thích nhãn vào gói.

| Tệp trong gói riêng | Nội dung |
|---|---|
| `train.json`, `calibration.json`, `dev.json` | Mỗi tệp là một mảng JSON UTF-8. Mỗi phần tử có đúng bảy trường chuỗi trong ví dụ dưới. `split` phải trùng tên tệp bỏ đuôi |
| `M09/`, `M10/` | Mỗi thư mục có đúng một bản trọng số gốc tương ứng với revision của bộ mã hóa. Dùng `model.safetensors` hoặc `pytorch_model.bin` |
| `ke-hoach.json` | Kế hoạch phê duyệt tách biệt. Trường `dataset` là ViFactCheck. Kèm `dataset_version`, `evidence_mode`, `data_gate`, `data_approval_ref`, `training_approval_ref`, `split_approval_ref` và năm dấu `train_sha256`, `calibration_sha256`, `dev_sha256`, `M09_sha256`, `M10_sha256` của đúng byte tệp tương ứng |

Ví dụ một phần tử tự tạo để hiểu định dạng, chỉ dùng khi đọc hướng dẫn.

~~~json
{
  "pair_id": "SIM-0-0",
  "source_id": "SOURCE-0",
  "group_id": "GROUP-0",
  "split": "train",
  "claim": "Hội Hoa Sen quyên góp đúng 12 cuốn sách.",
  "evidence": "Hội Hoa Sen đã quyên góp 12 cuốn sách.",
  "label": "SUPPORTED"
}
~~~

Chương trình chặn phần chia sai, mã cặp lặp, cặp trùng, giao nguồn, giao cụm và trùng nguyên văn sau chuẩn hóa Unicode, hoa thường và khoảng trắng. Yêu cầu đủ ba lớp ở từng phần, tối thiểu năm dòng train cho KNN và ba dòng mỗi lớp trên tập hiệu chỉnh cho cấu hình scikit-learn hiện tại. Đây là điều kiện kỹ thuật. Nhóm vẫn đánh giá quy mô, quyền, ngữ nghĩa và giao gần trùng theo DG01–DG10.

Sau phê duyệt, đối chiếu mã SHA-256 của `ke-hoach.json` với sổ ngoài gói do quản lý chốt. Ghi đúng mã đã duyệt vào `APPROVED_PLAN_SHA256` trong một thay đổi có kiểm soát, kèm quyết định và phiên bản mã. Không có cờ dòng lệnh thay phê duyệt. Bản mới hoặc quyền thu hồi phải bỏ dấu cũ trước khi chạy.

~~~powershell
& $py -I -B -X utf8 evaluation/huan_luyen.py kiem-tra
if ($LASTEXITCODE -eq 0) {
    & $py -I -B -X utf8 evaluation/huan_luyen.py chay-dev
}
~~~

Chỉ bản dev có quyền tạo `manifest.json`. [Bộ đối soát](thuc_nghiem.py) kiểm dấu từng lượt và từng checkpoint, rồi chấm theo [chi_so.py](chi_so.py). Để đối soát lại, dùng lệnh sau với đường dẫn và dấu manifest trong sổ độc lập.

~~~powershell
& $py -I -B -X utf8 evaluation/thuc_nghiem.py --manifest $duongDanManifest --sha256 $maDaGhim
~~~

So sánh Accuracy, Precision Macro, Recall Macro, F1 Macro (cao hơn tốt hơn) và Log Loss (thấp hơn tốt hơn) theo S05 §§30–35 và S07 §28. Xem riêng Precision của SUPPORTED, Recall của REFUTED, lỗi và chất lượng xác suất. Không tự chọn mặc định. D216 cần tối thiểu bốn mô hình đủ điều kiện và một mặc định được duyệt. Mở test cuối cần quyết định và giao thức khóa riêng. Không có lệnh test cuối ở đây.

## Bằng chứng kỹ thuật H19

Lượt `SYNTHETIC_ONLY-20261224T185009411528Z` dùng 27 cặp train, 9 hiệu chỉnh và 9 dev tự tạo. Cả 10 mô hình chạy trên CPU, cho 90/90 dự đoán. Đối chiếu độc lập đủ 10 checkpoint và 50 ô chỉ số. M07 chạm giới hạn 12 vòng mà chưa hội tụ. Số kết quả huấn luyện chính thức vẫn là **0/10**.

* `ket-qua.json` có SHA-256 `c7978d4c37a6d867f799cbad321d7f504fd2e3eba68925d76db433808444053f`.
* `bang.csv` có SHA-256 `7dcf85fb36208f2661eb4864fcaec669b611616dad1eb98e83e304e7f5758b80`.

Tái kiểm hợp đồng và các đường lỗi bằng dữ liệu tự tạo từ V2.

~~~powershell
& $py -I -B -X utf8 M03/kiem_tra.py tests/test_huan_luyen.py tests/test_mang.py tests/test_thuc_nghiem.py
~~~
