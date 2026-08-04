#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Sentry 链上例行扫描脚本
- 拉取 BTC/ETH 价格(CoinGecko)、稳定币偏差、Aave TVL(DeFiLlama)
- BTC 大额转账监控(mempool.space): 增量扫块 + 未确认大额, 交易所内部静默
- 按 Sentry 阈值判定 🔴/🟡/无触发
- 结果追加写入本地日志(按 ISO 周命名, 由 SENTRY_LOG_DIR 控制)
- 无触发时 stdout 为空(静默); 有触发时 stdout 输出警报文本(投递)
"""
import json, urllib.request, urllib.parse, datetime, os, ssl

# ---------------- 可调参数 ----------------
WHALE_SATS = 10_000_000_000     # 单笔大额阈值: 100 BTC
MEGA_SATS  = 50_000_000_000     # 巨鲸阈值: 500 BTC
MAX_PAGES  = 8                  # 每区块最多翻页数(每页25笔, 覆盖约200笔)
SCAN_BACK_BLOCKS = 6            # 首次运行回扫区块数(约1小时窗口)
STATE_PATH = os.environ.get("SENTRY_STATE_PATH", os.path.expanduser("~/.crypto-sentinel/state.json"))

# 已知交易所热钱包地址。
# 填入后: 输入输出都命中=内部归集(静默); 输入命中输出未命中=提币(🟡); 反=充值(🟡); 都未命中=巨鲸换手(🔴)
# 来源: spark.money 交易所地址库(spark.money/address/category/exchange) + mempool.space 格式验证 + bitinfocharts 交叉验证
# 更新时间: 2026-08-02 (每周刷新)
# 说明: 已剔除 spark 上无钱包标签且 mempool 校验失败的地址(OKX 待补); 未分类地址不收录
KNOWN_EXCHANGE_ADDRESSES = {
    # Binance (10): 热钱包/冷钱包/SAFU
    "bc1qm34lsc65zpw79lxes69zkqmk6ee3ewf0j77s3h",  # Hot
    "34xp4vRoCGJym3xR7yCVPFHoCNxv4Twseo",          # Cold
    "3M219KR5vEneNb47ewrPfWyb5jQ2DjxRP6",          # Cold
    "1NDyJtNTjmwk5xPNhjgAMu4HDHigtobu1s",          # Deprecated Hot
    "3LQUu4v9z6KNch71j7kbj8GPeAGUo1FW6a",          # Cold
    "3LYJfcfHPXYJreMsASk2jkn69LWEYKzexb",          # BTCB Reserve
    "3FHNBLobJnbCTFTVakh5TXmEneyf5PT61B",          # Cold
    "1PJiGp2yDLvUgqeBsuZVCBADArNsk6XEiw",          # Cold
    "34HpHYiyQwg69gFmCq2BGHjF1DZnZnBeBP",          # Cold
    "1BAuq7Vho2CEkVkUxbfU26LhwQjbCmWQkD",          # SAFU Fund
    # Coinbase (1)
    "bc1qxy2kgdygjrsqtzq2n0yrf2493p83kkfjhx0wlh",  # Cold
    # Kraken (3)
    "bc1q0ymzksy046tv4z88ts5nmu7s574umnwmdev3rt",  # Cold
    "bc1qy3uw2kk45uj9vsy52rjfhydm2tnd6hreu8vha3",  # Cold
    "bc1qukw69mjxwp30adfqddv6gcyva26laxz562rhlk",  # Cold
    # Bitfinex (3)
    "bc1qgdjqv0av3q56jvd82tkdjpy7gdp9ut8tlqmgrpmv24sq90ecnvqqjwvw97",  # Cold
    "1Kr6QSydW9bFQG1mXiPNNu6WpJGmUa9i1g",          # Hot
    "3JZq4atUahhuA9rLhXLMhhTo133J9rF97j",          # Cold
    # Bybit (1)
    "bc1qa2eu6p5rl9255e3xz7fcgm6snn4wl5kdfh7zpt05qp5fad9dmsys0qjg0e",  # Cold
    # OKX (3): whale-alert.io 交叉标注
    "bc1quhruqrghgcca950rvhtrg7cpd7u8k6svpzgzmrjy8xyukacl5lkq0r8l2d",  # Hot 主钱包(累计586万BTC)
    "bc1qn2cpj0hrl37wqh5q94kwrlhtj2lx8ahtw7ef5rg35tswxsqtvufqfmmrq2",  # 老热钱包
    "bc1qt0x0vrfw7a5f3y324ucpk4slm3r8xx9mmt9plmvn668udtvpad7s88xwys",  # 热钱包
    # Bitstamp (2)
    "3P3QsMVK89JBNqZQv5zMAKG8FK3kJM4rjt",          # General
    "1Drt3c8pSdrkyjuBiwVcSSixZwQtMZ3Tew",          # General
    # Upbit (6)
    "1Ay8vMC7R1UbyCCZRVULMV7iQpHSAbguJP",          # Cold
    "1CNtkWbb4grh8xtb8mhoZ6armNE9PHgzA8",          # Cold
    "1DzsfLRDfbmQM99xm59au2SrTY3YmciBSB",          # Cold
    "1GUfWdZQoo2pQ4BKHsiegxuZPnheY5ueTm",          # Cold
    "12HnxiXEeKUVjQRbMVTytsGWnzHd5LdGCt",          # Cold
    "17uULjz9moeLyjXHoKNwDRgKzf8ahY3Jia",          # Cold
    # Gemini (2)
    "bc1q7e6qu5smalrpgqrx9k2gnf0hgjyref5p36ru2m",  # General
    "3MgEAFWu1HKSnZ5ZsC8qf61ZW18xrP5pgd",          # Cold
    # Crypto.com (3)
    "bc1qr4dl5wa7kl8yu792dceg9z5knl2gkn220lk7a9",  # Cold
    "bc1q4c8n5t00jmj8temxdgcc3t32nkg2wjwz24lywv",  # Hot
    "bc1qlt5nm3kflne7rht4alsnzdzad878ld5rcu4na0",  # Cold
}

# ---------------- 基础工具 ----------------
def _ctx():
    for cafile in ("/etc/ssl/cert.pem", "/etc/pki/tls/certs/ca-bundle.crt"):
        if os.path.exists(cafile):
            return ssl.create_default_context(cafile=cafile)
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx

_SSLCTX = _ctx()

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "sentry/1.0"})
    with urllib.request.urlopen(req, timeout=20, context=_SSLCTX) as r:
        return json.loads(r.read())

def pct_dev(price, peg=1.0):
    if not price:
        return None
    return (price - peg) / peg * 100

def load_state():
    try:
        with open(STATE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"last_height": None, "reported": []}

def save_state(st):
    try:
        os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
        with open(STATE_PATH, "w", encoding="utf-8") as f:
            json.dump(st, f)
    except Exception:
        pass

# ---------------- 大额转账分类 ----------------
def classify_whale(tx):
    """返回 (type, btc_amount)。type: exchange-internal/withdraw/deposit/whale"""
    total = sum(v.get("value", 0) for v in tx.get("vout", []))
    btc = total / 1e8
    out_addrs = {v.get("scriptpubkey_address") for v in tx.get("vout", []) if v.get("scriptpubkey_address")}
    in_known = any(
        (v.get("prevout") or {}).get("scriptpubkey_address") in KNOWN_EXCHANGE_ADDRESSES
        for v in tx.get("vin", []) if v.get("prevout")
    )
    out_known = bool(out_addrs & KNOWN_EXCHANGE_ADDRESSES)
    if in_known and out_known:
        return "exchange-internal", btc
    if in_known and not out_known:
        return "withdraw", btc
    if not in_known and out_known:
        return "deposit", btc
    return "whale", btc

def fmt_addr_set(tx, limit=3):
    addrs = []
    for v in tx.get("vout", []):
        a = v.get("scriptpubkey_address")
        if a and a not in addrs:
            addrs.append(a)
    shown = ", ".join(a[:12] + "…" for a in addrs[:limit])
    if len(addrs) > limit:
        shown += f" (+{len(addrs)-limit})"
    return shown

# ---------------- 主流程 ----------------
now = datetime.datetime.now(datetime.timezone.utc)
iso = now.isocalendar()
week_label = f"{iso.year}-W{iso.week:02d}"
date_str = now.strftime("%Y-%m-%d")
time_str = now.strftime("%H:%M")
full_ts = now.strftime("%Y-%m-%d %H:%M:%S UTC")
beijing = now.astimezone(datetime.timezone(datetime.timedelta(hours=8))).strftime("%H:%M CST")
sentry_id = f"{now.strftime('%Y%m%d-%H%M')}"

LOG_DIR = os.environ.get("SENTRY_LOG_DIR")
LOG_PATH = os.path.join(LOG_DIR, f"哨兵日志_{week_label}.md") if LOG_DIR else None

alerts = []          # (priority, text)
lines = [f"\n### Sentry #{sentry_id} | 例行扫描 | UTC {full_ts} (北京 {beijing})", ""]

# ---------- 1. 价格 & 稳定币 (CoinGecko) ----------
try:
    prices = get("https://api.coingecko.com/api/v3/simple/price"
                 "?ids=bitcoin,ethereum,tether,usd-coin"
                 "&vs_currencies=usd&include_24hr_change=true&include_24hr_vol=true&include_1hr_change=true")
    lines.append("### ① 市场异常检测 (CoinGecko)")
    for cid, name in [("bitcoin", "BTC"), ("ethereum", "ETH")]:
        d = prices.get(cid, {})
        usd = d.get("usd")
        ch1 = d.get("usd_1h_change")
        ch24 = d.get("usd_24h_change")
        vol = d.get("usd_24h_vol")
        # CoinGecko 免费层 1h 经常为 null → 统一以 24h 口径判定
        ch = ch24 if ch1 is None else ch1
        ch_note = "(1h)" if ch1 is not None else "(24h)"
        flag = "✅"
        if ch is not None:
            if abs(ch) >= 20:
                flag = "🔴"
                alerts.append(("🔴", f"价格异常: {name} {ch_note}变化 {ch:+.2f}% @ ${usd:,.2f}"))
            elif abs(ch) >= 10:
                flag = "🟡"
                alerts.append(("🟡", f"价格波动: {name} {ch_note}变化 {ch:+.2f}% @ ${usd:,.2f}"))
        vol_s = f" | vol ${vol/1e9:.2f}B" if vol else ""
        lines.append(f"- {name}: ${usd:,.2f} | {ch_note} {ch:+.2f}% | 24h {ch24:+.2f}%{vol_s} | {flag}")
    for cid, name in [("tether", "USDT"), ("usd-coin", "USDC")]:
        usd = prices.get(cid, {}).get("usd")
        dev = pct_dev(usd)
        flag = "✅"
        if dev is not None:
            if abs(dev) >= 2:
                flag = "🔴"
                alerts.append(("🔴", f"稳定币脱锚: {name} ${usd:.6f} (偏差 {dev:+.2f}%)"))
            elif abs(dev) >= 1:
                flag = "🟡"
                alerts.append(("🟡", f"稳定币偏离: {name} ${usd:.6f} (偏差 {dev:+.2f}%)"))
        dev_s = f" (偏差 {dev:+.2f}%)" if dev is not None else ""
        lines.append(f"- {name}: ${usd:.6f}{dev_s} | {flag}")
    lines.append("")
except Exception as e:
    lines.append(f"- ⚠️ CoinGecko 获取失败: {e}\n")

# ---------- 2. Aave TVL (DeFiLlama) ----------
try:
    aave = get("https://api.llama.fi/protocol/aave")
    tvl_arr = aave.get("tvl", [])
    cur_tvl = tvl_arr[-1]["totalLiquidityUSD"] if tvl_arr else None
    past_tvl = None
    target_ts = now.timestamp() - 86400
    for pt in tvl_arr:
        if pt["date"] >= target_ts:
            past_tvl = pt["totalLiquidityUSD"]
            break
    lines.append("### ② Aave TVL (DeFiLlama)")
    if cur_tvl is not None:
        chg = pct_dev(cur_tvl, past_tvl) if past_tvl else None
        flag = "✅"
        if chg is not None:
            if abs(chg) >= 30:
                flag = "🔴"
                alerts.append(("🔴", f"TVL异常: Aave 24h变化 {chg:+.1f}% (${cur_tvl/1e9:.2f}B)"))
            elif abs(chg) >= 15:
                flag = "🟡"
                alerts.append(("🟡", f"TVL波动: Aave 24h变化 {chg:+.1f}% (${cur_tvl/1e9:.2f}B)"))
        chg_s = f" | 24h {chg:+.1f}%" if chg is not None else ""
        lines.append(f"- Aave V3: ${cur_tvl/1e9:.2f}B{chg_s} | {flag}")
    else:
        lines.append("- Aave TVL 数据为空")
    lines.append("")
except Exception as e:
    lines.append(f"- ⚠️ Aave TVL 获取失败: {e}\n")

# ---------- 2.5 Polymarket 关键市场 (Gamma API) ----------
# 监控表: (key, 搜索词, 显示名)。按成交量最高的活跃市场取概率。
# 变化阈值: ≥10pp 🟡 / ≥20pp 🔴 (对比上次扫描)
PM_WATCH = [
    ("fomc_hike", "Fed rate hike happen in 2026", "2026美联储加息"),
    ("btc_150k", "Bitcoin hit 150k by December", "BTC到$150k(年内)"),
    ("kraken_ipo", "Kraken IPO", "Kraken IPO"),
    ("pumpfun_airdrop", "Pump.fun airdrop", "Pump.fun空投"),
    ("ai_bubble", "AI bubble", "AI泡沫破裂"),
    ("usdc_usdt", "USDC market cap half of Tether", "USDC达USDT一半"),
]
lines.append("### ③ Polymarket 预测市场 (Gamma)")
try:
    st = load_state()
    pm_last = st.get("pm_last", {})
    pm_now = {}
    for key, q, label in PM_WATCH:
        try:
            d = get("https://gamma-api.polymarket.com/public-search?q=" + urllib.parse.quote(q))
            best = None
            for ev in d.get("events", []):
                for m in ev.get("markets", []):
                    if not m.get("active", True):
                        continue
                    try:
                        op = json.loads(m.get("outcomePrices", "[]"))
                        vol = float(m.get("volume", 0) or 0)
                    except Exception:
                        continue
                    if op:
                        if best is None or vol > best[1]:
                            best = (float(op[0]) * 100, vol, m.get("question", ""))
            if best:
                prob, vol, qtxt = best
                pm_now[key] = prob
                prev = pm_last.get(key)
                chg = prob - prev if prev is not None else None
                chg_s = f" | 较上次 {chg:+.1f}pp" if chg is not None else ""
                flag = "✅"
                if chg is not None and abs(chg) >= 20:
                    flag = "🔴"
                    alerts.append(("🔴", f"PM剧变: {label} {prev:.0f}%→{prob:.0f}%"))
                elif chg is not None and abs(chg) >= 10:
                    flag = "🟡"
                    alerts.append(("🟡", f"PM变化: {label} {prev:.0f}%→{prob:.0f}%"))
                lines.append(f"- {label}: **{prob:.1f}%** | vol ${vol/1e6:.2f}M{chg_s} | {flag}")
            else:
                lines.append(f"- {label}: 未找到活跃市场")
        except Exception as e:
            lines.append(f"- {label}: 查询失败 ({str(e)[:50]})")
    st["pm_last"] = pm_now
    save_state(st)
except Exception as e:
    lines.append(f"- ⚠️ Polymarket 整体失败: {e}")
lines.append("")

# ---------- 2.6 BTC 期权 (Deribit) ----------
# DVOL(30d IV指数) + ATM IV(近月 strike≈现价的 C/P mark_iv 均值)
# 阈值: IV≥60% 🟡 (波动爆发信号); skew 无 delta 字段, 需 Block Scholes 手动
lines.append("### ④ BTC 期权 (Deribit)")
try:
    now_ms = int(now.timestamp() * 1000)
    d = get(f"https://www.deribit.com/api/v2/public/get_volatility_index_data?currency=BTC&start_timestamp={now_ms-7200000}&end_timestamp={now_ms}&resolution=3600")
    _r = d.get("result")
    dv_rows = _r.get("data", []) if isinstance(_r, dict) else []
    dvol = None
    if dv_rows:
        _last = dv_rows[-1]
        dvol = _last.get("close") if isinstance(_last, dict) else (_last[-1] if isinstance(_last, (list, tuple)) and len(_last) >= 5 else None)
    dvol_s = f"**{dvol:.1f}%**" if dvol is not None else "—"
    bs = get("https://www.deribit.com/api/v2/public/get_book_summary_by_currency?currency=BTC&kind=option")
    insts = bs.get("result", [])
    atm_list = []
    for i in insts:
        name = i.get("instrument_name", "")
        if i.get("mark_iv") is None or i.get("underlying_price") is None:
            continue
        try:
            strike = float(name.split("-")[2])
        except Exception:
            continue
        atm_list.append((abs(strike - i["underlying_price"]), i["mark_iv"], name))
    atm_list.sort()
    atm_ivs = [x[1] for x in atm_list[:20]]
    atm_iv = sum(atm_ivs) / len(atm_ivs) if atm_ivs else None
    atm_s = f"**{atm_iv:.1f}%**" if atm_iv is not None else "—"
    flag = "✅"
    if (dvol or 0) >= 60 or (atm_iv or 0) >= 60:
        flag = "🟡"
        alerts.append(("🟡", f"期权IV冲高: DVOL {dvol:.0f}% / ATM {atm_iv:.0f}%"))
    und = insts[0].get("underlying_price") if insts and insts[0].get("underlying_price") else None
    und_s = f" | BTC现价 ${und:,.0f}" if und else ""
    lines.append(f"- DVOL(30d IV): {dvol_s} | ATM IV(近月): {atm_s}{und_s} | {flag}")
    lines.append("- ⚠️ skew 需 Block Scholes 手动采集 (Deribit book API 无 delta)")
except Exception as e:
    lines.append(f"- ⚠️ 期权数据获取失败: {e}")
lines.append("")

# ---------- 3. BTC 大额转账 (mempool.space) ----------
whale_log = []
try:
    st = load_state()
    reported = set(st.get("reported", []))
    new_reported = set(reported)

    # 3a. 未确认内存池大额 (mempool/recent, 单请求, 拿最新约100笔)
    mempool_whales = []
    try:
        recent = get("https://mempool.space/api/mempool/recent")
        for tx in recent:
            if tx.get("value", 0) >= WHALE_SATS and tx["txid"] not in new_reported:
                try:
                    detail = get(f"https://mempool.space/api/tx/{tx['txid']}")
                    ttype, btc = classify_whale(detail)
                except Exception:
                    ttype, btc = "whale", tx.get("value", 0) / 1e8
                mempool_whales.append((tx["txid"], ttype, btc))
                new_reported.add(tx["txid"])
    except Exception as e:
        lines.append(f"- ⚠️ mempool recent 获取失败: {e}")

    # 3b. 已确认区块增量扫描
    try:
        blocks = get("https://mempool.space/api/blocks")
        tip = blocks[0]["height"]
        start = st.get("last_height") or (tip - SCAN_BACK_BLOCKS)
        scanned = 0
        for blk in blocks:
            h = blk["height"]
            if h <= start:
                break
            for page in range(MAX_PAGES):
                txs = get(f"https://mempool.space/api/block/{blk['id']}/txs?start_index={page*25}&limit=25")
                if not txs:
                    break
                for tx in txs:
                    total = sum(v.get("value", 0) for v in tx.get("vout", []))
                    if total >= WHALE_SATS and tx["txid"] not in new_reported:
                        ttype, btc = classify_whale(tx)
                        whale_log.append((tx["txid"], ttype, btc, blk["timestamp"], fmt_addr_set(tx)))
                        new_reported.add(tx["txid"])
                if len(txs) < 25:
                    break
                scanned += 1
        st["last_height"] = tip
    except Exception as e:
        lines.append(f"- ⚠️ 区块扫描失败: {e}")

    # 3c. 写日志
    st["reported"] = list(new_reported)[-500:]
    save_state(st)
    lines.append("### ③ BTC 大额转账 (mempool.space)")
    for txid, ttype, btc in mempool_whales:
        flag = "🔴" if btc >= MEGA_SATS / 1e8 else "🟡"
        lines.append(f"- {flag} [未确认] {btc:,.2f} BTC | {ttype} | txid {txid[:16]}…")
        if btc >= MEGA_SATS / 1e8:
            alerts.append(("🔴", f"未确认大额转账: {btc:,.2f} BTC | txid {txid[:16]}…"))
    if whale_log:
        for txid, ttype, btc, ts, addrs in whale_log:
            ts_str = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%H:%M")
            flag = "✅"
            if ttype == "exchange-internal":
                flag = "⚪"  # 交易所内部归集, 只记录不推送
            elif btc >= MEGA_SATS / 1e8:
                flag = "🔴"
                alerts.append(("🔴", f"巨鲸转账: {btc:,.2f} BTC | {ttype} | txid {txid[:16]}… | 高度区块 {ts_str}UTC"))
            elif ttype in ("withdraw", "deposit"):
                flag = "🟡"
                alerts.append(("🟡", f"{'提币' if ttype=='withdraw' else '充值'}: {btc:,.2f} BTC | txid {txid[:16]}…"))
            else:
                flag = "🟡" if btc >= WHALE_SATS / 1e8 else "✅"
            lines.append(f"- {flag} {btc:,.2f} BTC | {ttype} | {ts_str}UTC | {addrs} | {txid[:16]}…")
    else:
        lines.append("- 本轮无 ≥100 BTC 转账")
    lines.append("")
except Exception as e:
    lines.append(f"- ⚠️ 大额转账模块异常: {e}\n")

# ---------- 写入日志 (可选: 设 SENTRY_LOG_DIR 启用) ----------
if LOG_DIR:
    os.makedirs(LOG_DIR, exist_ok=True)
    block = "\n".join(lines) + "\n"
    if os.path.exists(LOG_PATH):
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(block)
    else:
        header = (f"---\ntags: [哨兵日志, Sentry, 链上情报]\nweek: {week_label}\nperiod: {week_label}\n---\n\n"
                  f"# 哨兵日志 - {week_label}\n\n"
                  f"> Sentry 例行情报扫描记录。只含原始数据与阈值判定，不含分析。\n"
                  f"> 数据源: CoinGecko / DeFiLlama / mempool.space\n\n---\n")
        with open(LOG_PATH, "w", encoding="utf-8") as f:
            f.write(header + block)

# ---------- 输出: 有触发才 print(投递), 无触发静默 ----------
if alerts:
    out = [f"Sentry #{sentry_id} | 例行扫描 | UTC {full_ts}"]
    for prio, text in alerts:
        out.append(f"{prio} {text}")
    print("\n".join(out))

# ---------- 看板集成 (分析师决策 t_d73a01fa: A 全自动+护栏) ----------
# 规则: 🔴 建卡给 analyst; 🟡 保持推送, 同类型连续≥2次扫描未缓解才升级建卡
# 去重: idempotency-key = sentry:{type}:{YYYYMMDD}[:txid前12位], 每日同类型最多一张
import subprocess, re as _re
KANBAN_BIN = os.environ.get("KANBAN_BIN") or None

def _event_type(text):
    return text.split(":")[0].strip() if ":" in text else text[:20]

def _txid_suffix(text):
    m = _re.search(r"txid ([0-9a-fA-F]{6,})", text)
    return ":" + m.group(1)[:12] if m else ""

def _create_card(etype, text):
    key = f"sentry:{etype}:{now.strftime('%Y%m%d')}{_txid_suffix(text)}"
    title = f"【Sentry 🔴】{etype}"
    body = (f"## Sentry 🔴 事件 (自动生成)\n"
            f"- 事件: {etype}\n"
            f"- 触发: {full_ts} | {text}\n"
            f"- 数据源: CoinGecko / DeFiLlama / mempool.space / Polymarket / Deribit\n"
            f"- 日志: 哨兵日志_{week_label}.md\n"
            f"请按 sentinel-intake 协议: 完整度评估 → 三维分析 → 情景推演 → 补充需求")
    cmd = [KANBAN_BIN, "kanban", "create", title,
           "--assignee", "analyst", "--body", body,
           "--priority", "5", "--created-by", "sentry",
           "--workspace", "scratch", "--idempotency-key", key]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        out = (r.stdout or "") + (r.stderr or "")
        m = _re.search(r"t_[0-9a-f]{6,}", out)
        return (m.group(0) if m else "?"), out.strip()[:100]
    except Exception as e:
        return None, f"建卡失败: {e}"

if alerts and KANBAN_BIN:
    _st = load_state()
    _yl = _st.get("yl_persist", {})
    _seen = set()
    for _prio, _text in alerts:
        _et = _event_type(_text)
        if _et in _seen:
            continue
        _seen.add(_et)
        if _prio == "🔴":
            _tid, _info = _create_card(_et, _text)
            print(f"📋 看板: {_et} → 建卡 {_tid} ({_info})")
            _yl[_et] = 0
        elif _prio == "🟡":
            _yl[_et] = _yl.get(_et, 0) + 1
            if _yl[_et] >= 2:
                _tid, _info = _create_card(_et + "-升级", _text + " (连续≥2次扫描未缓解)")
                print(f"📋 看板: {_et} 升级 → 建卡 {_tid} ({_info})")
                _yl[_et] = 0
    _active_types = {_event_type(t) for _, t in alerts}
    _st["yl_persist"] = {k: v for k, v in _yl.items() if k in _active_types}
    save_state(_st)
