# KNUTS 강의 올리기 → GitHub에서 전사 (v1, 2026-12-12)
# 노트북에서는 녹음을 1시간 MP3로 잘라 올리기만 하고, 전사는 GitHub(med1-data 「강의 전사」)가 합니다.
# 다 올리고 나면 노트북을 꺼도 됩니다. 전사가 끝나면 전사본이 앱 수업 폴더로 자동으로 들어갑니다.
#   방법 1) 강의 파일 여러 개 또는 폴더를 "강의 올리기.bat" 위에 끌어다 놓기
#   방법 2) 이 폴더의 "입력" 폴더에 하루치를 넣고 "강의 올리기.bat"을 그냥 더블클릭
# 예전처럼 노트북에서 전사하려면 "KNUTS 전사.bat" → "GitHub 올리기.bat"을 그대로 쓰면 됩니다.

param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Items)

# ───── 설정 ─────
$Repo         = "seohoe1031/med1-data"
$TAG          = "lecture-audio"     # 강의 음성을 모아 두는 GitHub 릴리스
$ChunkSeconds = 3600                # 1시간 단위 (GitHub 쪽 전사 시각 계산과 맞춰야 함)
# ────────────────

$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$here = $PSScriptRoot
$log  = Join-Path $here "전사기록.txt"
$exts = @(".mp4", ".mkv", ".mov", ".avi", ".m4v", ".mp3", ".m4a", ".wav", ".flac", ".aac", ".webm", ".ogg")

function Say($msg, $color) {
  if ($color) { Write-Host $msg -ForegroundColor $color } else { Write-Host $msg }
  try { Add-Content -LiteralPath $log -Value ((Get-Date -Format "MM-dd HH:mm") + "  " + $msg) -Encoding UTF8 } catch { }
}
function Bye($code) { Write-Host ""; Read-Host "엔터를 누르면 닫혀요"; exit $code }
function RefreshPath {
  $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
              [System.Environment]::GetEnvironmentVariable("Path", "User")
}
function Find-Tool($name) {
  foreach ($dir in @((Join-Path $here "ffmpeg\bin"), $here, (Join-Path $here "Faster-Whisper-XXL"))) {
    $p = Join-Path $dir $name
    if (Test-Path -LiteralPath $p) { return $p }
  }
  $c = Get-Command $name -ErrorAction SilentlyContinue
  if ($c) { return $c.Source }
  return $null
}
function Add-Media($path, $list) {
  if (Test-Path -LiteralPath $path -PathType Container) {
    foreach ($f in @(Get-ChildItem -LiteralPath $path -File -Recurse -ErrorAction SilentlyContinue)) {
      if (($exts -contains $f.Extension.ToLower()) -and ($f.DirectoryName -notlike "*_KNUTS") -and ($f.DirectoryName -notlike "*_임시") -and ($f.FullName -notlike "*\보내기임시\*")) { [void]$list.Add($f.FullName) }
    }
  } elseif (Test-Path -LiteralPath $path -PathType Leaf) {
    $f = Get-Item -LiteralPath $path
    if ($exts -contains $f.Extension.ToLower()) { [void]$list.Add($f.FullName) }
  }
}
function HasDate($name) {
  # 이름에 날짜(1117, 2026-11-17)가 들어 있는지 — 다른 KNUTS 스크립트와 같은 규칙
  if (-not $name) { return $false }
  return ($name -match '(^|\D)(20\d{2}[-_.]?)?(0?[1-9]|1[0-2])[-_.]?[0-3]\d(\D|$)')
}
function Get-Duration($f) {
  if ($ffprobe) {
    $d = & $ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 "$f" 2>$null
    if ($d) { return [double]$d }
  }
  return 0
}
function Get-Prompt($file) {
  # 용어힌트.txt (녹음 옆 또는 이 폴더) — 없으면 GitHub 쪽 기본 힌트를 씀
  $dir = [System.IO.Path]::GetDirectoryName($file)
  foreach ($p in @((Join-Path $dir "용어힌트.txt"), (Join-Path $here "용어힌트.txt"))) {
    if (Test-Path -LiteralPath $p) {
      $t = ((Get-Content -LiteralPath $p -Raw -Encoding UTF8) -replace "\s+", " ").Trim()
      if ($t.Length -gt 300) { $t = $t.Substring(0, 300) }
      if ($t.Length -gt 0) { return $t }
    }
  }
  return ""
}
function Show-Span($sec) {
  $t = [TimeSpan]::FromSeconds([math]::Round($sec))
  if ($t.TotalHours -ge 1) { return ("{0}시간 {1}분" -f [int]$t.TotalHours, $t.Minutes) }
  return ("{0}분" -f [math]::Max(1, $t.Minutes))
}
function WriteUtf8($path, $text) {
  [System.IO.File]::WriteAllText($path, $text, (New-Object System.Text.UTF8Encoding $false))
}

# ── 1. 도구 ──
Write-Host ""
Write-Host "■ 1/4  준비" -ForegroundColor Cyan
$ffmpeg  = Find-Tool "ffmpeg.exe"
$ffprobe = Find-Tool "ffprobe.exe"
if (-not $ffmpeg) { Say "[오류] ffmpeg.exe를 찾지 못했어요. ffmpeg.exe를 이 파일과 같은 폴더에 넣어 주세요." Red; Bye 1 }
$gh = Get-Command gh -ErrorAction SilentlyContinue
if (-not $gh) { RefreshPath; $gh = Get-Command gh -ErrorAction SilentlyContinue }
if (-not $gh) {
  Write-Host "  GitHub CLI를 설치합니다. 권한을 묻는 창이 뜨면 '예'를 눌러 주세요."
  winget install --id GitHub.cli -e --source winget --accept-source-agreements --accept-package-agreements
  RefreshPath
  $gh = Get-Command gh -ErrorAction SilentlyContinue
}
if (-not $gh) { Say "  GitHub CLI가 아직 인식되지 않아요. 이 창을 닫고 한 번만 더 실행해 주세요." Yellow; Bye 0 }
& gh auth status 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
  Write-Host "  GitHub 로그인이 필요해요. 브라우저가 열립니다. (처음 한 번)" -ForegroundColor Yellow
  & gh auth login --hostname github.com --git-protocol https --web
  & gh auth status 2>&1 | Out-Null
  if ($LASTEXITCODE -ne 0) { Say "  로그인이 안 돼서 멈춥니다." Yellow; Bye 1 }
}
Write-Host "  준비됨" -ForegroundColor Green

# ── 2. 녹음 모으기 ──
Write-Host ""
Write-Host "■ 2/4  녹음 모으기" -ForegroundColor Cyan
$queue = New-Object System.Collections.ArrayList
if ($Items -and $Items.Count -gt 0) {
  foreach ($i in $Items) { Add-Media $i $queue }
} else {
  $inbox = Join-Path $here "입력"
  if (-not (Test-Path -LiteralPath $inbox)) { New-Item -ItemType Directory -Path $inbox | Out-Null }
  Add-Media $inbox $queue
  if ($queue.Count -eq 0) {
    Write-Host "  올릴 강의 파일이 없어요." -ForegroundColor Yellow
    Write-Host "  방법 1) 강의 파일이나 폴더를 '강의 올리기.bat' 위에 끌어다 놓으세요."
    Write-Host "  방법 2) 아래 '입력' 폴더에 하루치를 넣고 다시 더블클릭하세요."
    Write-Host "          $inbox"
    Start-Process explorer.exe $inbox
    Bye 0
  }
}
$files = @($queue | Sort-Object -Unique)
if ($files.Count -eq 0) { Say "  올릴 수 있는 음성·영상 파일이 없어요." Yellow; Bye 0 }
foreach ($f in $files) { Write-Host ("   - " + [System.IO.Path]::GetFileName($f)) -ForegroundColor DarkGray }

# 릴리스에 이미 있는 파일 (이름 → 크기). 같은 이름을 덮어쓰지 않기 위해
& gh release view $TAG --repo $Repo 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
  & gh release create $TAG --repo $Repo --title "강의 음성" --notes "강의 녹음을 전사용으로 줄인 MP3(모노 16kHz)." 2>&1 | Out-Null
}
$have = @{}
foreach ($line in @(& gh api "repos/$Repo/releases/tags/$TAG" --jq '.assets[] | [.name, .size] | @tsv' 2>$null)) {
  $q = $line -split "`t"; if ($q.Count -eq 2) { $have[$q[0]] = [int64]$q[1] }
}

# ── 3. 자르고 올리고 전사 시작 ──
$tmpRoot = Join-Path $here "보내기임시"
$sent = 0; $failed = 0; $totalSec = 0
$n = 0
foreach ($file in $files) {
  $n++
  $item = Get-Item -LiteralPath $file
  Write-Host ""
  Write-Host ("■ 3/4  [" + $n + "/" + $files.Count + "] " + $item.Name) -ForegroundColor Cyan

  # 전사본 폴더 이름: 날짜 폴더 안이면 그 이름을 앞에, 그래도 날짜가 없으면 녹음 날짜(MMdd)를 앞에
  $parent = Split-Path -Leaf $item.DirectoryName
  if ((-not (HasDate $item.BaseName)) -and (HasDate $parent)) { $name = $parent + "_" + $item.BaseName } else { $name = $item.BaseName }
  $day = $item.LastWriteTime
  if (-not (HasDate $name)) { $name = $day.ToString("MMdd") + "_" + $name; Write-Host ("  이름에 날짜가 없어 녹음 날짜를 붙였어요 → " + $name) -ForegroundColor DarkGray }
  $name = ($name -replace '[\\/:*?"<>|]', '_').Trim().TrimStart('.')

  # 1시간 단위 MP3 (모노 16kHz 64kbps)
  $work = Join-Path $tmpRoot ($n.ToString() + "_" + $day.ToString("MMddHHmmss"))
  if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue }
  New-Item -ItemType Directory -Force -Path $work | Out-Null
  Write-Host "  MP3로 자르는 중…"
  $pattern = Join-Path $work ($item.BaseName + "_part%02d.mp3")
  & $ffmpeg -hide_banner -loglevel error -y -i "$($item.FullName)" -vn -ac 1 -ar 16000 -b:a 64k -f segment -segment_time $ChunkSeconds -reset_timestamps 1 "$pattern"
  $parts = @(Get-ChildItem -LiteralPath $work -Filter "*.mp3" -ErrorAction SilentlyContinue | Sort-Object Name)
  if ($parts.Count -eq 0) { Say ("  [건너뜀] " + $item.Name + " — 음성을 뽑지 못했어요.") Yellow; $failed++; continue }
  $sec = 0; foreach ($p in $parts) { $sec += (Get-Duration $p.FullName) }
  $totalSec += $sec
  Write-Host ("  조각 " + $parts.Count + "개" + $(if ($sec -gt 0) { " · " + (Show-Span $sec) } else { "" }))

  # 릴리스에 올리기 (이름 = 녹음날짜_폴더이름(영문·숫자)_p조각번호.mp3, 덮어쓰지 않음)
  $plain = ($name -replace '[^0-9A-Za-z._-]', '').Trim('._-')
  $plain = $plain -replace '^\d{4}_', ''
  if (-not $plain) { $plain = 'audio' }
  $stem0 = $day.ToString("yyyyMMdd") + "_" + $plain
  $map = [ordered]@{}
  $allUp = $true
  foreach ($p in $parts) {
    $m = [regex]::Match($p.BaseName, '_part(\d+)$')
    $pn = $(if ($m.Success) { $m.Groups[1].Value } else { "00" })
    $assetName = $stem0 + "_p" + $pn + ".mp3"; $k = 1; $done = $false
    while ($have.ContainsKey($assetName)) {
      if ($have[$assetName] -eq $p.Length) { $done = $true; break }
      $k++; $assetName = $stem0 + "_" + $k + "_p" + $pn + ".mp3"
    }
    if (-not $done) {
      $asset = Join-Path $work $assetName
      Copy-Item -LiteralPath $p.FullName -Destination $asset -Force
      Write-Host ("  올리는 중 " + $assetName + " (" + [math]::Round($p.Length / 1MB) + "MB)")
      & gh release upload $TAG "$asset" --repo $Repo 2>&1 | Out-Null
      $done = ($LASTEXITCODE -eq 0)
      Remove-Item -LiteralPath $asset -Force -ErrorAction SilentlyContinue
      if ($done) { $have[$assetName] = $p.Length; Write-Host ("  + " + $assetName) -ForegroundColor Green }
    } else {
      Write-Host ("  = " + $assetName + " (이미 올라가 있음)") -ForegroundColor DarkGray
    }
    if ($done) { $map[$p.BaseName] = $assetName } else { $allUp = $false }
  }
  if (-not $allUp) { Say ("  ! " + $item.Name + " — 음성을 다 올리지 못했어요. 인터넷을 확인하고 다시 실행하면 이어서 올려요.") Yellow; $failed++; continue }

  # GitHub 「강의 전사」 시작
  $body = [ordered]@{
    ref    = "main"
    inputs = [ordered]@{
      name   = $name
      parts  = ($map | ConvertTo-Json -Compress)
      prompt = (Get-Prompt $item.FullName)
    }
  } | ConvertTo-Json -Depth 4
  $bodyFile = Join-Path $work "_전사요청.json"
  WriteUtf8 $bodyFile $body
  $out = (& gh api -X POST "repos/$Repo/actions/workflows/transcribe.yml/dispatches" --input "$bodyFile" 2>&1) -join " "
  if ($LASTEXITCODE -eq 0) {
    Say ("  전사 시작 → " + $name) Green
    $sent++
    Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
  } else {
    Say ("  ! 전사를 시작하지 못했어요 — " + $out) Yellow
    Write-Host "    음성은 올라갔으니 다시 실행하면 올리기는 건너뛰고 전사만 시작해요." -ForegroundColor DarkGray
    $failed++
  }
}
if ((Test-Path -LiteralPath $tmpRoot) -and @(Get-ChildItem -LiteralPath $tmpRoot -Force -ErrorAction SilentlyContinue).Count -eq 0) {
  Remove-Item -LiteralPath $tmpRoot -Force -ErrorAction SilentlyContinue
}

# ── 4. 안내 ──
Write-Host ""
Write-Host "■ 4/4  끝" -ForegroundColor Cyan
Say ("  전사 시작 " + $sent + "개" + $(if ($failed -gt 0) { ", 실패 " + $failed + "개" } else { "" })) $(if ($failed -gt 0) { "Yellow" } else { "Green" })
if ($sent -gt 0) {
  Write-Host "  이제 노트북을 꺼도 돼요. 녹음은 조각마다 동시에 전사돼서, 1시간 녹음이면 20~40분 뒤 앱 수업 폴더에 들어와요." -ForegroundColor Green
  Write-Host "  원본 녹화·녹음 파일은 그대로 두었어요."
  Write-Host ("  진행 상황: https://github.com/" + $Repo + "/actions/workflows/transcribe.yml")
}
Bye 0
