# tnc-fanpage-agent

Agent soạn nội dung "Khai phá AI Local & AI Cloud" cho fanpage Thành Nhân TNC bằng Claude Code. Agent soạn, bạn duyệt qua Telegram, bạn tự đăng tay lên fanpage. Số liệu fanpage được lấy tự động qua Meta Graph API (chỉ đọc).

## Lấy số liệu fanpage (Meta Graph API)
1. Tạo app tại developers.facebook.com (loại Business), thêm sản phẩm "Facebook Login for Business" hoặc dùng Graph API Explorer.
2. Trong Graph API Explorer: chọn app, chọn quyền `pages_show_list`, `pages_read_engagement`, `read_insights`, bấm Generate Access Token (đăng nhập bằng tài khoản quản trị page).
3. Đổi sang token dài hạn (Access Token Debugger -> Extend Access Token), rồi gọi `/me/accounts` bằng token đó để lấy **Page Access Token** của page Thành Nhân TNC (token page lấy từ user token dài hạn không hết hạn, trừ khi đổi mật khẩu/gỡ quyền).
4. Điền `META_PAGE_ID` và `META_PAGE_ACCESS_TOKEN` vào `.env`. Kiểm tra: `python scripts/check_env.py meta`.
5. Chạy thử: `python scripts/collect_metrics.py`. Kết quả ở `data/metrics/`. Sáng thứ Hai `run_daily.ps1 weekly` tự chạy bước này trước `/weekly`.
Khi đánh dấu đã đăng, gửi kèm link bài (`/posted <id> <link>` trên Telegram hoặc ô link trên dashboard) để số liệu khớp đúng bài; không có link thì script thử khớp theo caption.

## Cài đặt (một lần)
1. `pip install -r requirements.txt`
2. Tạo bot qua @BotFather lấy token; lấy chat id của bạn (nhắn bot rồi mở `https://api.telegram.org/bot<TOKEN>/getUpdates`).
3. Sao chép `.env.example` thành `.env` và điền. Nguồn nào chưa có key thì để trống, script tự bỏ qua.
4. Điền các mục `[ĐIỀN]` trong `brand/brand-brain.md`.
5. Chạy thử: `python scripts/collect_sources.py`, rồi trong thư mục này gõ `claude` và chạy `/daily`.

## Nhịp chạy
- **Sáng thứ Hai** (Task Scheduler 06:30, hoặc nút "Chạy cả tuần" trên dashboard): `powershell -File scripts\run_daily.ps1 weekly`
  thu thập TẤT CẢ nguồn cho tuần trước (thứ Hai -> Chủ nhật, giờ VN) vào `data/weekly/<ngày thứ Hai>/`, lấy transcript top 10 video, rồi `/weekly`:
  chọn chủ đề, báo cáo tuần, lập kế hoạch tuần mới.
- **Hằng ngày** (chỉ khi bạn trả lời "oke chạy daily đi" trên Telegram, xem dưới): `powershell -File scripts\run_daily.ps1 daily` viết caption và prompt ảnh cho slot hôm nay từ kế hoạch tuần (không gọi API tìm kiếm).
- **Ngày 1 hằng tháng**: `... run_daily.ps1 monthly`.
- Bot `python scripts/telegram_bot.py poll` chạy nền tự động khi đăng nhập Windows (task "TNC - Bot Telegram nghe tra loi") để nhận nút Duyệt/Sửa/Bỏ.
- 07:00 mỗi ngày task "TNC - Hoi chay daily (07h00)" chạy `telegram_bot.py ask-daily`: báo chủ đề hôm nay qua Telegram. Trả lời "oke chạy daily đi" trong ngày thì bot chạy `scripts/run_daily.ps1 daily`; không trả lời thì ngày đó bỏ qua.
- Chạy bù một tuần cũ: `python scripts/collect_sources.py --week 2026-11-02` (Serper lọc tin theo 7 ngày gần nhất tính từ hôm nay nên có thể lệch).
- Chi phí mỗi tuần: khoảng 15 credit Serper + tối đa 13 search SerpAPI (3 Trends + 10 transcript).

## Vòng làm việc của bạn
Telegram nhận bài nháp → bấm Duyệt (hoặc Sửa/Bỏ kèm lý do) → copy caption, tạo ảnh từ `image_prompt`, đăng lên fanpage → gõ `/posted <id> <link bài>`.
Comment mới: dán vào `data/inbox/comments.json` rồi chạy `/reply`.

## Dashboard (không cần Telegram)
`python scripts/dashboard.py` rồi mở http://127.0.0.1:8765. Chỉ lắng nghe trên máy bạn. Có: tổng quan, duyệt bài (chọn A/B, copy, duyệt/bỏ/đã đăng), kế hoạch, chủ đề, trạng thái nguồn dữ liệu, báo cáo, nút chạy lệnh. Các nút /daily, /weekly, /monthly, /reply cần lệnh `claude` trong PATH.

## Chia sẻ báo cáo có đăng nhập (Supabase)
1. Trong Supabase: SQL Editor chạy `supabase/schema.sql` một lần. Authentication → tắt "Allow new users to sign up". Điền `SUPABASE_PROJECT_URL`, `SUPABASE_SERVICE_ROLE_KEY` vào `.env` (khóa này TUYỆT ĐỐI không đưa lên web/GitHub).
2. Kiểm tra: `python scripts/check_env.py supabase`.
3. Mời người xem: `python scripts/manage_viewers.py add email@example.com "ghi chú"` (thu hồi: `remove`).
4. Xem trước báo cáo đã lược bỏ phần nội bộ: `python scripts/publish_reports.py`, đọc kỹ rồi gửi thật: `... --publish`.
5. Trang xem: thư mục `docs/` (điền `docs/config.js` bằng URL + anon key; GitHub Pages: Source = Deploy from a branch, thư mục /docs). Đặt ở hosting tĩnh bất kỳ; thêm địa chỉ trang vào Authentication → URL Configuration → Redirect URLs.

## Bản web cho nhân viên (Supabase)
Mọi người đăng nhập vào MỘT link duy nhất: trang gốc `docs/index.html` (GitHub Pages) và dùng dashboard như bạn: xem mọi tab, sửa caption, duyệt/bỏ, đánh dấu đã đăng. Agent vẫn chạy trên máy chủ chính của bạn; nút Chạy lệnh bị ẩn trên bản web.
1. SQL Editor: chạy `supabase/schema.sql` rồi `supabase/schema_staff.sql` (một lần).
2. Nhân viên = MỌI tài khoản trong Supabase Authentication -> Users (chạy thêm `supabase/staff_any_user.sql` một lần). Thêm người: Add user -> Create new user (tick Auto Confirm). Giữ "Allow new users to sign up" TẮT. Họ đọc được TOÀN BỘ bài nháp, kế hoạch, chủ đề, báo cáo. Liệt kê/thu hồi: `python scripts/manage_staff.py list|remove`.
3. Đồng bộ: `python scripts/sync_supabase.py both` (hoặc nút "Đồng bộ lên web" trên dashboard cục bộ). `run_daily.ps1` tự đồng bộ sau mỗi lần chạy. Nên đặt thêm lịch chạy lệnh này mỗi 10-15 phút để nhận thao tác của nhân viên.
4. Sửa giao diện dashboard rồi build lại bản web: `python scripts/build_web_app.py`.
5. Thêm địa chỉ trang gốc (kết thúc bằng `/`) vào Supabase Authentication -> URL Configuration -> Redirect URLs.
Không đưa lên Supabase: .env, Brand Brain/FAQ, transcript, dữ liệu thô tuần, danh sách kênh theo dõi.

## Quy trình tuần
Chạy trên máy chính mỗi sáng thứ Hai: `powershell -File scripts\run_daily.ps1 weekly` hoặc nút "Chạy cả tuần" trên dashboard. Không dùng GitHub Actions.

## Lưu ý
- Đăng bài và trả lời comment trên fanpage vẫn làm tay; agent không có quyền đăng. Số liệu fanpage lấy tự động bằng `scripts/collect_metrics.py`. Meta hay đổi/bỏ tên chỉ số insights: xem `data/metrics/_last_run.json` (mục `unsupported_*`) và sửa `config/meta_metrics.txt`. Dự án không dùng Reddit, YouTube Analytics hay GA4.
- Chưa có bước tự tạo ảnh: agent chỉ ra `image_prompt`. Có thể nối thêm Canva hoặc API tạo ảnh sau.
- Zalo: Zalo OA API hạn chế hơn Telegram, nên bản này duyệt qua Telegram. Có thể thêm Zalo sau.
