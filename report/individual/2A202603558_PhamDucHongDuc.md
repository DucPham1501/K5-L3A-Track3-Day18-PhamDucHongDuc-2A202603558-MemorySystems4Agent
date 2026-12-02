# Báo cáo cá nhân — Day18 Track3 · Memory Systems for AI Agent

## Thông tin và cách tái hiện

- Họ và tên Phạm Đức Hồng Đức. MSSV `2A202603558`. Hai trường lấy từ tên checkout.
- Commit chứa phần triển khai, test và log đã kiểm chứng là `698da5116d13a13423227f8b1bcdae82501a6d7f`. [Repo cá nhân](https://github.com/DucPham1501/K5-L3A-Track3-Day18-PhamDucHongDuc-2A202603558-MemorySystems4Agent)
- SHA-256 của nội dung năm file đã chạy nối theo thứ tự `memory_store.py`, `agent_baseline.py`, `agent_advanced.py`, `benchmark.py`, `test_agents.py` là `c95d2a81c3e7eabd63b090cb2fc7ba8779785c3603e178c391fc3d4a0c5c03d3`.
- Môi trường Windows 11, Python 3.12.0 và dependency trong `lab/config/requirements.txt`. Tại root repo, dùng `.\.venv\Scripts\python.exe` cho các lệnh trong khối bên dưới nếu chưa kích hoạt venv.

```powershell
python -m pip install -r lab/config/requirements.txt
python lab/tools/check_frozen.py
python lab/tools/test_lab.py lab/tests/autograder -q
python lab/tools/test_lab.py lab/tests/student -q
python lab/tools/test_lab.py -q
python lab/src/benchmark.py
```

Đã khôi phục `docs/RULES.md` từ bản phát hành và đối chiếu SHA-256 với manifest. Kết quả cuối được kiểm chứng trực tiếp từ root repo. `check_frozen.py` xác nhận 39/39 file khóa khớp và bộ test đầy đủ có 52 test pass.

## Thiết kế bộ nhớ

Baseline giữ toàn bộ tin nhắn user và assistant trong RAM theo cặp user/thread. Khi cần recall, agent đọc các fact trong lịch sử của chính cặp đó. Mở thread mới sẽ bắt đầu với lịch sử trống. [BaselineAgent](../../lab/src/agent_baseline.py)

Advanced có ba lớp: tin nhắn gần đây, hồ sơ bền vững và summary của tin cũ. Mỗi lượt trích thông tin từ lời khẳng định, cập nhật `User.md`, thêm tin nhắn user, đo prompt, sinh câu trả lời và cập nhật counter. Hồ sơ bền vững được đọc lại từ disk khi tạo instance mới. Câu trả lời ưu tiên fact hiện tại trong hồ sơ, nên thread từng chứa nơi ở cũ vẫn có thể trả lời theo hồ sơ đã cập nhật. [AdvancedAgent](../../lab/src/agent_advanced.py)

Hồ sơ lưu UTF-8 Markdown theo khóa, mỗi user một file. User ID thông thường dùng trực tiếp làm thư mục. ID cần tránh va chạm về chữ hoa/thường được mã hóa, còn ID chứa dấu phân cách đường dẫn bị từ chối. Đường dẫn phân giải phải trỏ tới đúng hồ sơ của người dùng. Ghi file dùng file tạm và thay thế sau khi ghi xong. Bộ trích xuất dùng các mẫu khẳng định tiếng Việt và xử lý vế đính chính. Ví dụ, khi người dùng báo chuyển từ Cần Thơ sang Vinh, trường nơi ở chỉ giữ Vinh. Một địa điểm được nhắc đến trong câu hỏi hoặc chuyến đi họp không cập nhật hồ sơ.

Khi token ước lượng của recent và summary vượt ngưỡng, compact gộp những tin cũ vào summary và giữ lại số tin gần nhất theo cấu hình. Summary giữ các fact đã thu thập và tối đa hai trích đoạn hội thoại ngắn để giới hạn kích thước. Counter chỉ tăng khi có tin cũ được chuyển ra khỏi recent. Estimator của cả hai agent lấy số ký tự sau khi bỏ khoảng trắng đầu cuối, chia cho bốn và làm tròn lên. [Kho hồ sơ, estimator và compact](../../lab/src/memory_store.py)

## Hai bảng benchmark

### Standard

| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | 2691 | 11777 | 0.0000 | 0.0000 | 0 | 0 |
| Advanced | 2743 | 18383 | 1.0000 | 5.0000 | 301 | 0 |

### Long-Context Stress

| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | 2727 | 22300 | 0.0000 | 0.0000 | 0 | 0 |
| Advanced | 2743 | 8247 | 1.0000 | 5.0000 | 233 | 10 |

Mỗi suite khởi tạo agent và thư mục state tạm riêng. Mỗi hội thoại có một thread học riêng. Mỗi câu recall được hỏi ngay sau hội thoại, trong một thread mới. Bộ đếm token và compact cộng cả hai loại thread. Tăng trưởng bộ nhớ là tổng kích thước file hồ sơ của các user trong suite ở cuối trừ đầu. Hai lần chạy từ state sạch cho kết quả giống nhau. [Mã benchmark](../../lab/src/benchmark.py) · [Log benchmark](../../lab/results/benchmark.txt)

Recall chuẩn hóa Unicode NFC và dùng `casefold()` trước khi so khớp chuỗi. Đủ chuỗi kỳ vọng được 1 điểm, khớp một phần được 0,5, còn không khớp hoặc danh sách kỳ vọng rỗng được 0. Điểm chất lượng từng câu là `4 × điểm recall` cộng 1 nếu câu trả lời có từ 1 đến 60 từ (tách theo khoảng trắng) và có khớp ít nhất một fact. Hai điểm ở bảng là trung bình trên các câu recall của suite. Chỉ bộ chấm đọc `expected_contains`.

## Phân tích và kiểm thử

- **Standard.** Advanced xử lý thêm khoảng 56,1% token prompt. Hồ sơ được đưa vào ngữ cảnh ở mỗi lượt và ngưỡng compact chưa được chạm. Chi phí này đi cùng việc nhớ đủ các chuỗi kỳ vọng ở 14 câu recall, với 301 byte tăng trưởng hồ sơ.
- **Long-Context Stress.** Advanced thực hiện 10 lần compact và giảm khoảng 63,0% token prompt, từ 22.300 xuống 8.247. Recall vẫn đạt 1,0 trên ba câu kiểm tra, với 233 byte tăng trưởng hồ sơ.
- **Phạm vi token.** Token hội thoại đếm user và assistant đúng một lần cho mỗi lượt. Token prompt cộng ngữ cảnh xử lý ở mỗi lượt, gồm tin hiện tại và lịch sử được đưa lại vào prompt, cùng hồ sơ và summary nếu dùng. Hai phép đếm đều là ước lượng ký tự.
- **Giới hạn.** Mẫu tiếng Việt có thể bỏ sót cách nói gián tiếp hoặc cập nhật nhầm khi câu có nhiều mệnh đề phức tạp. Summary ưu tiên fact và có thể bỏ chi tiết cũ. Hồ sơ tăng khi có thêm user và có thể giữ thông tin lỗi thời đến khi có đính chính rõ ràng. Điểm chuỗi có thể bỏ qua mâu thuẫn hoặc diễn đạt đúng bằng từ khác. Điểm chất lượng này chỉ phản ánh thuật toán chấm offline trên hai bộ dữ liệu.

Bốn test chính kiểm tra đọc/ghi/sửa hồ sơ, compact qua nhiều lần, recall sau khi tạo instance mới và lượng prompt giảm với hội thoại dài. Test bổ sung dùng một địa điểm đi họp và hai user trùng thread ID để kiểm tra tách state. Khi chạy autograder lần đầu, câu hỏi kết hợp tên với “nơi mình đang sống” chỉ trả tên. Đã bổ sung nhận diện cách hỏi về nơi ở và chạy lại. Kết quả cuối gồm 27 test core, 5 test cá nhân và 20 test hạ tầng pass. [Test cá nhân](../../lab/tests/student/test_agents.py) · [Log core](../../lab/results/pytest-core.txt) · [Log cá nhân](../../lab/results/pytest-student.txt)

## Tự đánh giá, AI và nguồn

Các mục C1–C10 trong rubric đều có triển khai và bằng chứng. Tự đánh giá phần kỹ thuật 100/100. Điểm do người chấm xác định. Bonus 0/10. [Rubric](../../docs/RUBRIC.md)

ChatGPT Codex dùng để tổng hợp đề bài, tìm hiểu các khái niệm về bộ nhớ của agent, hỏi kiến thức, đọc thông báo lỗi, nhận gợi ý code và chẩn đoán lỗi.
