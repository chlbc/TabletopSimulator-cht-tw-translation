<#
.SYNOPSIS
  英文語系檔更新後，一次完成「找差異 → 手動翻譯 → 併回繁中檔 → 驗證」的流程。

.DESCRIPTION
  1. diff_locale.py     比較 original_editable_copy 目錄下「版本最新」與「版本第二新」的檔案，輸出 diff.csv
  2. Pause              暫停，讓你手動翻譯 diff.csv 的最後一欄
  3. merge_locale.py    將翻譯後的 diff.csv 併回 zh-tw_translated.csv（直接覆寫）
  4. Pause              暫停，讓你先查看合併結果與警告
  5. validate_locale.py 以最新的英文語系檔驗證 zh-tw_translated.csv
  6. Pause              結束前暫停（執行失敗時也會暫停，方便看到錯誤訊息）

  檔名依「自然排序」決定新舊：檔名中的每一段數字都以數值比較，
  所以 v20.0.10 會排在 v20.0.9 之後，Release12 會排在 Release9 之後。
  所有檔案都以本腳本所在的資料夾為基準。
  執行方式（若被執行原則擋住）：
    powershell -ExecutionPolicy Bypass -File .\update_locale.ps1
#>

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

# 讓 Python 與 PowerShell 都以 UTF-8 輸出，中文才不會變成亂碼
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = 'utf-8'

$Python      = 'python'
$EditableDir = 'original_editable_copy'
$Translated  = 'zh-tw_translated.csv'
$DiffFile    = 'diff.csv'

function Invoke-Python {
    param(
        [string]$Script,
        [string[]]$Arguments,
        [int[]]$OkExitCodes = @(0)
    )
    Write-Host ""
    Write-Host ">>> $Python $Script $($Arguments -join ' ')" -ForegroundColor Cyan
    # 輸出導向 Out-Host，避免混進函式的回傳值（回傳值只能是結束碼）
    & $Python $Script @Arguments | Out-Host
    $code = $LASTEXITCODE
    if ($OkExitCodes -notcontains $code) {
        throw "$Script 執行失敗（結束碼 $code）。"
    }
    return $code
}

function Wait-Enter {
    param([string]$Message)
    Write-Host ""
    Read-Host $Message | Out-Null
}

# 自然排序用的鍵：把檔名中每一段數字補 0 到 12 位，再做序數（ordinal）字串比較
function Get-NaturalKey {
    param([string]$Name)
    [regex]::Replace($Name, '\d+', { param($m) $m.Value.PadLeft(12, '0') })
}

$exitCode = 0
try {
    if (-not (Get-Command $Python -ErrorAction SilentlyContinue)) {
        throw "找不到 $Python，請確認已安裝 Python 並加入 PATH。"
    }
    foreach ($f in 'diff_locale.py', 'merge_locale.py', 'validate_locale.py', $Translated) {
        if (-not (Test-Path -LiteralPath $f -PathType Leaf)) { throw "找不到檔案：$f" }
    }
    if (-not (Test-Path -LiteralPath $EditableDir -PathType Container)) {
        throw "找不到目錄：$EditableDir"
    }

    # 依自然排序（版本號依數值大小）排列檔名，取最後與第二後
    $entries = [string[]](Get-ChildItem -LiteralPath $EditableDir -File -Filter '*.csv' |
                          ForEach-Object { (Get-NaturalKey $_.Name) + "`t" + $_.Name })
    if ($entries.Count -lt 2) {
        throw "$EditableDir 目錄下至少需要 2 個 .csv 檔案，目前只有 $($entries.Count) 個。"
    }
    [Array]::Sort($entries, [System.StringComparer]::Ordinal)
    $names    = @($entries | ForEach-Object { $_.Substring($_.IndexOf("`t") + 1) })
    $latest   = Join-Path $EditableDir $names[$names.Count - 1]
    $previous = Join-Path $EditableDir $names[$names.Count - 2]

    Write-Host "新版英文檔：$latest"   -ForegroundColor Green
    Write-Host "舊版英文檔：$previous" -ForegroundColor Green

    # 1. 比較新舊英文語系檔，輸出差異
    $null = Invoke-Python 'diff_locale.py' @($previous, $latest, '-o', $DiffFile, '--include-desc-changes')

    # 2. 暫停：手動翻譯 diff.csv
    Write-Host ""
    Write-Host "請翻譯 $DiffFile 的最後一欄並存檔（存成 UTF-8），完成後再繼續。" -ForegroundColor Yellow
    Wait-Enter "翻譯完成後按 Enter 繼續（Ctrl+C 可中止）"

    # 3. 將翻譯併回繁體中文語系檔（結束碼 2 代表有警告，仍會繼續）
    $mergeCode = Invoke-Python 'merge_locale.py' @($Translated, $latest, $DiffFile, '-o', $Translated) -OkExitCodes @(0, 2)
    if ($mergeCode -eq 2) {
        Write-Host "merge_locale.py 有警告項目，請查看上方輸出。" -ForegroundColor Yellow
    }

    # 4. 暫停：先看合併結果
    Wait-Enter "請先確認合併結果，按 Enter 繼續驗證（Ctrl+C 可中止）"

    # 5. 驗證
    $null = Invoke-Python 'validate_locale.py' @($latest, $Translated)
    Write-Host ""
    Write-Host "全部完成：驗證通過。" -ForegroundColor Green
}
catch {
    $exitCode = 1
    Write-Host ""
    Write-Host "發生錯誤：$($_.Exception.Message)" -ForegroundColor Red
}
finally {
    # 6. 結束前暫停（成功或失敗都會執行）
    Wait-Enter "按 Enter 結束"
}
exit $exitCode
