# Hệ thống agent nội dung "Khai phá AI Local & AI Cloud" cho fanpage Thành Nhân TNC

Mục tiêu: xây fanpage https://www.facebook.com/thanhnhantnc với tệp người theo dõi chất lượng về AI Local/Cloud, và bán PC/laptop đủ sức chạy AI. Tỷ lệ thông tin/bán hàng theo giai đoạn (xem `brand/brand-brain.md`).

## Nguyên tắc bất biến
1. Agent KHÔNG tự đăng. Mọi bài và mọi câu trả lời chỉ ra dạng nháp vào `data/queue/pending/`. Người duyệt qua Telegram rồi tự đăng tay lên fanpage. Token Meta chỉ dùng để ĐỌC số liệu.
2. Không có số liệu nếu không có nguồn. Mọi con số (VRAM, benchmark, giá) phải ghi link nguồn trong trường `sources`.
3. Không seeding bằng tài khoản ảo. Không mời hàng loạt.
4. Giai đoạn hiện tại: đọc `brand/brand-brain.md` mục "Giai đoạn". Giai đoạn 2 = 50% AI Cloud, 50% AI Local (sản phẩm trong `brand/products.md`).
5. Giọng văn, từ cấm, định dạng: theo `brand/brand-brain.md`.
6. Trường `focus` của mỗi bài: `cloud` (tin_ai, thu_thuat, huong_dan, thao_luan) là thuần thông tin, không giá/CTA mua/tên máy; `local` (cau_hinh, ban_hang) kết hợp kiến thức chạy AI Local với máy TNC phù hợp. Xem `brand/brand-brain.md` mục "Tỷ lệ AI Cloud / AI Local".

## Cấu trúc
- `brand/` Brand Brain, FAQ, danh sách sản phẩm.
- `data/weekly/<ngày thứ Hai>/` dữ liệu thô của CẢ TUẦN (thứ Hai..Chủ nhật tuần trước), do `scripts/collect_sources.py` thu thập mỗi sáng thứ Hai. Không còn thu thập hằng ngày.
- `data/topics/<ngày thứ Hai>.json` kho chủ đề của tuần (tối đa 20). `data/plans/<ngày thứ Hai>.json` lịch nội dung tuần. `data/transcripts/` transcript top 10 video/tuần.
- `data/queue/{pending,approved,rejected,posted}/` hàng chờ duyệt, mỗi bài một file JSON. Hết tuần (bài có `date` trước thứ Hai tuần hiện tại) mà còn ở pending/sent thì `scripts/expire_drafts.py` tự chuyển sang rejected (`auto_expired: true`, không ghi feedback); chạy tự động trong dashboard, sync_supabase và bot Telegram.
- `data/metrics/` số liệu fanpage, do `scripts/collect_metrics.py` tự lấy qua Meta Graph API mỗi sáng thứ Hai: `posts.json` (từng bài, có `draft_id` khi khớp với bài trong `data/queue/posted/`), `page_daily.json` (cấp page theo ngày), `_last_run.json` (lỗi, chỉ số không hỗ trợ). `reports/weekly|monthly/` báo cáo.
- Ảnh carousel dựng ở project riêng `../tnc-carousel-studio/` (spec JSON → HTML → PNG, theo `image_prompt` của nháp). Xem `CLAUDE.md` bên đó.
- `.claude/agents/` research, strategist, content, community, qa, analyst.
- `.claude/commands/` `/weekly` (sáng thứ Hai: research, báo cáo, kế hoạch tuần), `/daily` (caption + prompt ảnh cho slot hôm nay), `/monthly`, `/reply`.

## Định dạng nháp (data/queue/pending/<id>.json)
```json
{"id":"2026-11-06_am_01","date":"2026-11-06","slot":"07:30","type":"post|reply",
 "pillar":"tin_ai|thu_thuat|huong_dan|thao_luan|cau_hinh|ban_hang|case","focus":"cloud|local",
 "caption":"...","image_prompt":"...","image_path":null,
 "sources":["https://..."],"risk":"low|medium|high","qa_notes":"...","status":"pending"}
```
Nháp bài đăng thêm `"data_points":[{"slide":1,"value":"24 GB","label":"VRAM để chạy bản Q4","source":"https://...","as_of":"2026-12"}]`: mọi số in trong ảnh, để QA và người duyệt đối chiếu (xem `brand/master-prompt-anh.md` mục 2b).
Nháp trả lời comment thêm: `"comment_text"`, `"reply_options":["..",".."]`, `"category"`.
