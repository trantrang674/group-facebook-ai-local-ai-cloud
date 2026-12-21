# Lịch chạy (Task Scheduler):
#   Thứ Hai 06:30  : powershell -File scripts\run_daily.ps1 weekly   (thu thập dữ liệu tuần trước + /weekly)
#   Hằng ngày 07:00: powershell -File scripts\run_daily.ps1 daily    (soạn bài nháp cho slot hôm nay)
#   Ngày 1 hằng tháng: powershell -File scripts\run_daily.ps1 monthly
param([string]$Mode = "daily")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
New-Item -ItemType Directory -Force logs | Out-Null
$log = "logs\$Mode-$(Get-Date -Format yyyy-MM-dd).log"
# Python in tiếng Việt ra log: ép UTF-8 (chạy nền mặc định cp1252 sẽ lỗi UnicodeEncodeError)
$env:PYTHONUTF8 = "1"; $env:PYTHONIOENCODING = "utf-8"; $env:PYTHONUNBUFFERED = "1"

# Chạy python qua cmd để stderr vào log (PowerShell 5.1 coi dòng stderr đầu tiên là lỗi và
# chỉ báo "Traceback (most recent call last):"); lỗi thì báo kèm dòng cuối của traceback.
function Invoke-Py([string]$PyArgs) {
    $before = if (Test-Path $log) { (Get-Content $log -Encoding utf8).Count } else { 0 }
    cmd /c "python $PyArgs >> `"$log`" 2>&1"
    if ($LASTEXITCODE -ne 0) {
        $last = Get-Content $log -Encoding utf8 | Select-Object -Skip $before | Where-Object { $_.Trim() } | Select-Object -Last 1
        throw "python $PyArgs thất bại: $last"
    }
}

# Tìm claude: PATH, rồi bản đi kèm app Claude desktop (bản mới nhất)
$claude = (Get-Command claude -ErrorAction SilentlyContinue).Source
if (-not $claude) {
    $claude = Get-ChildItem "$env:LOCALAPPDATA\Claude-Data\*\claude-code\*\*\claude.exe" -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime | Select-Object -Last 1 -ExpandProperty FullName
}
if (-not $claude) { throw "Không tìm thấy lệnh claude" }

try {
    if ($Mode -eq "weekly") { Invoke-Py "scripts\collect_sources.py" }
    # số liệu fanpage qua Meta Graph API (lỗi ở bước này không làm dừng quy trình)
    if ($Mode -eq "weekly") { try { Invoke-Py "scripts\collect_metrics.py" } catch { } }
    if ($Mode -eq "monthly") { try { Invoke-Py "scripts\collect_metrics.py --days 62" } catch { } }
    & $claude -p "/$Mode" --permission-mode acceptEdits `
        --allowedTools "Read" "Write" "Edit" "Glob" "Grep" "WebSearch" "Task" *>> $log
    if ($LASTEXITCODE -ne 0) {
        $hint = if (Select-String -Path $log -Pattern 'Not logged in' -Quiet) { " (claude chưa đăng nhập: mở terminal chạy '$claude' rồi /login)" } else { "" }
        throw "claude -p /$Mode thất bại, mã $LASTEXITCODE$hint. Xem $log"
    }
    # đồng bộ lên Supabase để nhân viên thấy ngay (lỗi đồng bộ không làm hỏng cả quy trình)
    try { Invoke-Py "scripts\sync_supabase.py both" } catch { }
    if ($Mode -eq "daily") { Invoke-Py "scripts\telegram_bot.py send" }
    elseif ($Mode -eq "weekly") { Invoke-Py "scripts\telegram_bot.py notify-weekly" }
    else { Invoke-Py "scripts\telegram_bot.py notify `"Đã chạy xong /$Mode. Xem reports/ và dashboard.`"" }
}
catch {
    # chạy lỗi thì xoá dấu "đã chạy hôm nay" để có thể nhắn "oke chạy daily đi" chạy lại
    if ($Mode -eq "daily") { Remove-Item "data\.daily_ran" -ErrorAction SilentlyContinue }
    python scripts\telegram_bot.py notify "Lỗi khi chạy /$Mode : $($_.Exception.Message)"
    throw
}
