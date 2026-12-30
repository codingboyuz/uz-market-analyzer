# UZ Market Analyzer: hammasini bitta buyruq bilan ishga tushirish (Windows PowerShell).
#   powershell -ExecutionPolicy Bypass -File scripts\start-all.ps1          # dashboard + worker
#   powershell -ExecutionPolicy Bypass -File scripts\start-all.ps1 -Dev     # frontend dev rejimda
# Har biri alohida oynada ochiladi; to'xtatish uchun oynani yoping (yoki Ctrl+C).
# Worker: kunduzi yangilash/ogohlantirish/yangiliklar, kechasi tarixni to'ldirish, shanba ML tajriba.
# Diqqat: worker ishlayotganda `uzma backfill` ni qo'lda alohida ishga tushirmang —
# openinfo'ga bir vaqtda faqat bitta so'rov bo'lishi kerak (worker o'zi tarixni to'ldiradi).
param([switch]$Dev, [switch]$NoWorker)

$root = Split-Path -Parent $PSScriptRoot
$uzma = Join-Path $root ".venv\Scripts\uzma.exe"
$front = Join-Path $root "frontend"

Start-Process powershell -WorkingDirectory $root -ArgumentList "-NoExit", "-Command", "& '$uzma' api"
if (-not $NoWorker) {
    Start-Process powershell -WorkingDirectory $root -ArgumentList "-NoExit", "-Command", "& '$uzma' worker"
}
if ($Dev) {
    Start-Process powershell -WorkingDirectory $front -ArgumentList "-NoExit", "-Command", "npm run dev"
} else {
    if (-not (Test-Path (Join-Path $front ".next\BUILD_ID"))) {
        Push-Location $front; npm run build; Pop-Location
    }
    Start-Process powershell -WorkingDirectory $front -ArgumentList "-NoExit", "-Command", "npm run start"
}
Write-Host "Dashboard: http://localhost:3000  ·  API: http://127.0.0.1:8000"
