#!/usr/bin/env python3
import requests,json
from datetime import datetime

s=requests.Session()

# 1. 行情
r=s.get("https://qt.gtimg.cn/q=sz301308,sz001309,sh688525,sh603986,sz300475,sz002185,sh000001,sz399001,sz399006",timeout=10)
stocks={}
for line in r.text.strip().split(";"):
    if "~" in line:
        p=line.split("~")
        if len(p)>38:
            stocks[p[1]]={"price":float(p[3]) if p[3] else 0,"chg":float(p[32]) if p[32] else 0,
                "high":float(p[33]) if p[33] else 0,"low":float(p[34]) if p[34] else 0,
                "vol":float(p[37])/1e4 if p[37] else 0}

jbl=stocks.get("江波龙",{})
price=jbl.get("price",0)
chg=jbl.get("chg",0)
high=jbl.get("high",0)
low=jbl.get("low",0)
# 从config.json读取参数
import os
cfg_path = os.path.join(os.path.dirname(__file__), "config.json")
if os.path.exists(cfg_path):
    with open(cfg_path) as f:
        cfg = json.load(f)
    h = cfg["holdings"][0]
    cost, stop, tp = h["cost"], h["stop_loss"], h["take_profit"]
else:
    cost=326.022; stop=330; tp=360

# 2. 资金面
s.trust_env=False
cap_data={}
try:
    for asc in [0,1]:
        r2=s.get(f"https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/MoneyFlow.ssl_bkzj_ssggzj?page=1&num=200&sort=netamount&asc={asc}",timeout=10)
        data=json.loads(r2.text)
        for d in data:
            n=d.get("name","")
            if isinstance(n,str) and any(k in n for k in ["江波","德明","佰维","兆易","香农"]):
                cap_data[n]={"net":float(d.get("netamount",0)),"r0":float(d.get("r0_net","0") or "0")}
except: pass

jbl_net=cap_data.get("江波龙",{}).get("net",0)
jbl_r0=cap_data.get("江波龙",{}).get("r0",0)

# 3. 板块
sector=["江波龙","德明利","佰维存储","兆易创新","香农芯创","华天科技"]
sector_up=sum(1 for n in sector if stocks.get(n,{}).get("chg",0)>0)
sector_list=[(n,stocks.get(n,{}).get("chg",0),cap_data.get(n,{}).get("net",0)) for n in sector if n in stocks]
best=max(sector_list,key=lambda x:x[1]) if sector_list else ("--",0,0)

# 4. 大盘
sh=stocks.get("上证指数",{}); sz=stocks.get("深证成指",{}); cy=stocks.get("创业板指",{})

# 5. 量价(动态计算5日均量)
try:
    kr=s.get(f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={h['code']},day,,,5,qfq",timeout=8)
    kd=json.loads(kr.text)
    kdays=kd.get("data",{}).get(h["code"],{}).get("day",[]) or kd.get("data",{}).get(h["code"],{}).get("qfqday",[])
    vol_5avg=sum(float(d[5]) for d in kdays[-5:])/5/10000 if len(kdays)>=5 else 1400
except:
    vol_5avg=1400
vol_ratio=jbl.get("vol",0)/vol_5avg if vol_5avg>0 else 1
if vol_ratio>1.5 and chg>0: vp="放量涨(强)"
elif vol_ratio>1.5 and chg<0: vp="放量跌(弱⚠️)"
elif vol_ratio<0.7 and chg>0: vp="缩量涨(乏力)"
elif vol_ratio<0.7 and chg<0: vp="缩量跌(消化)"
else: vp="量价平"

# 6. 形态
if chg>3: pattern="强势上涨"
elif jbl.get("low",0)>0 and (price-low)/(high-low+0.01)>0.7 and chg<0: pattern="低开拉回(V型)"
elif jbl.get("high",0)>0 and (price-low)/(high-low+0.01)<0.3 and chg>0: pattern="冲高回落"
elif abs(chg)<1: pattern="横盘震荡"
elif chg<-3: pattern="大幅回调⚠️"
else: pattern="小幅调整" if chg<0 else "温和上涨"

# 7. 资金变化方向(和历史比)
hist_cap=[5.2,7.6,-2.5]  # 4/7,4/8,4/9历史
if jbl_net/1e8>hist_cap[-1]: cap_dir="↑好转"
elif jbl_net/1e8<hist_cap[-1]: cap_dir="↓恶化"
else: cap_dir="→持平"

# 8. 事件倒计时(从config.json读取)
events=[]
today=datetime.now().date()
for ev in cfg.get("risk_calendar",[]):
    try:
        ev_date=datetime.strptime(ev["date"],"%Y-%m-%d").date()
        days_left=(ev_date-today).days
        if 0<=days_left<=30:
            icon="⚠️" if ev.get("type")=="利空" else "📋"
            events.append(f"{icon}{ev['event'][:10]} {days_left}天后")
    except: pass

# 输出
now=datetime.now().strftime("%H:%M")
print(f"━━━ V5监控 {now} ━━━")

# 警报
if price<=stop: print(f"🚨🚨 止损触发！{price}≤{stop}")
elif price<=310: print(f"📌📌 接仓区间！{price}")
elif price>=tp: print(f"🎯🎯 止盈触发！{price}≥{tp}")

# 持仓
pnl=(price-cost)/cost*100
print(f"📈 江波龙 {price}({chg:+.2f}%) 盈亏{pnl:+.2f}%")
print(f"   止损{stop}(差{price-stop:.1f}) 止盈{tp}(差{tp-price:.1f})")

# 资金面
cap_icon="🟢" if jbl_net>0 else "🔴"
print(f"💰 {cap_icon}主力{jbl_net/1e8:+.1f}亿 超大单{jbl_r0/1e8:+.1f}亿 {cap_dir}")

# 量价+形态
print(f"📊 量比{vol_ratio:.1f} {vp} | 形态:{pattern}")

# 板块
print(f"🏭 存储{sector_up}/{len(sector_list)}涨 龙头:{best[0]}{best[1]:+.1f}%")
for n,c,cap in sector_list:
    tag="📌" if n=="江波龙" else ("🔥" if c==best[1] else "  ")
    cs=f"{cap/1e8:+.1f}亿" if cap!=0 else "  --"
    print(f"   {tag}{n[:4]} {c:+5.1f}% {cs}")

# 大盘
print(f"🌍 沪{sh.get('chg',0):+.2f}% 深{sz.get('chg',0):+.2f}% 创{cy.get('chg',0):+.2f}%")

# 预判+事件
if jbl_net<-2e8 and chg<-1: outlook="资金流出+下跌，偏弱"
elif jbl_net<-1e8 and chg>-0.5: outlook="资金出但价格撑住，多空分歧"
elif jbl_net>0 and chg>0: outlook="资金入+涨，看多"
elif jbl_net>0 and chg<0: outlook="资金入但跌，洗盘"
else: outlook="震荡消化"
print(f"⏭️ {outlook}")
if events: print(f"📅 {' | '.join(events)}")
print(f"━━━━━━━━━━━━━━━━━━")
