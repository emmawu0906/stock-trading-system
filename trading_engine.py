#!/usr/bin/env python3
"""
V4交易引擎——统一入口
所有决策从这里出，所有数据从这里校验
"""
import requests
import json
import sqlite3
import time
from datetime import datetime

DB_PATH = "data/all_stocks.db"


def get_session():
    s = requests.Session()
    s.trust_env = False
    s.headers.update({"User-Agent": "Mozilla/5.0"})
    return s


# ============================================================
#  数据层：获取+校验
# ============================================================
def fetch_realtime(codes):
    """获取实时行情，返回带时间戳的数据"""
    s = get_session()
    code_str = ",".join(codes)
    r = s.get(f"https://qt.gtimg.cn/q={code_str}", timeout=10)
    result = {}
    for line in r.text.strip().split(";"):
        if "~" not in line:
            continue
        parts = line.split("~")
        if len(parts) < 35:
            continue
        code = parts[2]
        data_time = parts[30]  # 时间戳如 20260407100000
        result[code] = {
            "name": parts[1],
            "price": float(parts[3]) if parts[3] else 0,
            "change_pct": float(parts[32]) if parts[32] else 0,
            "high": float(parts[33]) if parts[33] else 0,
            "low": float(parts[34]) if parts[34] else 0,
            "open": float(parts[5]) if parts[5] else 0,
            "timestamp": data_time,
            "date": data_time[:8] if len(data_time) >= 8 else "",
        }
    return result


def fetch_capital_flow():
    """获取资金流向，返回带日期标记的数据"""
    s = get_session()
    result = {"inflow": [], "outflow": [], "data_date": "unknown"}

    try:
        # 流入TOP
        r = s.get(
            "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
            "MoneyFlow.ssl_bkzj_ssggzj?page=1&num=20&sort=netamount&asc=0",
            timeout=10
        )
        data = json.loads(r.text)
        for d in data:
            result["inflow"].append({
                "name": d.get("name", ""),
                "code": d.get("symbol", "")[2:],
                "net": float(d.get("netamount", 0)),
                "pct": float(d.get("ratioamount", 0)) * 100,
            })

        # 流出TOP
        r2 = s.get(
            "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
            "MoneyFlow.ssl_bkzj_ssggzj?page=1&num=20&sort=netamount&asc=1",
            timeout=10
        )
        data2 = json.loads(r2.text)
        for d in data2:
            result["outflow"].append({
                "name": d.get("name", ""),
                "code": d.get("symbol", "")[2:],
                "net": float(d.get("netamount", 0)),
                "pct": float(d.get("ratioamount", 0)) * 100,
            })
    except Exception as e:
        result["error"] = str(e)

    return result


def validate_date(data_date_str):
    """校验数据日期是否是今天"""
    today = datetime.now().strftime("%Y%m%d")
    if not data_date_str:
        return False, "无日期"
    clean = data_date_str.replace("-", "")[:8]
    if clean == today:
        return True, "今日数据 ✅"
    else:
        days = (datetime.now() - datetime.strptime(clean, "%Y%m%d")).days
        return False, f"⚠️ 数据过期{days}天({clean})，不可用于决策"


def find_stock_capital(capital_data, code_or_name):
    """在资金面数据中查找特定股票"""
    for item in capital_data.get("inflow", []):
        name = item.get("name", "")
        code = item.get("code", "")
        if isinstance(name, str) and isinstance(code, str) and (code_or_name in name or code_or_name == code):
            return {"direction": "流入", "net": item["net"], "pct": item["pct"]}
    for item in capital_data.get("outflow", []):
        name = item.get("name", "")
        code = item.get("code", "")
        if isinstance(name, str) and isinstance(code, str) and (code_or_name in name or code_or_name == code):
            return {"direction": "流出", "net": item["net"], "pct": item["pct"]}
    return {"direction": "不在TOP40中", "net": 0, "pct": 0}


# ============================================================
#  决策层：基于校验过的数据给建议
# ============================================================
def generate_report(holdings, watch_list=None):
    """
    生成完整的盘中报告
    holdings: [{"code": "sz301308", "name": "江波龙", "cost": 313.115, "shares": 1000, "stop_loss": 280, "take_profit": 320}]
    watch_list: [{"code": "sh603259", "name": "药明康德"}]
    """
    print("=" * 60)
    print(f"  📊 交易引擎报告")
    print(f"  时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)

    # 1. 获取行情
    all_codes = [h["code"] for h in holdings]
    all_codes.append("sh000001")  # 大盘
    if watch_list:
        all_codes.extend([w["code"] for w in watch_list])

    realtime = fetch_realtime(all_codes)

    # 2. 校验数据日期
    print("\n📌 数据校验:")
    data_fresh = True
    for code, data in realtime.items():
        is_fresh, msg = validate_date(data["date"])
        if not is_fresh:
            print(f"  {data['name']}: {msg}")
            data_fresh = False
        else:
            print(f"  {data['name']}: {msg}")

    if not data_fresh:
        print("\n  ⛔ 存在过期数据，以下建议仅供参考，不作为操作依据")

    # 3. 获取资金面
    print("\n📌 资金面:")
    capital = fetch_capital_flow()

    # 4. 持仓状态
    print("\n📌 持仓状态:")
    total_value = 0
    total_profit = 0
    for h in holdings:
        rt = realtime.get(h["code"].replace("sz", "").replace("sh", ""), {})
        if not rt:
            rt = realtime.get(h["code"], {})
        price = rt.get("price", 0)
        if price == 0:
            # try with full code
            for k, v in realtime.items():
                if h["name"] in v.get("name", ""):
                    price = v["price"]
                    rt = v
                    break

        if price > 0:
            value = price * h["shares"]
            profit_pct = (price - h["cost"]) / h["cost"] * 100
            total_value += value
            total_profit += (price - h["cost"]) * h["shares"]

            # 资金面
            cap = find_stock_capital(capital, h["name"])
            cap_str = f"主力{cap['direction']}{abs(cap['net'])/1e8:.1f}亿" if cap["net"] != 0 else cap["direction"]

            # 止损止盈检查
            status = ""
            if price <= h.get("stop_loss", 0):
                status = "🚨 触发止损！"
            elif price >= h.get("take_profit", 99999):
                status = "🎯 触发止盈！"

            print(f"  {h['name']}({h['code']})")
            print(f"    现价:{price:.2f} 涨跌:{rt.get('change_pct',0):+.2f}% 成本:{h['cost']:.3f} 盈亏:{profit_pct:+.2f}%")
            print(f"    市值:{value/10000:.2f}万 资金面:{cap_str}")
            print(f"    止损:{h.get('stop_loss','未设')} 止盈:{h.get('take_profit','未设')} {status}")

    print(f"\n  总市值: {total_value/10000:.2f}万 总浮盈: {total_profit:.0f}元")

    # 5. 大盘
    market = realtime.get("000001", {})
    if market:
        print(f"\n📌 大盘: 上证{market.get('price',0)} {market.get('change_pct',0):+.2f}%")

    # 6. 护栏检查 + 操作建议
    from guardrails import check_all, market_status, check_sell

    mkt_status = market_status()
    print(f"\n📌 市场状态: {mkt_status}")
    print(f"📌 操作建议:")

    if not data_fresh:
        print("  ⛔ 数据未校验通过，不给任何操作建议。等数据刷新。")
        return

    for h in holdings:
        rt = realtime.get(h["code"].replace("sz", "").replace("sh", ""), {})
        price = rt.get("price", 0)
        if not price:
            for k, v in realtime.items():
                if h["name"] in v.get("name", ""):
                    price = v["price"]
                    break

        # 止损检查（不受任何护栏限制）
        if price <= h.get("stop_loss", 0) and price > 0:
            print(f"  🚨 {h['name']}: 价格{price}已触发止损线{h['stop_loss']}，立即卖出！（止损不受时间限制）")
            continue

        # 止盈检查
        if price >= h.get("take_profit", 99999):
            sell_ok, sell_errs = check_sell("触发止盈", rt.get("date", ""), is_stop_loss=False)
            if sell_ok:
                print(f"  🎯 {h['name']}: 价格{price}已触发止盈线{h['take_profit']}，卖出锁利！")
            else:
                print(f"  🎯 {h['name']}: 触发止盈{h['take_profit']}，但护栏拦截: {'; '.join(sell_errs)}")
            continue

        # 其他情况
        cap = find_stock_capital(capital, h["name"])
        if cap["net"] < -100000000:  # 流出超1亿
            # 非止损卖出建议需要过护栏
            sell_ok, sell_errs = check_sell(f"资金流出{abs(cap['net'])/1e8:.1f}亿", rt.get("date", ""))
            if sell_ok:
                print(f"  ⚠️ {h['name']}: 主力流出{abs(cap['net'])/1e8:.1f}亿，建议关注是否需要减仓")
            else:
                print(f"  ⚠️ {h['name']}: 主力流出{abs(cap['net'])/1e8:.1f}亿（护栏: {'; '.join(sell_errs)}，暂不建议操作）")
        elif cap["net"] > 100000000:
            print(f"  ✅ {h['name']}: 主力流入{cap['net']/1e8:.1f}亿，持有")
        else:
            print(f"  ➡️ {h['name']}: 资金面平稳，按计划持有")


# ============================================================
#  买入决策5问检查
# ============================================================
def buy_check(name, code, reason1, reason2, reason3,
              amount, total_asset, take_profit, stop_loss, max_hold_days):
    """买入前5问检查，全部通过才允许买"""
    print(f"\n📋 买入检查: {name}({code})")
    print("-" * 40)

    passed = True

    # Q1: 为什么买？
    print(f"  Q1 为什么买？")
    for i, r in enumerate([reason1, reason2, reason3], 1):
        if r:
            print(f"      理由{i}: {r}")
        else:
            print(f"      理由{i}: ❌ 缺失")
            passed = False

    # Q2: 买多少？
    pct = amount / total_asset * 100
    print(f"  Q2 买多少？ {amount}元 (占总资产{pct:.1f}%)")
    if pct > 5:
        print(f"      ❌ 超过5%上限")
        passed = False
    else:
        print(f"      ✅ 在5%以内")

    # Q3: 赚了怎么走？
    print(f"  Q3 止盈位: {take_profit}")
    if take_profit:
        print(f"      ✅ 已设定")
    else:
        print(f"      ❌ 未设定")
        passed = False

    # Q4: 亏了怎么走？
    print(f"  Q4 止损位: {stop_loss}")
    if stop_loss:
        print(f"      ✅ 已设定")
    else:
        print(f"      ❌ 未设定")
        passed = False

    # Q5: 最长拿多久？
    print(f"  Q5 最长持有: {max_hold_days}天")
    if max_hold_days and max_hold_days > 0:
        print(f"      ✅ 已设定")
    else:
        print(f"      ❌ 未设定")
        passed = False

    print("-" * 40)
    if passed:
        print(f"  ✅ 5问全部通过，允许买入")
    else:
        print(f"  ❌ 检查未通过，禁止买入")

    return passed


if __name__ == "__main__":
    # 从config.json读取持仓参数
    import os
    cfg_path = os.path.join(os.path.dirname(__file__), "config.json")
    if os.path.exists(cfg_path):
        with open(cfg_path) as f:
            cfg = json.load(f)
        holdings = []
        for h in cfg["holdings"]:
            holdings.append({
                "code": h["code"],
                "name": h["name"],
                "cost": h["cost"],
                "shares": h["shares"],
                "stop_loss": h["stop_loss"],
                "take_profit": h["take_profit"],
            })
    else:
        holdings = [
            {
                "code": "sz301308",
                "name": "江波龙",
                "cost": 326.022,
                "shares": 900,
                "stop_loss": 330,
                "take_profit": 360,
            }
        ]

    generate_report(holdings)
