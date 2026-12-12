"""Lấy số liệu fanpage qua Meta Graph API vào data/metrics/. Chỉ ĐỌC, không đăng gì.

Dùng:
  python scripts/collect_metrics.py              # 35 ngày gần nhất (bài cũ vẫn được cập nhật số liệu)
  python scripts/collect_metrics.py --days 62    # dùng cho báo cáo tháng

Cần trong .env: META_PAGE_ID, META_PAGE_ACCESS_TOKEN (Page Access Token dài hạn,
quyền pages_read_engagement + read_insights). Tùy chọn: META_GRAPH_VERSION (mặc định v23.0).

Ghi ra:
  data/metrics/posts.json       số liệu từng bài trên page, khóa = id bài Facebook; có draft_id nếu
                                khớp được với bài trong data/queue/posted/ (theo post_url hoặc caption)
  data/metrics/page_daily.json  số liệu cấp page theo ngày (giờ VN)
  data/metrics/_last_run.json   thời điểm chạy, số bài, chỉ số Meta không hỗ trợ, lỗi
Danh sách chỉ số đọc từ config/meta_metrics.txt (nếu có). Meta hay đổi/bỏ chỉ số: chỉ số nào bị
từ chối thì script bỏ qua và ghi vào _last_run.json, không làm hỏng cả lần chạy.
Không bao giờ in token.
"""
import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
OUT = ROOT / "data" / "metrics"
POSTED = ROOT / "data" / "queue" / "posted"
CFG = ROOT / "config" / "meta_metrics.txt"
VN = timezone(timedelta(hours=7))
T = 30

DEFAULT_POST_METRICS = [
    "post_media_view",              # lượt xem (Meta đã bỏ post_impressions*)
    "post_clicks",
    "post_reactions_by_type_total",
]
DEFAULT_PAGE_METRICS = [
    "page_total_media_view_unique",  # người xem duy nhất (thay page_impressions_unique)
    "page_media_view",
    "page_post_engagements",
    "page_daily_follows_unique",
    "page_daily_unfollows_unique",
    "page_follows",
]


class GraphError(Exception):
    def __init__(self, status, code, message):
        super().__init__(f"HTTP {status}, mã {code}: {message}")
        self.code = code


def load_metric_lists():
    post, page = list(DEFAULT_POST_METRICS), list(DEFAULT_PAGE_METRICS)
    if CFG.exists():
        p2, g2 = [], []
        for line in CFG.read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if line.startswith("post:"):
                p2.append(line[5:].strip())
            elif line.startswith("page:"):
                g2.append(line[5:].strip())
        post, page = p2 or post, g2 or page
    return post, page


class Graph:
    def __init__(self, token, version):
        self.token = token
        self.base = f"https://graph.facebook.com/{version}"

    def get(self, path_or_url, **params):
        url = path_or_url if path_or_url.startswith("http") else f"{self.base}/{path_or_url}"
        if "access_token=" not in url:
            params["access_token"] = self.token
        for attempt in range(3):
            try:
                r = requests.get(url, params=params, timeout=T)
            except requests.RequestException as e:  # không in URL vì có token
                if attempt == 2:
                    raise GraphError(0, "network", type(e).__name__) from None
                time.sleep(3 * (attempt + 1))
                continue
            if r.status_code == 200:
                return r.json()
            try:
                err = r.json().get("error", {})
            except ValueError:
                err = {}
            code = err.get("code")
            if code in (4, 17, 32, 613) and attempt < 2:  # giới hạn tốc độ
                time.sleep(20 * (attempt + 1))
                continue
            raise GraphError(r.status_code, code, str(err.get("message", r.text[:200]))[:300])
        raise GraphError(0, "retry", "hết lượt thử")

    def paged(self, path, **params):
        data = self.get(path, **params)
        while True:
            yield from data.get("data", [])
            nxt = data.get("paging", {}).get("next")
            if not nxt:
                return
            data = self.get(nxt)


def insights(g, obj_id, metrics, bad, **params):
    """Đọc nhiều chỉ số; nếu Meta từ chối cả gói thì thử từng chỉ số, ghi chỉ số hỏng vào bad."""
    want = [m for m in metrics if m not in bad]
    if not want:
        return []
    try:
        return g.get(f"{obj_id}/insights", metric=",".join(want), **params).get("data", [])
    except GraphError as e:
        if e.code != 100:
            raise
        if len(want) == 1:
            bad[want[0]] = str(e)
            return []
    out = []
    for m in want:
        try:
            out += g.get(f"{obj_id}/insights", metric=m, **params).get("data", [])
        except GraphError as e:
            if e.code == 100:
                bad[m] = str(e)
            else:
                raise
    return out


def norm(s):
    s = (s or "").lower()
    s = re.sub(r"https?://\S+", " ", s)
    s = re.sub(r"[^\w]+", " ", s, flags=re.UNICODE)
    return re.sub(r"\s+", " ", s).strip()


def load_posted():
    drafts = []
    for f in sorted(POSTED.glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        cap = d.get("final_caption") or (d.get("caption_alt") if d.get("chosen") in ("B", "b") else None) or d.get("caption")
        drafts.append({"id": d.get("id", f.stem), "pillar": d.get("pillar"), "slot": d.get("slot"),
                       "date": d.get("date"), "post_url": d.get("post_url") or "", "cap": norm(cap)})
    return drafts


def match(post, drafts):
    pid = post["id"]
    nums = set(pid.split("_"))
    link = (post.get("permalink_url") or "").rstrip("/")
    for d in drafts:
        u = d["post_url"].rstrip("/")
        if not u:
            continue
        if link and (u == link or link in u or u in link):
            return d, "post_url"
        if any(n and len(n) > 6 and n in u for n in nums - {os.environ.get("META_PAGE_ID", "")}):
            return d, "post_url"
    msg = norm(post.get("message"))
    if msg:
        for d in drafts:
            head = d["cap"][:80]
            if len(head) >= 30 and (head in msg or msg[:80] in d["cap"]):
                return d, "caption"
    return None, None


def to_vn(iso):
    dt = datetime.strptime(iso, "%Y-%m-%dT%H:%M:%S%z").astimezone(VN)
    return dt.strftime("%Y-%m-%d %H:%M"), dt.hour, dt.strftime("%a")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=35)
    a = ap.parse_args()
    page_id, token = os.getenv("META_PAGE_ID", "").strip(), os.getenv("META_PAGE_ACCESS_TOKEN", "").strip()
    if not page_id or not token:
        print("[metrics] bỏ qua: thiếu META_PAGE_ID hoặc META_PAGE_ACCESS_TOKEN trong .env")
        return 0
    g = Graph(token, os.getenv("META_GRAPH_VERSION", "v23.0").strip())
    post_metrics, page_metrics = load_metric_lists()
    OUT.mkdir(parents=True, exist_ok=True)
    now = datetime.now(VN)
    since = int((now - timedelta(days=a.days)).timestamp())
    until = int(now.timestamp())
    run = {"fetched_at": now.isoformat(timespec="seconds"), "days": a.days, "errors": [],
           "unsupported_post_metrics": {}, "unsupported_page_metrics": {}}

    # 1) thông tin page
    try:
        info = g.get(page_id, fields="name,followers_count,fan_count")
        run["page"] = {"name": info.get("name"), "followers_count": info.get("followers_count"),
                       "fan_count": info.get("fan_count")}
    except GraphError as e:
        run["errors"].append(f"page info: {e}")
        if e.code in (190, 102):
            (OUT / "_last_run.json").write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
            print("[metrics] LỖI token (hết hạn hoặc sai). Tạo lại Page Access Token rồi chạy lại.")
            return 1

    # 2) bài viết + insights từng bài
    posts_path = OUT / "posts.json"
    store = json.loads(posts_path.read_text(encoding="utf-8")) if posts_path.exists() else {}
    drafts = load_posted()
    fields = ("id,created_time,message,permalink_url,status_type,shares,"
              "reactions.summary(total_count).limit(0),comments.summary(total_count).limit(0)")
    n = 0
    try:
        for p in g.paged(f"{page_id}/posts", fields=fields, since=since, until=until, limit=50):
            created, hour, wd = to_vn(p["created_time"])
            row = store.get(p["id"], {})
            row.update({
                "post_id": p["id"], "created_vn": created, "hour_vn": hour, "weekday": wd,
                "permalink_url": p.get("permalink_url"), "status_type": p.get("status_type"),
                "message_head": (p.get("message") or "")[:160],
                "reactions": p.get("reactions", {}).get("summary", {}).get("total_count"),
                "comments": p.get("comments", {}).get("summary", {}).get("total_count"),
                "shares": (p.get("shares") or {}).get("count", 0),
                "updated_at": run["fetched_at"],
            })
            try:
                for m in insights(g, p["id"], post_metrics, run["unsupported_post_metrics"]):
                    vals = m.get("values") or [{}]
                    row[m["name"]] = vals[-1].get("value")
            except GraphError as e:
                run["errors"].append(f"insights {p['id']}: {e}")
            d, how = match(p, drafts)
            if d:
                row.update({"draft_id": d["id"], "pillar": d["pillar"], "planned_slot": d["slot"], "matched_by": how})
            store[p["id"]] = row
            n += 1
    except GraphError as e:
        run["errors"].append(f"posts: {e}")
    posts_path.write_text(json.dumps(dict(sorted(store.items(), key=lambda kv: kv[1].get("created_vn", ""))),
                                     ensure_ascii=False, indent=2), encoding="utf-8")
    run["posts_updated"] = n
    run["posts_matched_to_drafts"] = sum(1 for r in store.values() if r.get("draft_id"))

    # 3) số liệu cấp page theo ngày (Meta giới hạn khoảng 90 ngày mỗi lần gọi)
    daily_path = OUT / "page_daily.json"
    daily = json.loads(daily_path.read_text(encoding="utf-8")) if daily_path.exists() else {}
    try:
        for m in insights(g, page_id, page_metrics, run["unsupported_page_metrics"],
                          period="day", since=since, until=until):
            for v in m.get("values", []):
                day = v.get("end_time", "")[:10]
                if day:
                    daily.setdefault(day, {})[m["name"]] = v.get("value")
    except GraphError as e:
        run["errors"].append(f"page insights: {e}")
    daily_path.write_text(json.dumps(dict(sorted(daily.items())), ensure_ascii=False, indent=2), encoding="utf-8")

    (OUT / "_last_run.json").write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[metrics] {n} bài cập nhật, {run['posts_matched_to_drafts']} bài khớp nháp, "
          f"{len(run['unsupported_post_metrics']) + len(run['unsupported_page_metrics'])} chỉ số không hỗ trợ, "
          f"{len(run['errors'])} lỗi")
    return 0


if __name__ == "__main__":
    sys.exit(main())
