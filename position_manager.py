#!/usr/bin/env python3
"""
仓位管理规则引擎
根据当前条件自动计算最大允许仓位
"""
import json
import os
from datetime import datetime, timedelta

CONFIG_PATH = os.path.join(os.path.dirname(__file__), "config.json")

def load_config():
    with open(CONFIG_PATH) as f:
        return json.load(f)

def days_to_risk_event(config):
    """计算距离最近风险事件的天数"""
    today = datetime.now().date()
    min_days = 999
    nearest_event = None
    for event in config.get("risk_calendar", []):
        if event["type"] == "利空":
            event_date = datetime.strptime(event["date"], "%Y-%m-%d").date()
            days = (event_date - today).days
            if 0 <= days < min_days:
                min_days = days
                nearest_event = event
    return min_days, nearest_event

def calc_max_position(config, consecutive_up_days=0, capital_flow_negative_days=0):
    """
    计算最大允许仓位百分比

    规则优先级（从高到低）：
    1. 风险事件≤3天 → 50%
    2. 资金面连续2天流出>2亿 → 50%
    3. 连涨≥4天 → 70%（不加仓）
    4. 正常情况 → 80%
    5. 永远不允许100%满仓
    """
    max_pct = 80  # 默认最高80%
    reasons = []

    # 规则1：风险事件
    days, event = days_to_risk_event(config)
    if days <= 3 and event:
        max_pct = min(max_pct, 50)
        reasons.append(f"⚠️ {event['event']}还有{days}天 → 仓位≤50%")
    elif days <= 7 and event:
        max_pct = min(max_pct, 70)
        reasons.append(f"📌 {event['event']}还有{days}天 → 仓位≤70%")

    # 规则2：资金面连续流出
    if capital_flow_negative_days >= 2:
        max_pct = min(max_pct, 50)
        reasons.append(f"🔴 资金面连续{capital_flow_negative_days}天流出 → 仓位≤50%")

    # 规则3：连涨天数
    if consecutive_up_days >= 6:
        max_pct = min(max_pct, 50)
        reasons.append(f"🚨 连涨{consecutive_up_days}天 → 必须减仓！仓位≤50%（回测10日内100%跌>5%）")
    elif consecutive_up_days >= 4:
        max_pct = min(max_pct, 70)
        reasons.append(f"📊 连涨{consecutive_up_days}天 → 不加仓，仓位≤70%（回测10日跌>5%概率61%）")

    # 规则4：永远不满仓
    if max_pct > 80:
        max_pct = 80

    if not reasons:
        reasons.append("✅ 正常状态 → 仓位≤80%")

    return max_pct, reasons

def check_position(config, current_shares, stock_price, total_asset):
    """检查当前仓位是否超标"""
    current_pct = (current_shares * stock_price) / total_asset * 100
    max_pct, reasons = calc_max_position(config)

    over = current_pct > max_pct

    return {
        "current_pct": round(current_pct, 1),
        "max_pct": max_pct,
        "over": over,
        "reasons": reasons,
        "suggestion": f"当前{current_pct:.0f}%{'⚠️超标' if over else '✅正常'}（上限{max_pct}%）"
    }

def get_consecutive_up_days(qt_code="sz301308"):
    """自动检测连涨天数"""
    import requests
    try:
        s = requests.Session()
        s.trust_env = False
        s.headers.update({"User-Agent": "Mozilla/5.0"})
        r = s.get(f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={qt_code},day,,,10,qfq", timeout=10)
        data = json.loads(r.text)
        days = data.get("data", {}).get(qt_code, {}).get("day", []) or data.get("data", {}).get(qt_code, {}).get("qfqday", [])
        if len(days) < 2:
            return 0
        streak = 0
        for i in range(len(days)-1, 0, -1):
            chg = (float(days[i][2]) - float(days[i-1][2])) / float(days[i-1][2]) * 100
            if chg > 0:
                streak += 1
            else:
                break
        return streak
    except:
        return 0

if __name__ == "__main__":
    cfg = load_config()
    h = cfg["holdings"][0]

    # 当前状态
    shares = h["shares"]
    cost = h["cost"]
    # 自动获取最新价格
    try:
        import requests
        s = requests.Session()
        s.trust_env = False
        s.headers.update({"User-Agent": "Mozilla/5.0"})
        r = s.get(f"https://qt.gtimg.cn/q={h['code']}", timeout=10)
        p = r.text.split("~")
        price = float(p[3]) if len(p) > 3 and p[3] else 341.3
    except:
        price = 341.3
    total_asset = shares * price + 30000

    # 自动检测连涨天数
    streak = get_consecutive_up_days(h["code"])

    print("=" * 50)
    print("  仓位管理检查")
    print("=" * 50)
    print(f"\n📈 最新价: {price}  连涨: {streak}天")

    # 风险事件
    days, event = days_to_risk_event(cfg)
    if event:
        print(f"\n📅 最近风险事件：{event['event']}")
        print(f"   距今：{days}天")

    # 仓位检查
    result = check_position(cfg, shares, price, total_asset)
    print(f"\n📊 仓位状态：")
    print(f"   {result['suggestion']}")
    for r in result['reasons']:
        print(f"   {r}")

    if result['over']:
        max_shares = int(result['max_pct'] / 100 * total_asset / price)
        reduce = shares - max_shares
        print(f"\n⚠️ 建议减仓：卖出{reduce}股（从{shares}股减到{max_shares}股）")
        print(f"   释放现金：约{reduce * price / 10000:.1f}万")
