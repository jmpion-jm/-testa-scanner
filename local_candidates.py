# -*- coding: utf-8 -*-
"""월말 매수 후보를 PC 화면에만 보여 준다 — '좌측이 열린 모양' 종목을 맨 앞에 (2026-12-20 사용자 요청).

실행: python local_candidates.py
- 후보·군(1·2·3군) 판정은 universe_scan.scan() 그대로. 여기서는 **보여 주는 순서만** 바꾼다. 슬랙으로 보내지 않는다.
- 모양 조건의 숫자는 구현값이다(원서 근거 없음). 과거 532건 검증에서 "크게 오른다"는 우위는 없었고
  큰 손실이 조금 적었다 → 참고 표시일 뿐 매수 조건·순위·금액에 쓰지 말 것.
"""
from concurrent.futures import ThreadPoolExecutor

import numpy as np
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
# 먼저 볼 10종목 = 사용자 다섯 기준에 많이 해당하는 순(2026-12-26 사용자 결정 "그렇게 바꾸고 기억해줘").
#   ① 과거 고점에서 많이 하락 후 횡보(좌측 고점 +20%↑ 이고 횡보 24달↑) 또는 급락(−40%↑) 후 10이평 돌파
#   ② 횡보하다 올라 좌측이 열림  ③ 모든 이평선(20·60·240)이 10이평 아래  ④ 증권사 매수의견 20개↑·2/3↑  ⑤ 거래량 1.2배↑(대중의 관심)
# 같은 개수면 1군 먼저. 12달 상승·출렁임은 참고 숫자로만 표시(12/20에 순위로 썼다가 사용자가 "굳이 필요한가" → 순위에서 뺌).
# 각 기준은 과거 검증에서 수익을 뚜렷이 높이지 못했다(left_open 검증 1~6차) — 순서만 정한다. 매수 조건·군 판정·슬랙은 그대로.
TOP_N = 10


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


def strength(df: pd.DataFrame, i: int):
    """(최근 12달 상승률 %, 출렁임 %) — 완성된 월봉 i 기준. 자료가 24달보다 짧으면 None."""
    if i < 24:
        return None
    c = df['Close']
    return round((c.iat[i] / c.iat[i - 12] - 1) * 100, 1), round(np.log(c).diff().iloc[i - 23:i + 1].std() * 100, 1)


def criteria(c: dict) -> list:
    """사용자 다섯 기준 [(이름, 해당 여부)] — add_view 뒤에 부른다."""
    tags = c['shape']
    has = lambda w: any(t.startswith(w) for t in tags)
    return [('하락·횡보', (has('좌측 고점') and has('횡보')) or has('급락')), ('좌측열림', c['room'] is not None),
            ('이평정렬', has('10이평 아래')), ('애널20↑', bool(c['ok'])), ('거래량', c['vol_up'])]


def shortlist(out: list) -> list:
    """다섯 기준에 많이 해당하는 순 TOP_N개, 같으면 1군 먼저(안정 정렬)."""
    return sorted(out, key=lambda c: (-sum(v for _, v in criteria(c)), c['tier']))[:TOP_N]


def shape(df: pd.DataFrame, i: int, signal: str) -> list:
    """2026-12-20 사용자가 선정 때 보라고 한 모양들. 각각으로는 수익이 높아진다고 확인되지 않아 표시만 한다.
    '이유 없는 급락'의 이유는 여기서 알 수 없다 — 고를 때 뉴스로 확인."""
    c, tags = df['Close'], []
    ma = {n: c.iloc[i - n + 1:i + 1].mean() for n in (10, 20, 60, 240) if i + 1 >= n}
    longer = [n for n in ma if n > 10]
    if longer and all(ma[n] < ma[10] < c.iat[i] for n in longer):
        tags.append(f"10이평 아래 {'·'.join(map(str, longer))}이평" + ('' if 240 in ma else '(240 자료없음)'))
    side, hi, lo = 0, c.iat[i - 1], c.iat[i - 1]
    for v in c.iloc[max(0, i - 120):i].iloc[::-1]:   # 신호 직전부터 거꾸로, 종가 최고/최저 1.5배 안이 이어진 달 수
        hi, lo = max(hi, v), min(lo, v)
        if hi / lo > 1.5:
            break
        side += 1
    if side >= OPEN_MONTHS:
        tags.append(f'횡보 {side}달')
    old = df['High'].iloc[max(0, i - PEAK_WINDOW):max(0, i - 23)]   # 2년 이상 지난 고점
    if len(old) and old.max() >= PEAK_MIN * c.iat[i]:
        tags.append(f'좌측 고점 +{(old.max() / c.iat[i] - 1) * 100:.0f}%')
    w = df.iloc[max(0, i - 23):i + 1]
    drop = 1 - w['Low'].iloc[int(w['High'].values.argmax()):].min() / w['High'].max()
    if signal == '돌파' and drop >= 0.4:
        tags.append(f'급락 −{drop * 100:.0f}% 후 10이평 돌파')
    return tags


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
    c['room'], c['vol'], c['power'], c['shape'], fail = None, None, None, [], None
    try:
        full = bp.fetch_monthly(c['ticker'])
        full = full[full.index.strftime('%Y-%m') <= c['sig_month']]
        c['room'] = open_left(full, len(full) - 1)
        c['vol'] = volume_ratio(full, len(full) - 1)
        c['power'] = strength(full, len(full) - 1)
        c['shape'] = shape(full, len(full) - 1, c['signal'])
        if c['room'] is not None:
            c['shape'].insert(0, '좌측 열림')
    except Exception as e:
        fail = (c['ticker'], f'모양·거래량·순위 판정 실패: {str(e)[:40]}')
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
    print(f'\n[먼저 볼 {TOP_N}종목] 다섯 기준(하락·횡보/좌측열림/이평정렬/애널20↑/거래량)에 많이 해당하는 순 — 후보 줄이기용, 매수 조건 아님')
    for n_, c in enumerate(shortlist(out), 1):
        cr = criteria(c)
        up = f" · 12달 {c['power'][0]:+.0f}%(참고)" if c['power'] else ''
        print(f"  {n_}. [{sum(v for _, v in cr)}/5] {c['ticker']} {c['name']} · {c['sector']} · {c['tier']}군 {c['signal']} {c['pattern']} · "
              f"10이평 +{c['pct']}%{up} · " + ' '.join(f"{'✔' if v else '✗'}{k}" for k, v in cr) + f" · {c['view']}"
              + (f" · 모양: {', '.join(c['shape'])}" if c['shape'] else ''))
    print(f'\n[모양] 좌측이 열린 모양 {len(first)}종목 — 참고 표시, 매수 조건 아님')
    for c in first:
        print(f"  {c['ticker']} {c['name']} · {c['sector']} · {c['tier']}군 {c['signal']} {c['pattern']} · "
              f"10이평 +{c['pct']}% · 옛 고점까지 +{c['room']}% · {c['vol_view']} · {c['view']}" + (f" · 모양: {', '.join(c['shape'])}" if c['shape'] else ''))
    if not first:
        print('  없음')
    for tier in (1, 2, 3):
        g = [c for c in rest if c['tier'] == tier]
        print(f'\n[{tier}군] {len(g)}종목')
        for c in g:
            print(f"  {c['ticker']} {c['name']} · {c['sector']} · {c['signal']} {c['pattern']} · 10이평 +{c['pct']}% · {c['vol_view']} · {c['view']}" + (f" · 모양: {', '.join(c['shape'])}" if c['shape'] else ''))
    if err:
        print(f'\n확인 못한 종목 {len(err)}개: ' + ', '.join(f'{t}({m})' for t, m in err[:15]))


if __name__ == '__main__':
    main()
