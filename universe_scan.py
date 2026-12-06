# -*- coding: utf-8 -*-
"""
3개 유니버스 합친 월말 매수 후보 — 나스닥100 ∪ S&P500 ∪ 김학주 관심종목(미국)을 하나로 합쳐 1군·2군·박스권으로 정렬.

배경(2026-10-11 사용자 요청 "만들어줘"): 나스닥100·S&P500 스캔은 각자 채널로 돌파·지지만 보여줘서 어느 게 1군인지
알 수 없었고, 1군 순위는 김학주 종목(integrated_scan)에만 있었다. 10/1에 손으로 계산했던 "세 곳 합친 1군 22종목"을
매달 자동으로 만든다. 판정 기준은 integrated_scan과 동일(같은 함수 사용):
  - 신호  = book_patterns.buy_signal (월말 종가 확정 돌파·10이평 지지) — 진행 중인 달 제외(completed_index)
  - 1군   = 지금 상승이 원서 패턴 완성 후킹으로 시작(book_patterns.last_breakout_pattern)
  - 3군   = 📦박스권(book_patterns.in_box) / 나머지 2군
  - 미국 종목만(9/26 결정), 장기 보유 GOOGL 제외(10/3 결정). 매출·실적은 순위에 안 씀.
월봉은 일봉에서 만든다(monthly_data — 야후 월봉 오류, 10/1). 보유종목 정보는 넣지 않는다(공유 채널용).

실행: python universe_scan.py            (콘솔)
      python universe_scan.py slack      (김학주 채널로 전송)
      python universe_scan.py share      (공유 채널에만 — 매수 + 매도)
      python universe_scan.py csv       (영웅문용 1군 CSV → C:\\KiwoomGlobal\\temp\\tier1_all.csv, PC에서)
"""
import sys, os, json, warnings, urllib.request, time
warnings.filterwarnings('ignore')
import pandas as pd
import yfinance as yf

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import monthly_data
import book_patterns as bkp
import market_time as mt

CFG = json.load(open(os.path.join(BASE, 'config.json'), encoding='utf-8'))
STOCKS = CFG.get('stocks', {})
LONG_HOLD = {'GOOGL'}
# 참고 구간(2026-10-17 사용자 결정 — 규칙 아님, 표시·정렬만): 신호 때 10이평 대비 +5~30%.
# 근거(S&P500∪나스닥100 30년, 청산 완료 29,744건): 다음 달 바로 손절 비율 0~5% 33.7% / 5~15% 14.3% / 15~30% 5.8%,
# 평균 수익 +9.2% / +12.8% / +25.4%. 대신 손절 시 손실은 −7% / −12% / −22%로 커짐 → 멀수록 금액은 작게.
REF_BAND = (5.0, 30.0)
REF_MARK = '🎯'


def in_band(c) -> bool:
    return REF_BAND[0] <= c['pct'] < REF_BAND[1]


TIER_LABEL = {1: '🥇 1군 — 원서 패턴 완성으로 시작한 상승', 2: '🥈 2군 — 원서 매수 신호', 3: '🥉 3군 — 📦박스권 안(후순위)'}


def completed_index(d) -> int:
    last = len(d) - 1
    if d.index[last].to_period('M') == pd.Period(mt.us_ref_date(), 'M') and not mt.is_monthend_after_close():
        return last - 1
    return last


def universe() -> dict:
    import sp500_scan, nasdaq100_scan
    src = {}
    # 출처 표기 순서: 김학주 → 나스닥 → S&P (사용자 요청 2026-10-11)
    for t in STOCKS:
        if not (t[0].isdigit() or '.' in t):
            src.setdefault(t, []).append('김학주')
    for t in nasdaq100_scan.get_ndx100_tickers():
        src.setdefault(t, []).append('나스닥')
    for t in sp500_scan.get_sp500_tickers():
        src.setdefault(t, []).append('S&P')
    return {t: v for t, v in src.items() if t not in LONG_HOLD}


SECTOR_KO = {'Technology': '기술', 'Communication Services': '통신·미디어', 'Consumer Cyclical': '경기소비재',
             'Consumer Defensive': '필수소비재', 'Energy': '에너지', 'Financial Services': '금융',
             'Healthcare': '헬스케어', 'Industrials': '산업재', 'Real Estate': '부동산',
             'Basic Materials': '소재', 'Utilities': '유틸리티'}


# 한글 종목명표(2026-11-28 사용자 요청 "티커와 영어종목, 한글이름"): 네이버 증권에서 미리 받아 둔 고정 파일.
# 월말 실행 때 외부 조회 없이 읽기만 한다(실패 지점 줄이기). 새 편입 종목이 없으면 config 한글명 → 없으면 영문만.
try:
    NAMES_KO = json.load(open(os.path.join(BASE, 'us_names_ko.json'), encoding='utf-8'))
except Exception:
    NAMES_KO = {}


def display_name(t: str, eng: str) -> str:
    """'영문명 (한글명)' — 한글명이 없으면 영문만."""
    eng = ' '.join((eng or t).split(' - ')[0].split())        # "ASML Holding N.V. - New York ..." 꼬리·중복 공백 제거
    if len(eng) > 26:                                         # 단어 중간에서 자르지 않기
        eng = eng[:26].rsplit(' ', 1)[0]
    eng = eng.rstrip(' ,')
    ko = NAMES_KO.get(t) or (STOCKS[t][0] if t in STOCKS else '')
    return f'{eng} ({ko})' if ko and ko != eng else eng


def info(t: str) -> tuple:
    """(이름, 업종) — 이름은 '야후 영문명 (한글명)'. 업종은 분산 판단용이라
    모든 종목을 같은 기준(야후 sector → 한글)으로 묶는다(김학주 config 업종은 세부 테마라 섞으면 같은 업종이 갈라짐)."""
    eng, sec = t, '-'
    try:
        i = yf.Ticker(t).info
        eng = i.get('shortName') or t
        sec = SECTOR_KO.get(i.get('sector'), i.get('sector') or '-')
    except Exception:
        if t in STOCKS:
            sec = STOCKS[t][1]
    return display_name(t, eng), sec


def scan() -> tuple:
    src = universe()
    tickers = sorted(src)
    out, sells, err, month = [], [], [], None
    for i in range(0, len(tickers), 100):
        chunk = tickers[i:i + 100]
        try:
            raw = monthly_data.download(chunk, '3y')
        except Exception as e:
            err.append((f'{chunk[0]}~', str(e)[:60]))
            continue
        for t in chunk:
            try:
                if t not in raw.columns.get_level_values(0):
                    continue
                df = raw[t][['Open', 'High', 'Low', 'Close', 'Volume']].dropna(subset=['Close'])
                if len(df) < 13:
                    continue
                d = bkp.prepare(df)
                k = completed_index(d)
                sig = bkp.buy_signal(d, k)
                month = d.index[k].strftime('%Y-%m')
                # 매도 신호(2026-11-01 사용자 요청: 공유자가 매수·매도를 같이 보고 선택) — 원서 매도 규칙 그대로
                # 지난달 종가 10이평 위 → 이번 달 종가 아래(월말 확정 하향 이탈)
                ma, ma0 = d['MA'].iat[k], d['MA'].iat[k - 1]
                if pd.notna(ma) and pd.notna(ma0) and d['Close'].iat[k] < ma and d['Close'].iat[k - 1] >= ma0:
                    sells.append(dict(ticker=t, src='/'.join(src[t]), pct=round((d['Close'].iat[k] / ma - 1) * 100, 1)))
                if not sig:
                    continue
                out.append(dict(ticker=t, signal=sig, box=bool(bkp.in_box(d, k)), src='/'.join(src[t]),
                                pct=round((d['Close'].iat[k] / d['MA'].iat[k] - 1) * 100, 1), sig_month=month))
            except Exception as e:
                err.append((t, str(e)[:60]))
    # 신호 종목만 긴 이력으로 원서 패턴(1군) 판정 — 통합 스캔과 같은 데이터·함수
    import bullish_pattern_scan as bp
    for c in out:
        try:
            full = bp.fetch_monthly(c['ticker'])
            full = full[full.index.strftime('%Y-%m') <= c['sig_month']]
            r = bkp.last_breakout_pattern(full)
            names = (([r['bull']['pattern']] if r['bull'] else []) + [x['pattern'] for x in r['composite']]) if r else []
            c['broke_up'] = r is not None
            c['pattern'] = '+'.join(names) or ('후킹' if r else '')
            c['hook'] = r['hook_date'].strftime('%Y-%m') if r else ''
        except Exception as e:
            c['broke_up'], c['pattern'], c['hook'] = False, '', ''
            err.append((c['ticker'], f'패턴 판정 실패: {str(e)[:40]}'))
        c['name'], c['sector'] = info(c['ticker'])
        c['tier'] = 3 if c['box'] else (1 if c['broke_up'] else 2)
    out.sort(key=lambda c: (c['tier'], c['sector'], not in_band(c), c['signal'] != '돌파', c['ticker']))   # 🎯 먼저(참고)
    for c in sells:
        c['name'], c['sector'] = info(c['ticker'])
    sells.sort(key=lambda c: (c['sector'], c['ticker']))
    return out, sells, err, month, len(src)


def message(out, err, month, n, sells=None) -> str:
    """sells = 매도 신호(2026-11-01 사용자: 매수·매도를 같이 보고 선택) — None이면 매수만."""
    cnt = {k: sum(1 for c in out if c['tier'] == k) for k in (1, 2, 3)}
    L = [f'*월말 매수 후보 — 나스닥100·S&P500·김학주 통합* ({month}말 확정)',
         f'_{n}종목 중 원서 매수 신호 {len(out)}종목 · 1군 {cnt[1]} / 2군 {cnt[2]} / 3군 {cnt[3]}'
         + (f' · 매도 신호 {len(sells)}종목' if sells is not None else '') + '_',
         '_1군 안에서는 데이터상 우열 없음 → 업종이 겹치지 않게 고르기. 매출·실적은 순위에 안 씀._',
         f'_{REF_MARK} = 10이평 대비 +5~30% (참고): 과거 다음 달 바로 손절 비율이 낮았음(0~5% 34% → 5~15% 14% → 15~30% 6%). '
         '단 손절 시 손실은 커서(−12~−22%) 멀수록 금액은 작게._']
    if mt.replay_month():   # 복구 재전송(2026-11-01)
        L.insert(1, '>🔁 *다시 보내는 알림* — 원래 월말 자동 알림이 실패해 늦게 보냅니다. 판정은 그 달 말 종가 기준 그대로입니다.')
    for tier in (1, 2, 3):
        rows = [c for c in out if c['tier'] == tier]
        if not rows:
            continue
        L.append(f'\n*{TIER_LABEL[tier]} ({len(rows)})*')
        sec = None
        for c in rows:
            if c['sector'] != sec:
                sec = c['sector']
                L.append(f'  _{sec}_')
            pat = f" · {c['pattern']}(후킹 {c['hook']})" if c.get('pattern') else ''
            mark = f' {REF_MARK}' if in_band(c) else ''
            L.append(f"  `{c['ticker']}` {c['name']}  {c['signal']} 10이평 {c['pct']:+.1f}%{mark}{pat}  [{c['src']}]")
    if sells:
        L.append(f'\n*🔴 매도 — 이번 달 종가 10이평 하향 이탈 ({len(sells)})*')
        L.append('_보유 중이면 다음 미국장에서 매도(예외 없음). 보유하지 않았으면 해당 없음._')
        sec = None
        for c in sells:
            if c['sector'] != sec:
                sec = c['sector']
                L.append(f'  _{sec}_')
            L.append(f"  `{c['ticker']}` {c['name']}  이탈 10이평 {c['pct']:+.1f}%  [{c['src']}]")
    if err:
        L.append(f'\n_⚠️ 판정 실패 {len(err)}건: ' + ', '.join(t for t, _ in err[:10]) + '_')
    L.append('\n_원칙: 월말 종가 확정 신호만. 매수 = 다음 미국장 개장 10~30분 뒤 현재가 근처 지정가. 매도 = 월말 종가 10이평 이탈._')
    return '\n'.join(L)


def send(text: str, url: str = None) -> bool:
    url = url or CFG.get('slack_webhook_url', '')
    if not url:
        return False
    for attempt in (1, 2):
        try:
            req = urllib.request.Request(url, data=json.dumps({'text': text}).encode('utf-8'),
                                         headers={'Content-Type': 'application/json'})
            with urllib.request.urlopen(req, timeout=20) as res:
                return res.read().decode() == 'ok'
        except Exception as e:
            print(f'슬랙 전송 오류({attempt}/2): {e}')
            time.sleep(3)
    return False


def write_csv(out, path=r'C:\KiwoomGlobal\temp\tier1_all.csv') -> str:
    """영웅문글로벌 관심종목 가져오기용 — 한 줄에 거래소접두어+티커(ND=나스닥, NY=뉴욕), 영어 파일명·ASCII."""
    lines = []
    for c in out:
        if c['tier'] != 1:
            continue
        ex = yf.Ticker(c['ticker']).fast_info.get('exchange', '')
        pre = 'ND' if ex in ('NMS', 'NGM', 'NCM', 'NAS') else 'NY' if ex in ('NYQ',) else None
        if pre:
            lines.append(pre + c['ticker'])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, 'w', encoding='ascii', newline='\r\n').write('\n'.join(lines) + '\n')
    return path


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    mode = sys.argv[1] if len(sys.argv) > 1 else ''
    if mode == 'slack' and not mt.should_run_monthly_scan():
        print('말일 미국장 마감 후가 아니라 스킵 (market_time.should_run_monthly_scan)')
        sys.exit(0)
    out, sells, err, month, n = scan()
    # 사용자·공유 채널 모두 매수 + 매도(2026-11-01 사용자: "나도 공유 채널과 같이 받고 선택은 대화로")
    text = text_share = message(out, err, month, n, sells=sells)
    print(text_share)
    if mode == 'rehearsal':
        # 월말 리허설(매월 25일, 2026-11-01) — 정상 여부 요약만 사용자 채널로. 종목 목록은 보내지 않는다(매매 결정 아님)
        bad = len(err) > n * 0.2
        ok = send(f'🧪 *통합 매수 후보 리허설 — {"⚠️ 데이터 이상" if bad else "정상 작동"}* (매매 결정 아님)\n'
                  f'• {n}종목 중 {n - len(err)}종목 판정 ✅ (실패 {len(err)}건)\n'
                  f'_진짜 통합 후보는 월말 매매 결정 알림 뒤에 옵니다._')
        print(f'리허설 결과 전송: {"완료" if ok else "실패"}')
        if not ok or bad:
            print('::error::통합 후보 리허설 실패 — ' + ('슬랙 전송 실패' if not ok else f'판정 실패 {len(err)}/{n}건'))
            sys.exit(1)
    elif mode == 'slack':
        ok = send(text)
        print(f'슬랙 전송: {"완료" if ok else "실패"}')
        # 지인 공유 채널(2026-10-11) — 보유종목 정보 없음. 매도 신호까지 넣어 공유자가 스스로 선택(2026-11-01)
        share = CFG.get('slack_webhook_url_share') or CFG.get('slack_webhook_url_private')
        share_ok = True
        if share:
            share_ok = send(text_share, share)
            print(f'공유 채널 전송: {"완료" if share_ok else "실패"}')
        else:
            print('::warning::공유 채널 웹후크 없음 — 지인 공유 채널로 안 보냄')
        # 2026-12-06: 공유 채널 실패가 잡 성공으로 묻히지 않게 — 실패면 잡을 실패시켜 사용자 채널 실패 알림이 가게 한다
        if not share_ok:
            print('::error::지인 공유 채널 전송 실패')
        if not ok or not share_ok:
            sys.exit(1)
    elif mode == 'share':
        # 공유 채널에만 다시 보내기(2026-11-01 10월분 매도 포함 재전송용) — 사용자 채널엔 안 보냄
        share = CFG.get('slack_webhook_url_share') or CFG.get('slack_webhook_url_private')
        ok = bool(share) and send(text_share, share)
        print(f'공유 채널 전송: {"완료" if ok else "실패"}')
        if not ok:
            sys.exit(1)
    elif mode == 'csv':
        print('영웅문 CSV:', write_csv(out))
