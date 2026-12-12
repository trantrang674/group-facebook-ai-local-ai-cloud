"""Kiểm tra kế hoạch tuần trước khi dùng: tỷ lệ trụ cột theo Brand Brain, lịch hợp lệ, mỗi slot có lý do và bằng chứng.

  python scripts/check_plan.py                     # kế hoạch mới nhất trong data/plans/
  python scripts/check_plan.py data/plans/2026-12-14.json

Thoát mã 1 nếu có LỖI (kế hoạch chưa được dùng). CẢNH BÁO chỉ để người duyệt xem.
"""
import datetime as dt
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INFO = ("tin_ai", "thu_thuat", "huong_dan", "thao_luan", "cau_hinh")
VALID = INFO + ("ban_hang", "case")
MAX_DEV = 10  # điểm %


def rj(p):
    return json.loads(Path(p).read_text(encoding="utf-8-sig"))


def targets():
    """Đọc tỷ lệ '- <trụ cột> N%' trong mục 'Trụ cột nội dung' của Brand Brain."""
    text = (ROOT / "brand" / "brand-brain.md").read_text(encoding="utf-8-sig")
    sec = text.split("## Trụ cột nội dung", 1)[-1].split("\n## ", 1)[0]
    return {m.group(1): int(m.group(2)) for m in re.finditer(r"^- (\w+) (\d+)%", sec, re.M)}


def product_codes():
    p = ROOT / "brand" / "products.md"
    if not p.exists():
        return set()
    codes = set()
    for ln in p.read_text(encoding="utf-8-sig").splitlines():
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if ln.startswith("|") and cells and cells[0] and cells[0] not in ("Mã",) and not set(cells[0]) <= set("-: ") and "ĐIỀN" not in cells[0]:
            codes.add(cells[0])
    return codes


def topic_count(ref, cache={}):
    f, _, n = ref.partition("#")
    if f not in cache:
        try:
            d = rj(ROOT / f)
            cache[f] = len(d if isinstance(d, list) else d.get("topics", []))
        except (OSError, ValueError):
            cache[f] = None
    return cache[f], int(n) if n.isdigit() else None


def main():
    arg = sys.argv[1] if len(sys.argv) > 1 else None
    path = Path(arg) if arg else max((ROOT / "data" / "plans").glob("*.json"))
    plan = rj(path)
    slots = plan.get("slots") or []
    err, warn = [], []
    tg = targets()
    codes = product_codes()

    if not slots:
        err.append("kế hoạch không có slot nào")
    rat = plan.get("rationale")
    if not (rat.strip() if isinstance(rat, str) else rat):
        err.append("thiếu 'rationale' (tóm tắt định hướng tuần)")

    monday = dt.date.fromisoformat(path.stem)
    days = {monday + dt.timedelta(days=i) for i in range(7)}
    per_day, sales_day, seen, refs = defaultdict(list), Counter(), set(), Counter()
    for i, s in enumerate(slots, 1):
        tag = f"slot {i} ({s.get('date')} {s.get('slot')} {s.get('pillar')})"
        p = s.get("pillar")
        if p not in VALID:
            err.append(f"{tag}: trụ cột không hợp lệ")
        try:
            d = dt.date.fromisoformat(s.get("date", ""))
            if d not in days:
                err.append(f"{tag}: ngày nằm ngoài tuần {path.stem}")
        except ValueError:
            err.append(f"{tag}: ngày sai định dạng")
            d = None
        key = (s.get("date"), s.get("slot"))
        if key in seen:
            err.append(f"{tag}: trùng ngày giờ với slot khác")
        seen.add(key)
        per_day[s.get("date")].append(s)
        if not (s.get("reason") or "").strip():
            err.append(f"{tag}: thiếu 'reason' (lý do dựa trên dữ liệu)")
        if not s.get("evidence"):
            err.append(f"{tag}: thiếu 'evidence' (tham chiếu dữ liệu)")
        if p in INFO:
            ref = s.get("topic_ref") or ""
            n_topics, idx = topic_count(ref)
            if n_topics is None or idx is None or not 1 <= idx <= n_topics:
                err.append(f"{tag}: topic_ref '{ref}' không trỏ tới chủ đề có thật")
            refs[ref] += 1
        if p == "ban_hang":
            sales_day[s.get("date")] += 1
            pr = s.get("product_ref")
            if pr is None:
                if not (s.get("angle") or "").strip():
                    err.append(f"{tag}: product_ref null thì phải có 'angle' mô tả loại máy")
                if codes:
                    warn.append(f"{tag}: products.md đã có sản phẩm nhưng slot chưa chọn product_ref")
            elif pr not in codes:
                err.append(f"{tag}: product_ref '{pr}' không có trong brand/products.md")
            if not s.get("pair_with"):
                warn.append(f"{tag}: chưa ghép với bài thông tin cùng ngày ('pair_with')")

    for day, n in per_day.items():
        if len(n) > 2:
            err.append(f"{day}: {len(n)} bài, vượt tối đa 2 bài/ngày")
    for day, n in sales_day.items():
        if n > 1:
            err.append(f"{day}: {n} bài bán hàng trong cùng ngày")
        if len(per_day[day]) == n:
            warn.append(f"{day}: chỉ có bài bán hàng, không có bài thông tin xen kẽ")
    for ref, n in refs.items():
        if n > 1:
            warn.append(f"chủ đề {ref} dùng {n} lần (kiểm tra angle có khác nhau không)")

    counted = [s for s in slots if s.get("pillar") != "case"]
    cnt = Counter(s.get("pillar") for s in counted)
    total = len(counted) or 1
    print(f"Kế hoạch {path.name}: {len(slots)} slot")
    print(f"{'trụ cột':<11}{'số bài':>7}{'thực tế':>9}{'mục tiêu':>10}")
    for p, t in tg.items():
        if p == "case":
            continue
        real = 100 * cnt.get(p, 0) / total
        flag = ""
        if abs(real - t) > MAX_DEV:
            err.append(f"tỷ lệ {p}: {real:.0f}% lệch quá ±{MAX_DEV} điểm so với mục tiêu {t}%")
            flag = "  <- lệch"
        print(f"{p:<11}{cnt.get(p, 0):>7}{real:>8.0f}%{t:>9}%{flag}")
    if not cnt.get("thao_luan"):
        err.append("tuần không có bài thảo luận/poll nào")

    for w in warn:
        print("CẢNH BÁO:", w)
    for e in err:
        print("LỖI:", e)
    print("KẾT QUẢ:", "KHÔNG ĐẠT" if err else "ĐẠT")
    sys.exit(1 if err else 0)


if __name__ == "__main__":
    main()
