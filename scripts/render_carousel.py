"""Dựng ảnh carousel cho một bài vừa được duyệt, bằng ../tnc-carousel-studio.

  python scripts/render_carousel.py start <id>   # chạy nền (Telegram, dashboard, sync_supabase gọi cái này) rồi thoát ngay
  python scripts/render_carousel.py run <id>     # chạy ngay trong cửa sổ này, chờ xong (để thử tay)
  thêm --force để dựng lại dù bài đã có image_path

Cách chạy: gọi `claude -p` trong thư mục studio, theo "Quy trình cho một bài" trong CLAUDE.md của studio:
đọc image_prompt, tra số liệu chính thống của hãng (lưu bằng chứng ở references/sources/<id>/), viết/đối chiếu
specs/<id>.json, chạy engine/render.py, soi từng PNG, ghi output/<id>/ket-qua.json.
Xong script này chép output/<id>/slide-NN.png vào data/images/<id>/, điền image_path (+ images, image_report)
vào nháp, thêm "Số liệu bổ sung" vào data_points (added_by: carousel-studio), rồi gửi ảnh + báo cáo về Telegram.
Studio báo LOI thì chỉ gửi ảnh để xem, không gắn vào nháp.
Nhật ký: logs/carousel-<id>.log. Khóa chống chạy trùng: data/.carousel/<id>.lock (hết hạn sau 2 giờ).
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STUDIO = Path(os.environ.get("CAROUSEL_STUDIO") or ROOT.parent / "tnc-carousel-studio")
Q = ROOT / "data" / "queue"
LOCKS = ROOT / "data" / ".carousel"
LOGS = ROOT / "logs"
ID_RE = re.compile(r"^[\w.\-]+$")
LOCK_TTL = 2 * 3600
CLAUDE_TIMEOUT = 45 * 60
ALLOWED_TOOLS = ["Read", "Write", "Edit", "Glob", "Grep", "WebFetch", "WebSearch",
                 "Bash(python *)", "PowerShell(python *)"]


def find_draft(id_):
    for folder in ("approved", "posted", "sent", "pending"):
        p = Q / folder / f"{id_}.json"
        if p.exists():
            return p
    return None


def find_claude():
    env = os.environ.get("CLAUDE_BIN")
    if env and Path(env).exists():
        return env
    exe = shutil.which("claude")
    if exe:
        return exe
    base = Path(os.environ.get("LOCALAPPDATA", "")) / "Claude-Data"
    found = sorted(base.glob("*/claude-code/*/*/claude.exe"), key=lambda p: p.stat().st_mtime) if base.exists() else []
    return str(found[-1]) if found else None


def start(id_, force=False):
    """Chạy nền, không chờ. Trả về chuỗi mô tả để nơi gọi ghi log. Không bao giờ ném lỗi ra ngoài."""
    try:
        if not ID_RE.match(id_ or ""):
            return "id không hợp lệ"
        p = find_draft(id_)
        if not p:
            return "không thấy nháp"
        d = json.loads(p.read_text(encoding="utf-8-sig"))
        if d.get("type", "post") != "post" or not d.get("image_prompt"):
            return "bỏ qua (không phải bài đăng hoặc không có image_prompt)"
        if d.get("image_path") and not force:
            return "bỏ qua (đã có ảnh)"
        args = [sys.executable, str(Path(__file__).resolve()), "run", id_] + (["--force"] if force else [])
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0) \
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        subprocess.Popen(args, cwd=str(ROOT), creationflags=flags, env=env,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return "đã bắt đầu dựng ảnh"
    except Exception as e:  # noqa: BLE001  (lỗi dựng ảnh không được làm hỏng thao tác duyệt)
        return f"không khởi chạy được: {e}"


def tg():
    """(token, chat) từ .env, hoặc (None, None) nếu chưa cấu hình."""
    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
    except ImportError:
        pass
    return os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")


def tg_text(text):
    token, chat = tg()
    if not token:
        return
    import requests
    try:
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      json={"chat_id": chat, "text": text[:4000]}, timeout=40)
    except Exception as e:  # noqa: BLE001
        print("gửi Telegram lỗi:", e)


def tg_photos(files, caption):
    token, chat = tg()
    if not token or not files:
        return
    import requests
    for i in range(0, len(files), 10):  # sendMediaGroup tối đa 10 ảnh
        part = files[i:i + 10]
        media = [{"type": "photo", "media": f"attach://f{k}"} for k in range(len(part))]
        if i == 0:
            media[0]["caption"] = caption[:1000]
        handles = {f"f{k}": open(f, "rb") for k, f in enumerate(part)}
        try:
            r = requests.post(f"https://api.telegram.org/bot{token}/sendMediaGroup",
                              data={"chat_id": chat, "media": json.dumps(media)}, files=handles, timeout=120)
            if not r.ok:
                print("gửi ảnh Telegram lỗi:", r.status_code, r.text[:300])
        finally:
            for h in handles.values():
                h.close()


def report_path(id_):
    return STUDIO / "output" / id_ / "ket-qua.json"


def build_prompt(id_, draft_path, d):
    chosen = d.get("chosen") or "A"
    cap = d.get("final_caption") or (d.get("caption_alt") if chosen == "B" else d.get("caption")) or ""
    spec = STUDIO / "specs" / f"{id_}.json"
    reuse = (f"\n- specs/{id_}.json ĐÃ CÓ từ trước: coi là bản nháp bố cục của admin (giữ cách gộp slide, khối, ảnh đã chọn), "
             "nhưng đối chiếu lại từng chữ, số, nguồn và sản phẩm với image_prompt + caption đã duyệt ở trên. "
             "Chỗ nào lệch thì sửa spec theo nháp hiện tại rồi mới render (nháp là bản mới nhất, spec có thể là bản cũ)."
             if spec.exists() else "")
    return f"""Dựng ảnh carousel cho bài {id_} theo đúng mục "Quy trình cho một bài" trong CLAUDE.md (bước 1-7), \
kể cả mục "Bổ sung số liệu chính thống" và "Tự kiểm tra trước khi gửi". Đọc lại CLAUDE.md trước khi làm: quy tắc vừa được cập nhật.

Nháp: {draft_path}
Lấy trường image_prompt, sources và data_points trong nháp. Admin đã duyệt bài với caption phương án {chosen} \
(chép dưới đây để hiểu ngữ cảnh và đối chiếu số/sản phẩm; chữ trong ảnh vẫn chép nguyên văn từ image_prompt):
---
{cap[:3000]}
---

Chạy tự động, không có người trả lời:
- Không hỏi lại. Prompt thiếu thông tin thì dựng theo phần đã có, ghi chỗ thiếu vào "chua_chac" của file kết quả.{reuse}
- Bước 2 (tra số liệu chính thống): ở chế độ này không có trình duyệt tích hợp. Trang chữ: đọc bằng WebFetch. \
Cần ảnh chụp bảng/trang dựng bằng JS: chụp bằng Chrome headless qua python \
(đường dẫn Chrome lấy từ engine/render.py find_chrome(), cờ --headless=new --screenshot=<file> --window-size=1400,2400 <url>), \
lưu vào references/sources/{id_}/ rồi mở ảnh ra đọc. Không chụp được thì chỉ lấy số từ phần chữ đọc được; không chắc thì không thêm.
- Ảnh sản phẩm thật chưa có trong assets/products/: chỉ tải từ trang tnc.com.vn ghi trong image_prompt, bằng python (urllib), lưu vào assets/products/. Không tải được thì dựng slide đó không có ảnh và báo lại.
- Không sửa file nào trong thư mục dự án nội dung (script ngoài tự chép ảnh, điền image_path và data_points).
- Ảnh 1200x1200 (không thêm --scale). Bước 7: chỉ để ảnh ở output/{id_}/, không tự chép.
- Xong (kể cả khi lỗi), ghi file output/{id_}/ket-qua.json, UTF-8, đúng dạng:
{{"ket_qua": "OK" hoặc "LOI <lý do>",
 "da_kiem_tra": "chữ / số liệu / tỉ lệ",
 "chua_chac": ["chỗ chưa chắc chắn, chỗ đã lược, số hãng lệch prompt..."],
 "so_lieu_bo_sung": [{{"slide": 2, "value": "24 GB", "label": "nhãn in trên ảnh", "source": "https://link-gốc-của-hãng", "as_of": "2026-12", "evidence": "references/sources/{id_}/<file>"}}]}}
 so_lieu_bo_sung chỉ gồm số TỰ THÊM ngoài prompt (theo mục Bổ sung số liệu chính thống), không có thì để [].
- Dòng cuối cùng in đúng một dòng: "KET QUA: OK" hoặc "KET QUA: LOI <lý do>", kèm "Đã kiểm tra: chữ / số liệu / tỉ lệ"."""


def read_report(id_, t0):
    """Đọc output/<id>/ket-qua.json do claude ghi trong lượt này (bỏ qua file cũ)."""
    rp = report_path(id_)
    try:
        if rp.exists() and rp.stat().st_mtime >= t0 - 5:
            r = json.loads(rp.read_text(encoding="utf-8-sig"))
            return r if isinstance(r, dict) else {}
    except (OSError, ValueError):
        pass
    return {}


def report_text(rep, last):
    lines = [f"KET QUA: {rep['ket_qua']}" if rep.get("ket_qua") else (last or "")]
    if rep.get("da_kiem_tra"):
        lines.append(f"Đã kiểm tra: {rep['da_kiem_tra']}")
    for c in rep.get("chua_chac") or []:
        lines.append(f"• Chưa chắc: {c}")
    extra = rep.get("so_lieu_bo_sung") or []
    if extra:
        lines.append("\n📊 Số liệu bổ sung (studio tự thêm từ nguồn hãng, cần duyệt trước khi đăng):")
        for x in extra:
            lines.append(f"• Slide {x.get('slide', '?')}: {x.get('value', '')} {x.get('label', '')}\n  {x.get('source', '')}")
    return "\n".join(l for l in lines if l)


def merge_data_points(d, rep):
    """Thêm số bổ sung vào data_points của nháp để QA và người duyệt đối chiếu (không trùng lặp)."""
    extra = [x for x in (rep.get("so_lieu_bo_sung") or []) if isinstance(x, dict) and x.get("value")]
    if not extra:
        return
    dps = [x for x in (d.get("data_points") or []) if x.get("added_by") != "carousel-studio"]
    for x in extra:
        dps.append({"slide": x.get("slide"), "value": x.get("value"), "label": x.get("label", ""),
                    "source": x.get("source", ""), "as_of": x.get("as_of", ""), "added_by": "carousel-studio"})
        if x.get("source") and x["source"] not in (d.get("sources") or []):
            d.setdefault("sources", []).append(x["source"])
    d["data_points"] = dps


def run(id_, force=False):
    LOGS.mkdir(exist_ok=True)
    LOCKS.mkdir(parents=True, exist_ok=True)
    log_path = LOGS / f"carousel-{id_}.log"
    lock = LOCKS / f"{id_}.lock"
    if lock.exists() and time.time() - lock.stat().st_mtime < LOCK_TTL:
        print(f"{id_}: đang dựng ở tiến trình khác, bỏ qua")
        return 0
    lock.write_text(str(os.getpid()))
    try:
        p = find_draft(id_)
        if not p:
            tg_text(f"⚠️ Dựng ảnh {id_}: không thấy nháp")
            return 1
        d = json.loads(p.read_text(encoding="utf-8-sig"))
        if d.get("image_path") and not force:
            print(f"{id_}: đã có ảnh {d['image_path']}")
            return 0
        exe = find_claude()
        if not exe:
            tg_text(f"⚠️ Dựng ảnh {id_}: không tìm thấy lệnh claude")
            return 1
        if not (STUDIO / "engine" / "render.py").exists():
            tg_text(f"⚠️ Dựng ảnh {id_}: không thấy studio ở {STUDIO}")
            return 1
        tg_text(f"🎨 Đang dựng ảnh carousel cho {id_} (phương án {d.get('chosen') or 'A'}). Xong sẽ gửi ảnh về đây, thường 5-15 phút.")
        t0 = time.time()
        cmd = [exe, "-p", build_prompt(id_, p, d), "--permission-mode", "acceptEdits",
               "--add-dir", str(ROOT), "--allowedTools", *ALLOWED_TOOLS]
        env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        with log_path.open("a", encoding="utf-8") as log:
            log.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} dựng {id_} =====\n")
            log.flush()
            try:
                rc = subprocess.run(cmd, cwd=str(STUDIO), stdout=log, stderr=subprocess.STDOUT, env=env,
                                    stdin=subprocess.DEVNULL, timeout=CLAUDE_TIMEOUT,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode
            except subprocess.TimeoutExpired:
                rc = "quá giờ"
        out_text = log_path.read_text(encoding="utf-8", errors="replace")
        last = next((ln.strip() for ln in reversed(out_text.splitlines()) if "KET QUA" in ln), "")
        rep = read_report(id_, t0)
        summary = report_text(rep, last)
        out_dir = STUDIO / "output" / id_
        pngs = sorted(f for f in out_dir.glob("slide-[0-9][0-9].png") if f.stat().st_mtime >= t0 - 5) if out_dir.exists() else []
        if rc != 0 or not pngs:
            hint = " (claude chưa đăng nhập)" if "Not logged in" in out_text else ""
            tg_text(f"⚠️ Dựng ảnh {id_} chưa xong: mã {rc}, {len(pngs)} ảnh mới{hint}.\n{summary}\nXem {log_path}")
            return 1
        if str(rep.get("ket_qua") or last).replace("KET QUA:", "").strip().upper().startswith("LOI"):
            # studio tự báo lỗi nội dung: gửi ảnh để admin xem nhưng không gắn vào nháp
            tg_photos(pngs, f"⚠️ Ảnh {id_} CHƯA DÙNG ĐƯỢC (studio báo lỗi), chưa gắn vào nháp.")
            tg_text(f"⚠️ Dựng ảnh {id_}:\n{summary}\nSửa xong chạy lại: python scripts/render_carousel.py run {id_} --force")
            return 1
        dest = ROOT / "data" / "images" / id_
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        for f in pngs:
            shutil.copy2(f, dest / f.name)
        rel = [f"data/images/{id_}/{f.name}" for f in pngs]
        # nháp có thể đã đổi thư mục (vd. đã đăng) trong lúc dựng: đọc lại rồi mới ghi
        p = find_draft(id_) or p
        d = json.loads(p.read_text(encoding="utf-8-sig"))
        d["image_path"] = f"data/images/{id_}/"
        d["images"] = rel
        merge_data_points(d, rep)
        if rep:
            d["image_report"] = rep
        p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        tg_photos([dest / f.name for f in pngs],
                  f"🖼️ Ảnh carousel {id_} ({len(pngs)} slide, phương án {d.get('chosen') or 'A'}).")
        tg_text(f"🖼️ {id_}:\n{summary}")
        print(f"{id_}: xong {len(pngs)} ảnh -> {dest}")
        return 0
    finally:
        lock.unlink(missing_ok=True)


if __name__ == "__main__":
    a = sys.argv[1:]
    force = "--force" in a
    a = [x for x in a if x != "--force"]
    if len(a) == 2 and a[0] == "start":
        print(start(a[1], force))
    elif len(a) == 2 and a[0] == "run":
        sys.exit(run(a[1], force))
    else:
        sys.exit(__doc__)
