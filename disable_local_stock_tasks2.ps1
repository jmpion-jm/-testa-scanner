# 로컬 주식 알림 작업 끄기 2차 (2026-09-30) — 관리자 권한 PowerShell에서 실행
# 1차(Disable-ScheduledTask)가 "Access is denied"로 실패: 이 작업들은 S4U(로그인 없이 실행)로 등록돼
# 설정 변경이 막힌다. 순서: ① schtasks로 '사용 안 함' 시도 → ② 실패하면 설정을 XML로 백업한 뒤 삭제.
# 백업은 주식정보\로컬작업_백업\ 에 남는다. 되살리기: Register-ScheduledTask -TaskName <이름> -Xml (Get-Content <파일> -Raw)

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    Write-Host '관리자 권한 창이 아닙니다. PowerShell을 "관리자 권한으로 실행"으로 다시 여세요.' -ForegroundColor Red
    Read-Host '엔터를 누르면 창이 닫힙니다'
    exit 1
}

$names = @(
  'Slack_Alert_Bot', 'Stock Signals_알림봇', 'Stock_Alert_Bot', 'Stock_Signals_Bot',
  'Stock_Monthly_28', 'Stock_Monthly_29', 'Stock_Monthly_30', 'Stock_Monthly_31', 'Stock_Weekly_Friday',
  '주식알림_월말_28일', '주식알림_월말_29일', '주식알림_월말_30일', '주식알림_월말_31일', '주식알림_주간_금요일'
)
$backup = Join-Path $PSScriptRoot '로컬작업_백업'
New-Item -ItemType Directory -Force -Path $backup | Out-Null

foreach ($n in $names) {
  $t = Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue
  if (-not $t) { Write-Host "없음(이미 삭제됨): $n"; continue }
  if ($t.State -eq 'Disabled') { Write-Host "이미 사용 안 함: $n"; continue }

  schtasks /Change /TN "$n" /DISABLE 2>$null | Out-Null
  if ((Get-ScheduledTask -TaskName $n).State -eq 'Disabled') { Write-Host "사용 안 함: $n" -ForegroundColor Green; continue }

  try {
    Export-ScheduledTask -TaskName $n | Out-File -Encoding utf8 (Join-Path $backup "$n.xml")
    Unregister-ScheduledTask -TaskName $n -Confirm:$false -ErrorAction Stop
    Write-Host "백업 후 삭제: $n" -ForegroundColor Green
  } catch {
    Write-Host "실패: $n — $($_.Exception.Message)" -ForegroundColor Red
  }
}

Write-Host ''
Write-Host '남은 활성 주식 작업(비어 있어야 정상):'
Get-ScheduledTask | Where-Object { $_.State -ne 'Disabled' -and (($_.Actions | ForEach-Object { "$($_.Execute) $($_.Arguments)" }) -match '주식정보|run_alert|run_monthly|run_portfolio') } | Select-Object -ExpandProperty TaskName
Write-Host "(백업 폴더: $backup)"
Read-Host '엔터를 누르면 창이 닫힙니다'
