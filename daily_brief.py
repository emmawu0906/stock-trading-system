#!/usr/bin/env python3
"""
每日简报生成器
整合所有信息源，输出一份标准化的简报
不依赖人为判断，全自动搜集+分析+呈现

信息搜集方法：
  1. 新浪财经滚动新闻（50条）— 国内产业消息
  2. 腾讯行情接口 — 外围市场实时数据
  3. 新浪资金流向 — 板块和个股资金面
  4. 持仓相关行业针对性搜索 — 深度消息
  5. 历史数据对比 — 量化验证

输出格式固定为5个板块：
  A. 外围环境（美股/港股/原油/黄金）
  B. 国内宏观（政策/数据/事件）
  C. 产业消息（10个方向逐一扫描）
  D. 持仓诊断（你的股票怎么样）
  E. 明日预判（具体操作预案）
"""
import requests
import json
import sqlite3
from datetime import datetime

DB_PATH = "data/all_stocks.db"

INDUSTRY_KEYWORDS = {
    "存储芯片": ["DRAM", "NAND", "存储", "内存", "闪存", "HBM", "三星", "SK海力士", "美光", "涨价", "缺货"],
    "AI算力": ["算力", "GPU", "英伟达", "数据中心", "光模块", "CPO", "服务器", "AI芯片"],
    "创新药": ["创新药", "FDA", "获批", "临床", "医保", "集采", "CXO", "药明"],
    "新能源": ["光伏", "锂电", "储能", "电池", "硅料", "碳酸锂", "风电"],
    "黄金资源": ["黄金", "金价", "稀土", "铜价", "有色"],
    "折叠屏": ["折叠屏", "苹果折叠", "铰链", "UTG", "柔性OLED"],
    "军工": ["军工", "国防", "导弹", "战斗机", "航天"],
    "电力": ["电力改革", "电网", "特高压", "算电"],
    "房地产": ["房地产", "公积金", "房贷", "限购", "土地"],
    "原油": ["原油", "油价", "OPEC", "天然气", "LNG"],
}

BULLISH = ["涨价", "缺货", "超预期", "创新高", "突破", "获批", "增持", "售罄", "暴增", "降息", "降准", "利好"]
BEARISH = ["降价", "过剩", "下滑", "亏损", "减持", "制裁", "集采", "暴跌", "加息", "违约", "利空"]


def get_session():
    s = requests.Session()
    s.trust_env = False
    s.headers.update({"User-Agent": "Mozilla/5.0"})
    return s


def section_a_overseas():
    """A. 外围环境"""
    s = get_session()
    print("=" * 60)
    print("  A. 外围环境")
    print("=" * 60)

    try:
        r = s.get("https://qt.gtimg.cn/q=hkHSI,usDJIA,usNQCI,usSPX,hf_GC,hf_CL", timeout=10)
        for line in r.text.strip().split(";"):
            if "~" not in line:
                continue
            parts = line.split("~")
            if len(parts) > 32:
                name = parts[1]
                price = parts[3]
                chg = parts[32]
                try:
                    chg_f = float(chg)
                    icon = "🟢" if chg_f > 1 else "🔴" if chg_f < -1 else "⚪"
                    print(f"  {icon} {name}: {price} ({chg}%)")
                except ValueError:
                    print(f"  ⚪ {name}: {price}")
    except Exception as e:
        print(f"  获取失败: {e}")
    print()


def section_b_macro():
    """B. 国内宏观"""
    s = get_session()
    print("=" * 60)
    print("  B. 国内宏观（政策/数据/事件）")
    print("=" * 60)

    # 本周重要日历
    now = datetime.now()
    day = now.day
    month = now.month

    events = []
    if day <= 3:
        events.append("PMI数据发布窗口")
    if 8 <= day <= 12:
        events.append("CPI/PPI数据发布窗口")
    if 13 <= day <= 17:
        events.append("MLF到期/续作窗口")
    if 18 <= day <= 22:
        events.append("LPR报价窗口")
    if month in [1, 4, 7, 10]:
        events.append("⚠️ 季报密集披露期")
    if month == 3:
        events.append("两会月份")

    if events:
        print(f"\n  📅 近期事件:")
        for e in events:
            print(f"    - {e}")

    # 抓新闻中的宏观信息
    try:
        r = s.get("https://feed.mix.sina.com.cn/api/roll/get?pageid=153&lid=2516&k=&num=50&page=1&r=0.1", timeout=10)
        data = r.json()
        articles = data.get("result", {}).get("data", [])

        macro_keywords = ["央行", "降准", "降息", "GDP", "CPI", "PMI", "财政", "货币政策", "国常会", "发改委"]
        macro_news = []
        for a in articles:
            title = a.get("title", "")
            if any(kw in title for kw in macro_keywords):
                macro_news.append(title)

        if macro_news:
            print(f"\n  📰 宏观消息:")
            for n in macro_news[:5]:
                print(f"    - {n[:60]}")
        else:
            print(f"\n  📰 无重大宏观消息")
    except Exception:
        print(f"\n  📰 新闻获取失败")
    print()


def section_c_industry():
    """C. 产业消息（10个方向扫描）"""
    s = get_session()
    print("=" * 60)
    print("  C. 产业消息扫描（10个方向）")
    print("=" * 60)

    try:
        r = s.get("https://feed.mix.sina.com.cn/api/roll/get?pageid=153&lid=2516&k=&num=50&page=1&r=0.1", timeout=10)
        data = r.json()
        articles = data.get("result", {}).get("data", [])
        headlines = [a.get("title", "") for a in articles if a.get("title")]
    except Exception:
        headlines = []
        print("\n  新闻获取失败")
        return {}

    results = {}
    for industry, keywords in INDUSTRY_KEYWORDS.items():
        hits = []
        for h in headlines:
            matched = [kw for kw in keywords if kw in h]
            if matched:
                bull = sum(1 for w in BULLISH if w in h)
                bear = sum(1 for w in BEARISH if w in h)
                sentiment = "🟢利好" if bull > bear else "🔴利空" if bear > bull else "⚪中性"
                hits.append({"title": h, "sentiment": sentiment, "score": bull - bear})

        if hits:
            net = sum(h["score"] for h in hits)
            icon = "🟢" if net > 0 else "🔴" if net < 0 else "⚪"
            results[industry] = {"hits": hits, "net": net}
            print(f"\n  {icon} {industry} ({len(hits)}条, 净情绪{net:+d})")
            for h in hits[:3]:
                print(f"    {h['sentiment']} {h['title'][:55]}")

    no_hits = [ind for ind in INDUSTRY_KEYWORDS if ind not in results]
    if no_hits:
        print(f"\n  ⚪ 无消息: {', '.join(no_hits)}")

    print()
    return results


def section_d_holdings(holdings):
    """D. 持仓诊断"""
    s = get_session()
    print("=" * 60)
    print("  D. 持仓诊断")
    print("=" * 60)

    codes = ",".join(h["qt_code"] for h in holdings)
    try:
        r = s.get(f"https://qt.gtimg.cn/q={codes}", timeout=10)
        for line in r.text.strip().split(";"):
            if "~" not in line:
                continue
            parts = line.split("~")
            if len(parts) > 34:
                name = parts[1]
                price = float(parts[3]) if parts[3] else 0
                chg = parts[32]
                high = parts[33]
                low = parts[34]
                ts = parts[30]

                # 找到对应持仓
                for h in holdings:
                    if h["name"] in name:
                        pnl = (price - h["cost"]) / h["cost"] * 100 if price > 0 else 0
                        val = price * h["shares"]
                        print(f"\n  {name}")
                        print(f"    现价:{price} 涨跌:{chg}% 最高:{high} 最低:{low}")
                        print(f"    成本:{h['cost']} 盈亏:{pnl:+.2f}% 市值:{val/10000:.2f}万")
                        print(f"    止损:{h['stop_loss']} 止盈:{h['take_profit']}")
                        print(f"    数据时间:{ts}")

                        # 状态判断
                        if price > 0 and price <= h["stop_loss"]:
                            print(f"    🚨 已触发止损线！")
                        elif price > 0 and price >= h["take_profit"]:
                            print(f"    🎯 已触发止盈线！")
                        break
    except Exception as e:
        print(f"  获取失败: {e}")

    # 资金面
    try:
        s.trust_env = False
        r2 = s.get("https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/MoneyFlow.ssl_bkzj_ssggzj?page=1&num=200&sort=netamount&asc=0", timeout=10)
        data = json.loads(r2.text)
        for h in holdings:
            for d in data:
                n = d.get("name", "")
                if isinstance(n, str) and h["name"] in n:
                    net = float(d["netamount"])
                    pct = float(d["ratioamount"]) * 100
                    print(f"\n    资金面: 主力{'流入' if net > 0 else '流出'}{abs(net)/1e8:.1f}亿 占比{pct:.1f}%")
                    break
    except Exception:
        pass
    print()


def section_e_prediction(industry_results, holdings):
    """E. 明日预判"""
    print("=" * 60)
    print("  E. 明日预判与操作预案")
    print("=" * 60)

    # 基于产业消息判断
    bullish_sectors = [k for k, v in industry_results.items() if v["net"] > 0]
    bearish_sectors = [k for k, v in industry_results.items() if v["net"] < 0]

    if bullish_sectors:
        print(f"\n  📈 利好方向: {', '.join(bullish_sectors)}")
    if bearish_sectors:
        print(f"  📉 利空方向: {', '.join(bearish_sectors)}")

    # 持仓操作预案
    print(f"\n  📋 持仓操作预案:")
    for h in holdings:
        print(f"\n  {h['name']}:")
        print(f"    场景A 高开>2%: 持有观察，不追高")
        print(f"    场景B 平开: 按计划持有")
        print(f"    场景C 低开>2%: 观察资金面，流出则减仓")
        print(f"    止损: {h['stop_loss']}不动摇")
        print(f"    止盈: {h['take_profit']}到了就走")

    print()


def generate_daily_brief(holdings):
    """生成完整日报"""
    print("\n" + "=" * 60)
    print(f"  📊 每日简报")
    print(f"  生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print("=" * 60 + "\n")

    section_a_overseas()
    section_b_macro()
    industry_results = section_c_industry()
    section_d_holdings(holdings)
    section_e_prediction(industry_results, holdings)

    print("=" * 60)
    print("  简报完毕")
    print("=" * 60)


if __name__ == "__main__":
    import os, json as _json
    cfg_path = os.path.join(os.path.dirname(__file__), "config.json")
    if os.path.exists(cfg_path):
        with open(cfg_path) as f:
            cfg = _json.load(f)
        holdings = []
        for h in cfg["holdings"]:
            holdings.append({
                "name": h["name"],
                "qt_code": h["code"],
                "cost": h["cost"],
                "shares": h["shares"],
                "stop_loss": h["stop_loss"],
                "take_profit": h["take_profit"],
            })
    else:
        holdings = [
            {
                "name": "江波龙",
                "qt_code": "sz301308",
                "cost": 326.022,
                "shares": 900,
                "stop_loss": 330,
                "take_profit": 360,
            }
        ]
    generate_daily_brief(holdings)
