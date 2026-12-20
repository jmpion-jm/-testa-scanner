# -*- coding: utf-8 -*-
"""월말 매수 후보를 PC 화면에만 보여 준다 — '좌측이 열린 모양' 종목을 맨 앞에 (2026-12-20 사용자 요청).

실행: python local_candidates.py
- 후보·군(1·2·3군) 판정은 universe_scan.scan() 그대로. 여기서는 **보여 주는 순서만** 바꾼다. 슬랙으로 보내지 않는다.
- 모양 조건의 숫자는 구현값이다(원서 근거 없음). 과거 532건 검증에서 "크게 오른다"는 우위는 없었고
  큰 손실이 조금 적었다 → 참고 표시일 뿐 매수 조건·순위·금액에 쓰지 말 것.
"""
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import yfinance as yf

import book_patterns as bkp
import bullish_pattern_scan as bp
import universe_scan as us

PEAK_MIN = 1.2      # 옛 고점이 현재 종가의 몇 배 이상
OPEN_MONTHS = 24    # 최근 몇 달 동안 위가 비어 있어야 하나(직전 3달 제외)
PEAK_WINDOW = 120   # 옛 고점을 찾는 범위(달)
BASE_RANGE = 1.6    # 횡보: 그 기간 종가 최고/최저
# 2026-12-20 사용자 기준: "애널분석이 30개 중 최소 20개 이상" → 매수의견 20개 이상이고 전체의 2/3 이상이면 👍.
# 과거 의견 자료가 없어 성과 검증은 못 했다 — 표시만.
BUY_MIN, BUY_RATIO = 20, 2 / 3
# 2026-12-20 사용자: "거래량이 증가되어야 한다" → 신호 달 거래량이 직전 12달 평균의 1.2배 이상이면 📈.
# 검증(돌파 12,815건): 거래량이 늘었다고 이익 비율이 높지 않았고, 1.5배 이상은 오르내림 폭만 컸다 → 표시만, 제외 조건 아님.
VOL_MIN = 1.2


def open_left(df: pd.DataFrame, i: int):
    """완성된 월봉 i가 '좌측이 열린 모양'이면 옛 고점까지 남은 비율(%), 아니면 None."""
    if i < 60:
        return None
    high, close = df['High'].values, df['Close']
    c = close.iat[i]
    for n in (10, 20, 60, 120):
        ma = close.iloc[:i + 1].tail(n).mean() if i + 1 >= n else None
        if ma is not None and c <= ma:
            return None
    peak = high[max(0, i - PEAK_WINDOW):i - OPEN_MONTHS].max()
    base = close.iloc[i - OPEN_MONTHS:i]
    if peak < PEAK_MIN * c or high[i - OPEN_MONTHS:i - 3].max() >= c or base.max() / base.min() > BASE_RANGE:
        return None
    return round((peak / c - 1) * 100, 1)


def volume_ratio(df: pd.DataFrame, i: int):
    """완성된 월봉 i의 거래량 ÷ 직전 12달 평균. 자료가 모자라면 None."""
    avg = df['Volume'].iloc[i - 12:i].mean() if i >= 12 else 0
    return round(df['Volume'].iat[i] / avg, 2) if avg > 0 else None


def analyst(t: str) -> tuple:
    """(기준 충족 여부, 설명) — 증권사 의견(참고). 조회 실패면 (None, 안내)."""
    try:
        tk = yf.Ticker(t)
        r = tk.recommendations.iloc[0]
        total = int(r[['strongBuy', 'buy', 'hold', 'sell', 'strongSell']].sum())
        buy = int(r.strongBuy + r.buy)
        p = tk.analyst_price_targets
        ok = buy >= BUY_MIN and buy >= total * BUY_RATIO
        return ok, f"{'👍 ' if ok else ''}매수의견 {buy}/{total}, 목표가 ${p['mean']:.0f} (현재 ${p['current']:.2f})"
    except Exception:
        return None, '증권사 의견 조회 실패'


def add_view(c: dict):
    """후보 하나에 모양·증권사 의견을 붙인다. 모양 판정에 실패하면 (티커, 이유)를 돌려준다."""
    c['room'], c['vol'], fail = None, None, None
    try:
        full = bp.fetch_monthly(c['ticker'])
        full = full[full.index.strftime('%Y-%m') <= c['sig_month']]
        c['room'] = open_left(full, len(full) - 1)
        c['vol'] = volume_ratio(full, len(full) - 1)
    except Exception as e:
        fail = (c['ticker'], f'모양·거래량 판정 실패: {str(e)[:40]}')
    c['ok'], c['view'] = analyst(c['ticker'])
    c['vol_up'] = bool(c['vol'] is not None and c['vol'] >= VOL_MIN)
    c['vol_view'] = '거래량 확인 못함' if c['vol'] is None else f"{'📈 ' if c['vol_up'] else ''}거래량 {c['vol']:.1f}배"
    return fail


def main():
    out, _, err, month, n = us.scan()
    with ThreadPoolExecutor(6) as ex:   # 종목마다 조회가 두 번이라 동시에 6개씩
        err += [e for e in ex.map(add_view, out) if e]
    first = sorted((c for c in out if c['room'] is not None), key=lambda c: -(bool(c['ok']) + c['vol_up']))   # 👍·📈 많은 순(안정 정렬)
    rest = [c for c in out if c['room'] is None]
    print(f'\n=== {month} 월말 확정 매수 신호 {len(out)}종목 / 대상 {n}종목 (화면 전용) · 👍 {sum(bool(c['ok']) for c in out)} · 📈 {sum(c['vol_up'] for c in out)} · 둘 다 {sum(bool(c['ok']) and c['vol_up'] for c in out)} ===')
    print(f'\n[먼저] 좌측이 열린 모양 {len(first)}종목 — 참고 표시, 매수 조건 아님')
    for c in first:
        print(f"  {c['ticker']} {c['name']} · {c['sector']} · {c['tier']}군 {c['signal']} {c['pattern']} · "
              f"10이평 +{c['pct']}% · 옛 고점까지 +{c['room']}% · {c['vol_view']} · {c['view']}")
    if not first:
        print('  없음')
    for tier in (1, 2, 3):
        g = [c for c in rest if c['tier'] == tier]
        print(f'\n[{tier}군] {len(g)}종목')
        for c in g:
            print(f"  {c['ticker']} {c['name']} · {c['sector']} · {c['signal']} {c['pattern']} · 10이평 +{c['pct']}% · {c['vol_view']} · {c['view']}")
    if err:
        print(f'\n확인 못한 종목 {len(err)}개: ' + ', '.join(f'{t}({m})' for t, m in err[:15]))


if __name__ == '__main__':
    main()
