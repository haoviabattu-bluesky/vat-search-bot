# Chạy bot VAT TÁCH RỜI khỏi shell gọi nó (agent bị ngắt / hết lượt thì bot vẫn chạy tiếp).
#   powershell -NoProfile -ExecutionPolicy Bypass -File .\run_vat.ps1 -Tab Tab1 -Rows 2-30 -Country gb
# In ra PID + đường dẫn log; theo dõi bằng cách đọc log, KHÔNG giữ process.
param(
    [Parameter(Mandatory = $true)][string]$Tab,
    [Parameter(Mandatory = $true)][string]$Rows,
    [string]$Country = "gb",
    [int]$Split = 0,   # >0: chạy đa luồng, mỗi vùng $Split dòng = 1 Chrome riêng
    [string]$SheetId = "",   # trống = SHEET_ID trong .env
    [string]$Domain = "",    # trống = MAIL_DOMAIN trong .env
    [string]$Python = ""     # trống = .venv của repo, không có thì python trên PATH
)
$root = $PSScriptRoot
$venvPy = Join-Path $root ".venv\Scripts\python.exe"
$py = if ($Python) { $Python } elseif (Test-Path $venvPy) { $venvPy } else { "python" }
$logDir = Join-Path $root "logs"
New-Item -ItemType Directory -Force $logDir | Out-Null
$safeTab = $Tab -replace '[^A-Za-z0-9]', ''
$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$log = Join-Path $logDir "run_${safeTab}_${Rows}_$stamp.log"
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONPATH = ""
$argList = @("`"$root\src\main.py`"", "--tabs", "`"$Tab`"", "--rows", $Rows, "--country", $Country, "--split", $Split)
if ($SheetId) { $argList += @("--sheet-id", $SheetId) }
if ($Domain) { $argList += @("--domain", $Domain) }
$p = Start-Process -FilePath $py -ArgumentList $argList -WorkingDirectory $root `
    -RedirectStandardOutput $log -RedirectStandardError "$log.err" -WindowStyle Hidden -PassThru
Write-Output "PID=$($p.Id)"
Write-Output "LOG=$log"
