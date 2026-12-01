# -*- coding: utf-8 -*-
"""
월말 알림 감시 — GitHub가 예약 실행(schedule)을 아예 빼먹어도 월말 알림이 반드시 나가게 한다.

배경(2026-12-01): 11/30 미국 말일 마감 뒤 예약된 월말 매매 결정(slack_alert.yml, UTC 22:00)과
통합 후보(universe_scan.yml, UTC 23:10)를 GitHub가 실행하지 않았다(실행 기록 자체가 없음 — 매일 08:00 매매 감지도 빠짐).
실패 알림(notify_failure)은 "실행됐는데 실패"만 잡아서 아무도 몰랐고, 사용자가 오후에 "슬랙 알림이 없다"로 발견.
→ 사용자 채널 + 지인 공유 채널 모두 미도착. 복구 재전송(monthend_replay.yml)으로 18:38 KST에 보냄.

두 가지 모드(표준 라이브러리 + market_time만 사용):
  check  — 감시 워크플로우(monthend_watchdog.yml)가 하루 여러 번 실행. 가장 최근 끝난 달의 월말 알림이
           (a) 시간창 안의 정상 예약 실행 성공 2개(slack_alert·universe_scan) 또는 (b) 복구 재전송 성공/진행 중
           중 하나라도 확인되면 통과. 아니면 복구 재전송을 직접 실행(workflow_dispatch)하고 사용자 채널에 알린다.
           --dry 면 판단만 출력하고 실행·알림은 하지 않는다(점검용).
  dedupe — 정상 월말 워크플로우 첫 단계. 이미 복구 재전송이 나갔으면(늦게 도착한 예약 실행) skip=true를
           GITHUB_OUTPUT에 써서 지인 채널로 같은 알림이 두 번 가지 않게 한다. 조회 실패 시엔 그냥 보낸다(누락보다 중복이 낫다).
"""
import json, os, sys, urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import market_time as mt

API = 'https://api.github.com'
REPO = os.environ.get('GITHUB_REPOSITORY', '')
TOKEN = os.environ.get('GH_TOKEN', '')
NORMAL = ('slack_alert.yml', 'universe_scan.yml')
REPLAY = 'monthend_replay.yml'
GRACE = timedelta(hours=2)      # 정상 예약(UTC 22:00·23:10)이 돌 시간을 준 뒤부터 감시
GIVE_UP = timedelta(days=4)     # 너무 지난 달은 건드리지 않음(다음 달 창이 열리면 replay도 불가)


def _req(path, method='GET', body=None):
    h = {'Accept': 'application/vnd.github+json', 'User-Agent': 'monthend-watchdog'}
    if TOKEN:
        h['Authorization'] = f'Bearer {TOKEN}'
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(API + path, data=data, headers=h, method=method)
    with urllib.request.urlopen(r, timeout=30) as res:
        txt = res.read().decode() or '{}'
        return json.loads(txt)


def _ts(s):
    return datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)


def window(now=None):
    """가장 최근 끝난 달의 (연, 월, 창 시작, 창 끝). 창 = 말일(미국) UTC 20:00 ~ 다음날 06:00 (market_time 기준과 동일)."""
    y, m = mt.latest_completed_month(now)
    d = mt.last_weekday(y, m)
    start = datetime(d.year, d.month, d.day, 20, 0, tzinfo=timezone.utc)
    return y, m, start, start + timedelta(hours=10)


def runs(wf, since):
    out = _req(f'/repos/{REPO}/actions/workflows/{wf}/runs?per_page=30')
    return [r for r in out.get('workflow_runs', []) if _ts(r['created_at']) >= since]


def decide(now, rs_normal, rs_replay, start, end):
    """순수 판단 함수(테스트용). 반환: ('ok'|'wait'|'replay'|'skip', 사유)."""
    if now < start + GRACE:
        return 'skip', '아직 월말 알림 시간이 안 됨'
    if now > end + GIVE_UP:
        return 'skip', '지난 월말이 너무 오래됨'
    if sum(1 for r in rs_replay if r.get('conclusion') == 'failure') >= 2:
        return 'skip', '복구 재전송 2회 실패 — 실패 알림이 이미 갔음, 사람 확인 필요'
    for r in rs_replay:
        if r.get('conclusion') == 'success':
            return 'ok', f"복구 재전송 성공({r['created_at']})"
        if r.get('status') in ('queued', 'in_progress', 'waiting', 'pending', 'requested'):
            return 'wait', '복구 재전송 진행 중'
    good = {}
    for wf, rs in rs_normal.items():
        inwin = [r for r in rs if start <= _ts(r['created_at']) < end and r.get('event') == 'schedule']
        if any(r.get('conclusion') == 'success' for r in inwin):
            good[wf] = True
        elif any(r.get('status') != 'completed' for r in rs if _ts(r['created_at']) >= start):
            return 'wait', f'{wf} 실행 중'
    if all(good.get(wf) for wf in NORMAL):
        return 'ok', '정상 예약 실행 2개 모두 성공'
    missing = [wf for wf in NORMAL if not good.get(wf)]
    return 'replay', f"월말 알림 미확인: {', '.join(missing)}"


def notify(text):
    try:
        hook = json.load(open('config.json', encoding='utf-8')).get('slack_webhook_url', '')
    except Exception:
        hook = ''
    if not hook:
        print('::warning::사용자 채널 웹후크 없음 — 알림 생략')
        return
    req = urllib.request.Request(hook, data=json.dumps({'text': text}).encode('utf-8'),
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=20) as r:
        print('사용자 채널 알림:', r.read().decode())


def check(dry=False):
    now = datetime.now(timezone.utc)
    y, m, start, end = window(now)
    rs_normal = {wf: runs(wf, start) for wf in NORMAL}
    rs_replay = runs(REPLAY, start)
    act, why = decide(now, rs_normal, rs_replay, start, end)
    msg = f'{y}-{m:02d} 월말 창 {start:%m-%d %H:%M}~{end:%m-%d %H:%M} UTC · 판단: {act} — {why}' + (' (점검 모드)' if dry else '')
    print(msg)
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        print(f'::notice::{msg}')      # 로그 원문은 API로 못 읽음(403) → 주석(annotation)으로 남겨 확인 가능하게
    if act != 'replay' or dry:
        return act
    _req(f'/repos/{REPO}/actions/workflows/{REPLAY}/dispatches', 'POST',
         {'ref': 'main', 'inputs': {'month': f'{y}-{m:02d}'}})
    print('복구 재전송 실행 요청 완료')
    notify(f'⚠️ *월말 알림 자동 복구* — GitHub 예약 실행이 빠져 {y}년 {m}월 월말 알림이 확인되지 않았습니다({why}).\n'
           f'지금 복구 재전송을 시작했습니다(사용자 채널 + 지인 공유 채널, {m}월 말 종가 기준 그대로). '
           f'몇 분 안에 "🔁 다시 보내는 알림"이 오지 않으면 Claude에게 알려 주세요.')
    return act


def dedupe():
    skip = False
    if os.environ.get('GITHUB_EVENT_NAME') == 'schedule':
        try:
            now = datetime.now(timezone.utc)
            _, _, start, end = window(now)
            if start <= now < end:      # 월말 창 안에서만(창 밖 예약 실행은 스크립트가 월말 알림을 안 보냄 — 주간 알림은 막지 않기)
                done = [r for r in runs(REPLAY, start)
                        if r.get('conclusion') == 'success' or r.get('status') != 'completed']
                skip = bool(done)
        except Exception as e:
            print(f'::warning::복구 재전송 조회 실패({type(e).__name__}) — 그대로 전송')
    print('이미 복구 재전송됨 → 이번 예약 실행은 보내지 않음' if skip else '중복 아님 → 정상 진행')
    out = os.environ.get('GITHUB_OUTPUT')
    if out:
        with open(out, 'a') as f:
            f.write(f'skip={"true" if skip else "false"}\n')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    mode = sys.argv[1] if len(sys.argv) > 1 else 'check'
    if mode == 'dedupe':
        dedupe()
    else:
        check(dry='--dry' in sys.argv)
