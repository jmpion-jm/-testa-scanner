# 로컬 주식 알림 작업 일괄 비활성화 (2026-09-26) — 관리자 권한 PowerShell에서 실행
# 이유: 월봉매매법은 GitHub Actions가 말일 미국장 마감 후 정확한 시각에 실행한다.
#       아래 로컬 작업은 중복이거나(주간·월말 알림), 미국 개장 전에 미완성 월봉으로 "매매 결정" 알림을 보내거나,
#       더 이상 쓰지 않는 예전 봇(C:\AI\slack_alert_bot)이다. 지우지 않고 '사용 안 함'만 한다(나중에 다시 켤 수 있음).
$names = @(
  'Slack_Alert_Bot', 'Stock Signals_알림봇', 'Stock_Alert_Bot', 'Stock_Signals_Bot',
  'Stock_Monthly_28', 'Stock_Monthly_29', 'Stock_Monthly_30', 'Stock_Monthly_31', 'Stock_Weekly_Friday',
  '주식알림_월말_28일', '주식알림_월말_29일', '주식알림_월말_30일', '주식알림_월말_31일', '주식알림_주간_금요일'
)
foreach ($n in $names) {
  try {
    Disable-ScheduledTask -TaskName $n -ErrorAction Stop | Out-Null
    Write-Host "사용 안 함: $n"
  } catch {
    Write-Host "실패: $n — $($_.Exception.Message)" -ForegroundColor Red
  }
}
Write-Host ''
Write-Host '남은 활성 주식 작업(비어 있어야 정상):'
Get-ScheduledTask | Where-Object { $_.State -ne 'Disabled' -and (($_.Actions | ForEach-Object { "$($_.Execute) $($_.Arguments)" }) -match '주식정보|run_alert|run_monthly|run_portfolio') } | Select-Object -ExpandProperty TaskName
Read-Host '엔터를 누르면 창이 닫힙니다'
