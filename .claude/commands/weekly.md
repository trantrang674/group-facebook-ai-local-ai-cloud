---
description: Chạy vào sáng thứ Hai - chọn chủ đề từ dữ liệu tuần trước, báo cáo tuần, lập kế hoạch tuần mới
---
Quy trình đầu tuần. Dữ liệu thô của tuần trước (thứ Hai -> Chủ nhật) đã được thu thập sẵn bằng `scripts/collect_sources.py` vào `data/weekly/<ngày thứ Hai>/`. Dùng thư mục tuần mới nhất. Nếu không có, báo lỗi và dừng (không tự thu thập).
1. Dùng subagent `research` tạo `data/topics/<ngày thứ Hai của cửa sổ>.json` từ dữ liệu tuần và transcript video.
2. Dùng subagent `analyst` viết báo cáo tuần vừa qua vào `reports/weekly/<ngày thứ Hai của cửa sổ>.md` (dựa trên bài đã đăng trong `data/queue/posted/` và số liệu fanpage trong `data/metrics/`, do `scripts/collect_metrics.py` lấy sẵn trước khi chạy lệnh này; nếu thiếu hoặc `_last_run.json` báo lỗi thì nói rõ, không tự gọi API).
3. Dùng subagent `strategist` lập kế hoạch cho tuần mới (thứ Hai ngay sau cửa sổ -> Chủ nhật) vào `data/plans/<ngày thứ Hai tuần mới>.json`, dùng kho chủ đề vừa tạo cho bài thông tin, `brand/products.md` và tín hiệu nhu cầu trong dữ liệu cho bài `ban_hang`, áp dụng các đề xuất đã `APPROVED`. Sau đó chạy `python scripts/check_plan.py data/plans/<ngày thứ Hai tuần mới>.json`: nếu KHÔNG ĐẠT, gửi danh sách LỖI lại cho `strategist` sửa (tối đa 2 lần); vẫn không đạt thì báo rõ trong tóm tắt và Telegram, không coi kế hoạch là xong.
4. Cập nhật `brand/faq.md` với các câu hỏi lặp lại (chỉ thêm mục có nguồn, đánh dấu `[CHỜ DUYỆT]`) nếu `faq.md` đang được dùng.
5. In tóm tắt 10 dòng: số chủ đề, ai kênh/video nổi bật, kế hoạch tuần mới, những gì còn thiếu. KHÔNG đăng gì.
