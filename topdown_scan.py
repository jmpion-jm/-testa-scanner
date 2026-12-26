# -*- coding: utf-8 -*-
"""
탑다운 지수 체크 — 성승현 매매법 7장 원문 확인된 순서 기준
(캔들차트(성승현작가)/성승현_매매법_핵심정리.md § 7. 탑다운 분석 참고)

① 미국 3대지수 → ② 유럽 5개 → ③ 아시아/제조업국 → ④ 자원부국
→ ⑤ 국내(코스피/코스닥) → ⑥ 테마 → ⑦ 개별종목

각 지수의 월봉MA10 위/아래, 기울기를 객관적으로 보여주는 것까지만 한다.
"글로벌 상승비율 몇 % 이상이면 매수"류 수치 기준은 원서에 없는 걸로
확인됐으므로(2026-09-10 원서 전량 재검증) 이 스크립트에는 넣지 않는다.
최종 판단(적극적으로 갈지/방어적으로 갈지)은 사용자 몫이다.
"""
import sys, json, os, warnings
sys.stdout.reconfigure(encoding='utf-8')
warnings.filterwarnings('ignore')

import yfinance as yf
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(BASE_DIR, 'config.json'), encoding='utf-8') as f:
    CFG = json.load(f)
MA_PERIOD = CFG.get('ma_period', 10)

# (단계, 이름, 티커) — 원서 7장 확인된 순서 그대로
STAGES = [
    ("① 미국 3대지수", [
        ("나스닥", "^IXIC"), ("S&P500", "^GSPC"), ("다우", "^DJI"),
    ]),
    ("② 유럽 5개", [
        ("유로스탁50", "^STOXX50E"), ("독일DAX", "^GDAXI"),
        ("영국FTSE", "^FTSE"), ("프랑스CAC40", "^FCHI"),
        ("유럽은행업종(EUFN)", "EUFN"),  # '유로스타뱅크' 근사 대체 — 원서 정확 티커 미확인
    ]),
    ("③ 아시아/제조업국", [
        ("대만", "^TWII"), ("일본닛케이", "^N225"),
        ("튀르키예", "XU100.IS"), ("중국상해", "000001.SS"),
    ]),
    ("④ 자원부국", [
        ("러시아", None),  # 제재로 데이터 없음 (2022~) — 안내만
        ("브라질보베스파", "^BVSP"), ("호주ASX200", "^AXJO"),
    ]),
    ("⑤ 국내", [
        ("코스피", "^KS11"), ("코스닥", "^KQ11"),
    ]),
]


def ma10_status(ticker: str):
    """월봉 MA10 위/아래, 기울기, % 반환"""
    df = yf.Ticker(ticker).history(period="3y", interval="1mo", auto_adjust=True)
    if df.empty or len(df) < MA_PERIOD + 2:
        return None
    df['MA'] = df['Close'].rolling(MA_PERIOD).mean()
    close = float(df['Close'].iloc[-1])
    ma    = float(df['MA'].iloc[-1])
    ma_prev = float(df['MA'].iloc[-2])
    pct   = (close - ma) / ma * 100
    above = close > ma
    slope_up = ma > ma_prev
    return {'close': close, 'ma': ma, 'pct': pct, 'above': above, 'slope_up': slope_up}


def scan():
    results = []
    for stage_name, items in STAGES:
        stage_rows = []
        for name, ticker in items:
            if ticker is None:
                stage_rows.append({'name': name, 'status': 'no_data',
                                    'note': '제재로 상장폐지/거래정지 — 데이터 없음 (2022~)'})
                continue
            try:
                st = ma10_status(ticker)
                if st is None:
                    stage_rows.append({'name': name, 'status': 'no_data', 'note': '데이터 부족'})
                    continue
                stage_rows.append({'name': name, 'status': 'ok', **st})
            except Exception as e:
                stage_rows.append({'name': name, 'status': 'error', 'note': str(e)[:60]})
        results.append((stage_name, stage_rows))
    return results


def print_report(results):
    now = datetime.today().strftime('%Y-%m-%d')
    print(f"\n{'='*72}\n  탑다운 지수 체크 (월봉MA10 기준)   [{now}]\n{'='*72}")

    total_ok = total_above = 0
    for stage_name, rows in results:
        print(f"\n[{stage_name}]")
        for r in rows:
            if r['status'] != 'ok':
                print(f"  {r['name']:<16} — {r.get('note','데이터 없음')}")
                continue
            total_ok += 1
            if r['above']:
                total_above += 1
            arrow = '↑' if r['slope_up'] else '↓'
            tag = '🟢 위' if r['above'] else '🔴 아래'
            print(f"  {r['name']:<16} {tag}  MA10대비 {r['pct']:+6.1f}%  기울기{arrow}"
                  f"   (종가 {r['close']:,.1f} / MA10 {r['ma']:,.1f})")

    print(f"\n{'='*72}")
    if total_ok:
        print(f"  집계: {total_ok}개 지수 중 {total_above}개가 월봉MA10 위 "
              f"({total_above/total_ok*100:.0f}%)")
    print("  ※ 이 비율 자체에 대한 매수/자제 수치 기준은 원서에 없음 — 참고용, 최종판단은 직접")
    print(f"{'='*72}\n")


if __name__ == '__main__':
    print('\n  탑다운 지수 체크 중...')
    results = scan()
    print_report(results)
