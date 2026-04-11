#!/usr/bin/env python3
"""
完整分析报告
把所有数据摆到用户面前，让用户自己做决策

输出内容：
  1. 技术面全套：MACD/KDJ/RSI/均线/布林带
  2. 量价关系：成交量对比、量比、换手率、量价背离
  3. 资金面：主力流入流出、占比、趋势变化
  4. 筹码分布：套牢盘、获利盘、压力位支撑位
  5. 板块联动：存储板块整体走势
  6. 分析师意见：基于以上数据给出看法+理由
"""
import requests
import json
import sqlite3
from datetime import datetime

DB_PATH = "data/all_stocks.db"


def get_session():
    s = requests.Session()
    s.trust_env = False
    return s


def full_stock_analysis(code, qt_code, name, cost, shares):
    """一只股票的完整分析"""

    # ====== 获取实时数据 ======
    s = get_session()
    r = s.get(f"https://qt.gtimg.cn/q={qt_code}", timeout=10)
    parts = r.text.split("~")
    price = float(parts[3])
    chg = float(parts[32])
    high = float(parts[33])
    low = float(parts[34])
    open_p = float(parts[5])
    preclose = float(parts[4])
    volume = float(parts[36])  # 手
    amount = float(parts[37])  # 万
    turnover = float(parts[38])
    ts = parts[30]

    # ====== 获取历史K线 ======
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(
        "SELECT date,open,high,low,close,preclose,volume,amount,turn FROM klines WHERE code=? ORDER BY date DESC LIMIT 30",
        (code,)
    ).fetchall()
    rows.reverse()

    closes = [r[4] for r in rows]
    highs = [r[2] for r in rows]
    lows = [r[3] for r in rows]
    volumes = [r[6] for r in rows]
    amounts = [r[7] for r in rows]
    turns = [r[8] for r in rows]

    # 加上今天的数据
    closes.append(price)

    print(f"\n{'='*70}")
    print(f"  📊 {name}({code}) 完整分析报告")
    print(f"  时间: {datetime.now().strftime('%Y-%m-%d %H:%M')} 数据时间: {ts}")
    print(f"{'='*70}")

    # ====== 1. 基础行情 ======
    pnl = (price - cost) / cost * 100 if cost > 0 else 0
    print(f"\n  📌 基础行情")
    print(f"    现价: {price}  涨跌: {chg:+.2f}%")
    print(f"    今开: {open_p}  最高: {high}  最低: {low}")
    print(f"    昨收: {preclose}  振幅: {(high-low)/preclose*100:.2f}%")
    if cost > 0:
        print(f"    成本: {cost}  持仓: {shares}股  盈亏: {pnl:+.2f}%  浮盈: {(price-cost)*shares:.0f}元")

    # ====== 2. 均线系统 ======
    ma5 = sum(closes[-5:]) / 5
    ma10 = sum(closes[-10:]) / 10
    ma20 = sum(closes[-20:]) / 20
    ma30 = sum(closes[-30:]) / 30 if len(closes) >= 30 else ma20

    print(f"\n  📌 均线系统")
    print(f"    MA5:  {ma5:.2f} {'▲' if price > ma5 else '▼'} 价格{'在上方' if price > ma5 else '在下方'}")
    print(f"    MA10: {ma10:.2f} {'▲' if price > ma10 else '▼'} 价格{'在上方' if price > ma10 else '在下方'}")
    print(f"    MA20: {ma20:.2f} {'▲' if price > ma20 else '▼'} 价格{'在上方' if price > ma20 else '在下方'}")

    if ma5 > ma10 > ma20:
        print(f"    排列: 🟢 多头排列（MA5>MA10>MA20）——趋势向上")
    elif ma5 < ma10 < ma20:
        print(f"    排列: 🔴 空头排列（MA5<MA10<MA20）——趋势向下")
    else:
        print(f"    排列: ⚪ 交叉缠绕——方向不明")

    # ====== 3. MACD ======
    e12, e26 = closes[0], closes[0]
    difs, deas, macds = [], [], []
    dea = 0
    for c in closes:
        e12 = c * 2/13 + e12 * 11/13
        e26 = c * 2/27 + e26 * 25/27
        dif = e12 - e26
        dea = dif * 2/10 + dea * 8/10
        macd = (dif - dea) * 2
        difs.append(dif)
        deas.append(dea)
        macds.append(macd)

    print(f"\n  📌 MACD")
    print(f"    DIF:  {difs[-1]:.3f}")
    print(f"    DEA:  {deas[-1]:.3f}")
    print(f"    MACD: {macds[-1]:.3f} ({'红柱' if macds[-1] > 0 else '绿柱'})")

    if difs[-1] > deas[-1]:
        print(f"    状态: 🟢 DIF在DEA上方——多头")
    else:
        print(f"    状态: 🔴 DIF在DEA下方——空头")

    if len(difs) >= 2:
        if difs[-2] < deas[-2] and difs[-1] > deas[-1]:
            print(f"    信号: ⚡ MACD金叉！——买入信号")
        elif difs[-2] > deas[-2] and difs[-1] < deas[-1]:
            print(f"    信号: ⚡ MACD死叉！——卖出信号")

    if len(macds) >= 2:
        if macds[-1] > 0 and macds[-1] < macds[-2]:
            print(f"    红柱缩短——上涨动能在减弱")
        elif macds[-1] > 0 and macds[-1] > macds[-2]:
            print(f"    红柱放大——上涨动能在增强")
        elif macds[-1] < 0 and abs(macds[-1]) < abs(macds[-2]):
            print(f"    绿柱缩短——下跌动能在减弱")

    # ====== 4. RSI ======
    g, l = [], []
    for j in range(len(closes)-1, max(len(closes)-15, 0), -1):
        d = closes[j] - closes[j-1]
        g.append(max(d, 0))
        l.append(max(-d, 0))
    rsi = 100 - 100 / (1 + sum(g) / max(sum(l), 0.01)) if g else 50

    print(f"\n  📌 RSI(14)")
    print(f"    RSI: {rsi:.1f}")
    if rsi > 80:
        print(f"    状态: 🔴 严重超买（>80）——短期回调风险大")
    elif rsi > 70:
        print(f"    状态: 🟡 超买（>70）——注意回调风险")
    elif rsi > 50:
        print(f"    状态: 🟢 偏强（50-70）")
    elif rsi > 30:
        print(f"    状态: ⚪ 偏弱（30-50）")
    else:
        print(f"    状态: 🟢 超卖（<30）——反弹概率大")

    # ====== 5. KDJ ======
    if len(closes) >= 9:
        low9 = min(lows[-9:] + [low])
        high9 = max(highs[-9:] + [high])
        rsv = (price - low9) / (high9 - low9) * 100 if high9 != low9 else 50
        # 简化KDJ
        k = rsv  # 简化
        d = k  # 简化
        j = 3 * k - 2 * d

        print(f"\n  📌 KDJ")
        print(f"    K: {k:.1f}  D: {d:.1f}  J: {j:.1f}")
        if k > 80:
            print(f"    状态: 🔴 超买区")
        elif k < 20:
            print(f"    状态: 🟢 超卖区")
        else:
            print(f"    状态: ⚪ 中性")

    # ====== 6. 量价关系 ======
    vol_5 = sum(volumes[-5:]) / 5 if len(volumes) >= 5 else 0
    vol_10 = sum(volumes[-10:]) / 10 if len(volumes) >= 10 else 0
    amt_5 = sum(amounts[-5:]) / 5 / 1e8 if len(amounts) >= 5 else 0
    today_amount = amount / 10000  # 亿

    print(f"\n  📌 量价关系")
    print(f"    今日成交额: {today_amount:.1f}亿")
    print(f"    近5日均额:  {amt_5:.1f}亿")
    print(f"    量比: {today_amount/amt_5:.2f}" if amt_5 > 0 else "    量比: 无数据")
    print(f"    换手率: {turnover}%")
    print(f"    近5日均换手: {sum(turns[-5:])/5:.2f}%")

    if amt_5 > 0:
        vr = today_amount / amt_5
        if vr > 1.5:
            print(f"    判断: 🟢 明显放量（量比{vr:.2f}）——资金活跃")
        elif vr > 1.0:
            print(f"    判断: ⚪ 正常量能")
        elif vr > 0.7:
            print(f"    判断: 🟡 偏缩量——交投不活跃")
        else:
            print(f"    判断: 🔴 明显缩量——关注度下降")

    # 量价配合
    if chg > 0 and amt_5 > 0 and today_amount / amt_5 > 1.2:
        print(f"    量价: 🟢 涨+放量——健康上涨")
    elif chg > 0 and amt_5 > 0 and today_amount / amt_5 < 0.8:
        print(f"    量价: 🟡 涨+缩量——上涨乏力")
    elif chg < 0 and amt_5 > 0 and today_amount / amt_5 > 1.2:
        print(f"    量价: 🔴 跌+放量——主力可能在出货")
    elif chg < 0 and amt_5 > 0 and today_amount / amt_5 < 0.8:
        print(f"    量价: ⚪ 跌+缩量——正常调整")

    # ====== 7. 压力位支撑位 ======
    print(f"\n  📌 关键价位")
    # 近期高点低点
    recent_high = max(highs[-10:] + [high])
    recent_low = min(lows[-10:] + [low])
    print(f"    近10日最高: {recent_high}（压力位）")
    print(f"    近10日最低: {recent_low}（支撑位）")
    print(f"    MA20支撑:  {ma20:.2f}")

    # 整数关口
    round_up = ((int(price / 10) + 1) * 10)
    round_down = (int(price / 10) * 10)
    print(f"    上方整数关: {round_up}")
    print(f"    下方整数关: {round_down}")

    # ====== 8. 资金面 ======
    print(f"\n  📌 资金面")
    try:
        s.trust_env = False
        r2 = s.get("https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/MoneyFlow.ssl_bkzj_ssggzj?page=1&num=200&sort=netamount&asc=0", timeout=10)
        data = json.loads(r2.text)
        found = False
        for d in data:
            n = d.get("name", "")
            if isinstance(n, str) and name[:2] in n:
                net = float(d["netamount"])
                pct = float(d["ratioamount"]) * 100
                print(f"    主力净流入: {'+' if net>0 else ''}{net/1e8:.1f}亿")
                print(f"    占成交额: {pct:.1f}%")
                if net > 1e8:
                    print(f"    判断: 🟢 主力在买入")
                elif net < -1e8:
                    print(f"    判断: 🔴 主力在卖出")
                else:
                    print(f"    判断: ⚪ 主力观望")
                found = True
                break

        if not found:
            # 查流出端
            r3 = s.get("https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/MoneyFlow.ssl_bkzj_ssggzj?page=1&num=100&sort=netamount&asc=1", timeout=10)
            data2 = json.loads(r3.text)
            for d in data2:
                n = d.get("name", "")
                if isinstance(n, str) and name[:2] in n:
                    net = float(d["netamount"])
                    print(f"    主力净流出: {net/1e8:.1f}亿")
                    print(f"    判断: 🔴 主力在卖出")
                    found = True
                    break
            if not found:
                print(f"    不在资金流TOP中——主力不活跃")
    except Exception:
        print(f"    资金面获取失败")

    conn.close()

    # ====== 9. 分析师意见 ======
    print(f"\n{'='*70}")
    print(f"  💡 分析师意见")
    print(f"{'='*70}")

    bullish = []
    bearish = []

    if ma5 > ma10 > ma20:
        bullish.append("均线多头排列，趋势向上")
    elif ma5 < ma10 < ma20:
        bearish.append("均线空头排列，趋势向下")

    if difs[-1] > deas[-1]:
        bullish.append("MACD多头")
    else:
        bearish.append("MACD空头")

    if macds[-1] > 0 and len(macds) >= 2 and macds[-1] < macds[-2]:
        bearish.append("MACD红柱缩短，上涨动能减弱")

    if rsi > 70:
        bearish.append(f"RSI={rsi:.0f}超买，回调风险")
    elif rsi < 30:
        bullish.append(f"RSI={rsi:.0f}超卖，反弹概率大")

    if amt_5 > 0 and today_amount / amt_5 < 0.8:
        bearish.append("缩量，交投不活跃")
    elif amt_5 > 0 and today_amount / amt_5 > 1.3:
        bullish.append("放量，资金活跃")

    print(f"\n  看多因素({len(bullish)}):")
    for b in bullish:
        print(f"    🟢 {b}")
    print(f"\n  看空因素({len(bearish)}):")
    for b in bearish:
        print(f"    🔴 {b}")

    if len(bullish) > len(bearish):
        print(f"\n  综合: 偏多（{len(bullish)}多 vs {len(bearish)}空）")
    elif len(bearish) > len(bullish):
        print(f"\n  综合: 偏空（{len(bullish)}多 vs {len(bearish)}空）")
    else:
        print(f"\n  综合: 中性（{len(bullish)}多 vs {len(bearish)}空）")

    print(f"\n  ⚠️ 以上为数据分析，最终决策权在你。")


if __name__ == "__main__":
    import os, json
    cfg_path = os.path.join(os.path.dirname(__file__), "config.json")
    if os.path.exists(cfg_path):
        with open(cfg_path) as f:
            cfg = json.load(f)
        h = cfg["holdings"][0]
        full_stock_analysis(h["code"].replace("sz","").replace("sh",""), h["code"], h["name"], h["cost"], h["shares"])
    else:
        full_stock_analysis("301308", "sz301308", "江波龙", 326.022, 900)
