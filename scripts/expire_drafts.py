"""Hết tuần mà bài chưa duyệt thì mặc định chuyển sang "Bỏ" (data/queue/rejected/).

Bài còn ở pending/ hoặc sent/ có `date` trước thứ Hai của tuần hiện tại sẽ được chuyển sang rejected/,
gắn `auto_expired: true` và `reject_note`. KHÔNG ghi vào feedback.jsonl: đây không phải lý do bỏ của người duyệt,
nên agent không học gì từ các bài này.

  python scripts/expire_drafts.py            # chuyển
  python scripts/expire_drafts.py --dry-run  # chỉ liệt kê

Được gọi tự động trong dashboard.py (mỗi lần tải trạng thái) và sync_supabase.py (trước khi push lên web nhân viên).
"""
import datetime as dt
import json
import os
import sys
from pathlib import Path

ROOT = Path(os.getenv("PROJECT_ROOT") or Path(__file__).resolve().parent.parent)
Q = ROOT / "data" / "queue"
OPEN = ("pending", "sent")


def week_start(today=None):
    today = today or dt.date.today()
    return today - dt.timedelta(days=today.weekday())  # thứ Hai tuần này


def draft_date(d, p):
    for s in (d.get("date"), p.stem[:10]):
        try:
            return dt.date.fromisoformat(str(s)[:10])
        except (TypeError, ValueError):
            continue
    return None


def expire(dry=False, today=None):
    monday = week_start(today)
    moved = []
    for folder in OPEN:
        for p in sorted((Q / folder).glob("*.json")):
            try:
                d = json.loads(p.read_text(encoding="utf-8-sig"))
            except Exception:  # noqa: BLE001
                continue
            day = draft_date(d, p)
            if not day or day >= monday:
                continue
            moved.append(d.get("id", p.stem))
            if dry:
                continue
            d.pop("_folder", None)
            d.pop("_mtime", None)
            d["status"] = "rejected"
            d["auto_expired"] = True
            d["reject_note"] = d.get("reject_note") or f"Tự động bỏ: hết tuần ({monday - dt.timedelta(days=7)} .. {monday - dt.timedelta(days=1)}) mà chưa duyệt"
            dest = Q / "rejected" / p.name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
            p.unlink()
    return moved


if __name__ == "__main__":
    dry = "--dry-run" in sys.argv
    ids = expire(dry)
    print(("sẽ bỏ" if dry else "đã bỏ") + f" {len(ids)} bài quá tuần chưa duyệt" + (": " + ", ".join(ids) if ids else ""))
