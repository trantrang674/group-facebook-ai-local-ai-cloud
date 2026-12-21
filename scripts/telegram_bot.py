"""Bot Telegram duyệt bài.
  python scripts/telegram_bot.py send        # gửi các nháp trong pending kèm nút
  python scripts/telegram_bot.py poll        # chạy liên tục, nhận bấm nút / phản hồi sửa
  python scripts/telegram_bot.py notify "tin" # gửi một tin nhắn thường (kèm link dashboard)
  python scripts/telegram_bot.py notify-weekly  # gửi tin báo tuần theo mẫu (weekly-summary: chỉ in thử)
  python scripts/telegram_bot.py ask-daily   # báo chủ đề hôm nay; trả lời "oke chạy daily đi" (trong ngày) để poll chạy run_daily.ps1 daily
Nút: Duyệt -> approved, Bỏ -> rejected, Sửa -> bạn trả lời tin nhắn bằng yêu cầu sửa, lưu vào feedback.
Đã đăng xong: gõ /posted <id> <link bài trên fanpage> để chuyển sang posted (link giúp khớp số liệu tự động).
Chỉ chấp nhận chat có id trong TELEGRAM_CHAT_ID.
"""
import json
import os
import shutil
import sys
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
TOKEN, CHAT = os.environ["TELEGRAM_BOT_TOKEN"], str(os.environ["TELEGRAM_CHAT_ID"])
API = f"https://api.telegram.org/bot{TOKEN}"
Q = ROOT / "data" / "queue"
for d in ("pending", "approved", "rejected", "posted", "sent"):
    (Q / d).mkdir(parents=True, exist_ok=True)
FEEDBACK = ROOT / "data" / "feedback.jsonl"
OFFSET = ROOT / "data" / ".tg_offset"
WAIT = ROOT / "data" / ".tg_waiting"
# Link dashboard gắn cuối mọi tin "notify". Đổi được qua DASHBOARD_URL trong .env.
DASHBOARD_URL = os.environ.get("DASHBOARD_URL", "https://trantrang674.github.io/group-facebook-ai-local-ai-cloud/")
DASHBOARD_FOOTER = f"\n👉 Dashboard: {DASHBOARD_URL}\n👉 Trên máy chính: http://127.0.0.1:8765"


def weekly_summary():
    """Tin báo sau /weekly, lấy số liệu từ data/weekly/<tuần mới nhất>/_window.json và data/plans/."""
    from datetime import date, datetime, timedelta
    import subprocess
    dm = lambda s: f"{s[8:10]}/{s[5:7]}"  # 'YYYY-MM-DD' -> 'dd/mm'
    weeks = sorted(p for p in (ROOT / "data" / "weekly").glob("????-??-??") if p.is_dir())
    if not weeks:
        return "⚠️ Không tìm thấy dữ liệu tuần trong data/weekly/."
    monday = weeks[-1].name
    win_path = weeks[-1] / "_window.json"
    win = json.loads(win_path.read_text(encoding="utf-8")) if win_path.exists() else {}
    start = win.get("start", monday)
    end = win.get("end") or str(date.fromisoformat(monday) + timedelta(days=6))
    notes = []
    if (date.fromisoformat(end) - date.fromisoformat(start)).days < 6:
        notes.append("cửa sổ rút ngắn")
    run_day = datetime.fromisoformat(win["collected_at"]).date() if win.get("collected_at") else date.today()
    if run_day.weekday() != 0:  # không phải thứ Hai theo lịch -> chạy tay
        notes.append(f"chạy tay {run_day:%d/%m}")
    report_ok = (ROOT / "reports" / "weekly" / f"{monday}.md").exists()
    line1 = (f"💥 Đã xong báo cáo tuần {dm(start)} - {dm(end)}" if report_ok
             else f"⚠️ Chưa có báo cáo tuần {dm(start)} - {dm(end)}")
    line1 += (f" ({', '.join(notes)})." if notes else ".")
    new_monday = str(date.fromisoformat(monday) + timedelta(days=7))
    plan = ROOT / "data" / "plans" / f"{new_monday}.json"
    if plan.exists():
        n = len(json.loads(plan.read_text(encoding="utf-8")).get("slots", []))
        chk = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_plan.py"), str(plan)],
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
        ok = chk.returncode == 0 and "KHÔNG ĐẠT" not in chk.stdout
        line2 = (f"📊 Lập xong kế hoạch tuần {dm(new_monday)} ({n} bài)" if ok
                 else f"⚠️ Kế hoạch tuần {dm(new_monday)} ({n} bài) CHƯA ĐẠT kiểm tra, xem check_plan.py")
    else:
        line2 = f"⚠️ Chưa có kế hoạch tuần {dm(new_monday)}"
    return f"{line1}\n{line2}"


ASK = ROOT / "data" / ".daily_ask"      # ngày đã hỏi "chạy daily không" (YYYY-MM-DD)
RAN = ROOT / "data" / ".daily_ran"      # ngày đã bấm chạy daily qua Telegram
PILLAR_VI = {"tin_ai": "Tin AI", "thu_thuat": "Thủ thuật", "huong_dan": "Hướng dẫn", "thao_luan": "Thảo luận",
             "cau_hinh": "Cấu hình", "ban_hang": "Bán hàng", "case": "Case"}


def today_slots(day):
    """Các slot của ngày `day` trong kế hoạch tuần (file mới nhất có ngày đó)."""
    for plan in sorted((ROOT / "data" / "plans").glob("*.json"), reverse=True):
        slots = [s for s in json.loads(plan.read_text(encoding="utf-8")).get("slots", []) if s.get("date") == day]
        if slots:
            return sorted(slots, key=lambda s: s.get("slot", ""))
    return []


def topic_title(ref):
    """'data/topics/x.json#22' -> tiêu đề chủ đề thứ 22 (đánh số từ 1)."""
    try:
        path, _, n = (ref or "").partition("#")
        return json.loads((ROOT / path).read_text(encoding="utf-8"))[int(n) - 1]["title"]
    except Exception:
        return None


def ask_daily():
    """Gửi tin báo chủ đề hôm nay, chờ người duyệt trả lời 'oke chạy daily đi'."""
    from datetime import date
    day = date.today().isoformat()
    slots = today_slots(day)
    if not slots:
        call("sendMessage", chat_id=CHAT, text=f"📅 Hôm nay {day[8:10]}/{day[5:7]} chưa có chủ đề trong kế hoạch tuần (chưa chạy /weekly?).")
        return
    lines = []
    for i, s in enumerate(slots, 1):
        title = topic_title(s.get("topic_ref")) or s.get("angle", "")[:160]
        lines.append(f"{i}. [{s.get('slot','')} · {PILLAR_VI.get(s.get('pillar'), s.get('pillar',''))} · {s.get('focus','')}] {title}")
    text = (f"📅 Hôm nay {day[8:10]}/{day[5:7]} có {len(slots)} chủ đề:\n\n" + "\n\n".join(lines) +
            "\n\n👉 Muốn soạn bài thì trả lời: oke chạy daily đi\n(Không trả lời thì hôm nay bỏ qua.)")
    call("sendMessage", chat_id=CHAT, text=text[:4000])
    ASK.write_text(day)


def is_run_daily(text):
    import unicodedata
    t = unicodedata.normalize("NFD", text.lower()).replace("đ", "d")
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return "chay daily" in t


def trigger_daily():
    """Xử lý câu 'oke chạy daily đi': chỉ chạy nếu hôm nay đã hỏi và chưa chạy."""
    import subprocess
    from datetime import date
    day = date.today().isoformat()
    asked = ASK.read_text().strip() if ASK.exists() else ""
    if asked != day:
        return call("sendMessage", chat_id=CHAT, text="Hôm nay chưa có tin báo chủ đề nên không chạy. (Câu trả lời chỉ có hiệu lực trong ngày được hỏi.)")
    # Hôm nay đã có nháp (soạn từ trước): gửi lại nháp thay vì chạy lại daily
    existing = sorted(p for folder in ("pending", "sent", "approved") for p in (Q / folder).glob(f"{day}_*.json"))
    if existing:
        call("sendMessage", chat_id=CHAT, text=f"Hôm nay đã có {len(existing)} nháp, gửi lại bên dưới (không chạy lại daily).")
        for p in existing:
            d = json.loads(p.read_text(encoding="utf-8"))
            if p.parent.name == "approved":
                call("sendMessage", chat_id=CHAT, text=("✅ ĐÃ DUYỆT\n" + render(d))[:4000])
            else:
                call("sendMessage", chat_id=CHAT, text=render(d), reply_markup=keyboard(d))
                if p.parent.name == "pending":
                    shutil.move(str(p), Q / "sent" / p.name)
        return
    if RAN.exists() and RAN.read_text().strip() == day:
        return call("sendMessage", chat_id=CHAT, text="Hôm nay đã chạy daily rồi, đang chờ hoặc đã gửi nháp.")
    RAN.write_text(day)
    subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                      str(ROOT / "scripts" / "run_daily.ps1"), "daily"],
                     cwd=str(ROOT), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    call("sendMessage", chat_id=CHAT, text="🚀 Đang chạy daily. Soạn xong nháp sẽ gửi về đây kèm nút Duyệt/Sửa/Bỏ (thường mất vài chục phút).")


def call(method, **kw):
    # mạng tới api.telegram.org hay chập chờn: thử lại vài lần trước khi báo lỗi
    # (getUpdates không thử lại: vòng poll đã tự lặp)
    tries = 1 if method == "getUpdates" else 4
    for i in range(tries):
        try:
            r = requests.post(f"{API}/{method}", json=kw, timeout=40)
            if r.status_code < 500 and r.status_code != 429:
                break
        except requests.RequestException:
            if i == tries - 1:
                raise
        time.sleep(5 * (i + 1))
    if not r.ok:
        raise RuntimeError(f"Telegram {method} lỗi {r.status_code}: {r.text[:300]}")
    return r.json()["result"]


def render(d):
    head = f"[{d.get('type','post')}] {d['id']} | {d.get('pillar', d.get('category',''))} | rủi ro: {d.get('risk','?')}"
    if d.get("type") == "reply":
        opts = "\n\n".join(f"Phương án {i+1}:\n{t}" for i, t in enumerate(d.get("reply_options", [])))
        body = f"Comment của {d.get('author','?')}: {d.get('comment_text','')}\n\n{opts}"
    else:
        body = d["caption"] + (f"\n\n--- Phương án B ---\n{d['caption_alt']}" if d.get("caption_alt") else "")
        body += f"\n\nẢnh: {d.get('image_prompt','')}"
    src = "\n".join(d.get("sources", []))
    return f"{head}\n\n{body}\n\nNguồn:\n{src}\nQA: {d.get('qa_notes','')}"[:4000]


def keyboard(d):
    """Bài có phương án B: 2 nút Duyệt A / Duyệt B (chọn caption, ảnh dựng theo bài đã chọn)."""
    i = d["id"]
    ok = ([{"text": "Duyệt A", "callback_data": f"okA:{i}"}, {"text": "Duyệt B", "callback_data": f"okB:{i}"}]
          if d.get("caption_alt") else [{"text": "Duyệt", "callback_data": f"ok:{i}"}])
    return {"inline_keyboard": [ok + [{"text": "Sửa", "callback_data": f"edit:{i}"},
                                      {"text": "Bỏ", "callback_data": f"no:{i}"}]]}


def approve_extra(id_, act):
    """Ghi phương án đã chọn giống dashboard: chosen + final_caption."""
    p = find(id_)
    if not p:
        return {}
    d = json.loads(p.read_text(encoding="utf-8"))
    chosen = "B" if act == "okB" and d.get("caption_alt") else "A"
    return {"chosen": chosen, "final_caption": d["caption_alt"] if chosen == "B" else d.get("caption", "")}


def send():
    import expire_drafts  # không gửi bài của tuần đã qua: chuyển thẳng sang "Bỏ"
    expire_drafts.expire()
    for f in sorted((Q / "pending").glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        call("sendMessage", chat_id=CHAT, text=render(d), reply_markup=keyboard(d))
        shutil.move(str(f), Q / "sent" / f.name)  # tránh gửi lặp; trạng thái do callback cập nhật
        print("đã gửi", d["id"])


def find(id_):
    for folder in ("sent", "pending"):
        p = Q / folder / f"{id_}.json"
        if p.exists():
            return p
    return None


def move(id_, dest, extra=None):
    p = find(id_)
    if not p:
        return False
    d = json.loads(p.read_text(encoding="utf-8"))
    d["status"] = dest
    d.update(extra or {})
    out = Q / dest / p.name
    out.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    p.unlink()
    return True


def poll():
    offset = int(OFFSET.read_text()) if OFFSET.exists() else 0
    awaiting = {}  # (giữ cho tương thích) message_id -> id bài
    waiting = WAIT.read_text().strip() if WAIT.exists() else None  # bài đang chờ bạn gõ phản hồi
    print("đang lắng nghe…")
    while True:
        try:
            updates = call("getUpdates", offset=offset, timeout=30)
        except requests.RequestException as e:
            print("lỗi mạng:", e)
            time.sleep(5)
            continue
        for u in updates:
            offset = u["update_id"] + 1
            OFFSET.write_text(str(offset))
            print(time.strftime("%H:%M:%S"), "nhận", u["update_id"],
                  (u.get("message") or {}).get("text") or (u.get("callback_query") or {}).get("data"))
            if "callback_query" in u:
                cq = u["callback_query"]
                if str(cq["message"]["chat"]["id"]) != CHAT:
                    continue
                act, _, id_ = cq["data"].partition(":")
                call("answerCallbackQuery", callback_query_id=cq["id"])
                if act in ("ok", "okA", "okB") and move(id_, "approved", approve_extra(id_, act)):
                    import render_carousel
                    chosen = "B" if act == "okB" else "A"
                    call("sendMessage", chat_id=CHAT, text=f"Đã duyệt {id_} (phương án {chosen}). Sau khi đăng lên fanpage gõ /posted {id_} <link bài>")
                    print("dựng ảnh:", render_carousel.start(id_))
                elif act == "no" and move(id_, "rejected"):
                    call("sendMessage", chat_id=CHAT, text=f"Đã bỏ {id_}. Gõ lý do ở tin kế tiếp (giúp agent học).")
                    waiting = id_
                    WAIT.write_text(id_)
                elif act == "edit":
                    call("sendMessage", chat_id=CHAT, text=f"Gõ yêu cầu sửa cho {id_} ở tin kế tiếp.")
                    waiting = id_
                    WAIT.write_text(id_)
            elif "message" in u:
                m = u["message"]
                if str(m["chat"]["id"]) != CHAT:
                    continue
                text = m.get("text", "")
                if text.startswith("/posted"):
                    parts = text.split()
                    id_ = parts[1] if len(parts) > 1 else ""
                    link = parts[2] if len(parts) > 2 and parts[2].startswith(("http://", "https://")) else None
                    p = Q / "approved" / f"{id_}.json"
                    if p.exists():
                        d = json.loads(p.read_text(encoding="utf-8"))
                        d["status"] = "posted"
                        d["posted_ts"] = time.time()
                        if link:  # link bài trên fanpage: giúp collect_metrics.py khớp số liệu chính xác
                            d["post_url"] = link[:500]
                        (Q / "posted" / p.name).write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
                        p.unlink()
                        call("sendMessage", chat_id=CHAT, text=f"Đã ghi nhận đã đăng {id_}")
                    else:
                        call("sendMessage", chat_id=CHAT, text=f"Không thấy {id_} trong danh sách đã duyệt")
                elif text and not text.startswith("/") and is_run_daily(text):
                    trigger_daily()
                elif text and not text.startswith("/"):
                    # Nhận tin thường làm phản hồi: ưu tiên tin được "reply", nếu không thì bài đang chờ phản hồi gần nhất.
                    rid = m.get("reply_to_message", {}).get("message_id")
                    id_ = awaiting.pop(rid, None) if rid in awaiting else waiting
                    if id_:
                        with FEEDBACK.open("a", encoding="utf-8") as fh:
                            fh.write(json.dumps({"id": id_, "feedback": text, "ts": time.time()}, ensure_ascii=False) + "\n")
                        waiting = None
                        WAIT.unlink(missing_ok=True)
                        call("sendMessage", chat_id=CHAT, text=f"Đã ghi phản hồi cho {id_}. Agent đọc lại trong data/feedback.jsonl khi soạn lần sau.")
                    else:
                        call("sendMessage", chat_id=CHAT, text="Mình là bot duyệt bài, không trả lời hội thoại được. Hãy bấm nút Duyệt/Sửa/Bỏ trên bài, rồi gõ lý do ở tin kế tiếp. Lệnh: /posted <id> <link bài>")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "send":
        send()
    elif cmd == "poll":
        # chạy nền (pythonw) không có cửa sổ: ghi mọi thứ vào logs/telegram_bot.log, lỗi thì ghi lại và nghe tiếp
        import traceback
        (ROOT / "logs").mkdir(exist_ok=True)
        log = open(ROOT / "logs" / "telegram_bot.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log
        while True:
            try:
                print(time.strftime("%Y-%m-%d %H:%M:%S"), "bắt đầu poll")
                poll()
            except Exception:
                print(time.strftime("%Y-%m-%d %H:%M:%S"), "LỖI:\n" + traceback.format_exc())
                time.sleep(5)
    elif cmd == "ask-daily":
        ask_daily()
    elif cmd == "weekly-summary":  # chỉ in ra, không gửi (để xem trước)
        sys.stdout.reconfigure(encoding="utf-8")
        print(weekly_summary() + DASHBOARD_FOOTER)
    elif cmd == "notify-weekly":
        call("sendMessage", chat_id=CHAT, text=weekly_summary() + DASHBOARD_FOOTER,
             disable_web_page_preview=True)
    elif cmd == "notify":
        call("sendMessage", chat_id=CHAT, text=(" ".join(sys.argv[2:])[:3800] + "\n" + DASHBOARD_FOOTER),
             disable_web_page_preview=True)
    else:
        print(__doc__)
