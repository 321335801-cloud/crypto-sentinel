#!/usr/bin/env python3
"""
Deribit API 交易助手 (开源脱敏版)
# 环境变量: DERIBIT_CLIENT_ID / DERIBIT_CLIENT_SECRET / DERIBIT_BASE_URL(可选, 默认主网)
用法: python3 client.py <命令> [参数]

命令:
  account [currency]     — 账户摘要 (BTC/ETH/USDC)
  balance                — 所有币种余额
  positions [currency]   — 持仓列表
  orderbook <symbol>     — 订单簿深度
  ticker <symbol>        — 实时行情
  simulate '<json>'      — 模拟交易（不实际下单）
  place_order <json>     — 下单 (JSON格式)
  cancel <order_id>      — 撤单
  cancel_all             — 全部撤单
  open_orders [currency] — 当前挂单
  funding <currency>     — 资金费率
  index <currency>       — 指数价格
  instruments [currency] [kind] — 可用交易品种
"""

import json
import os
import sys
import time
import ssl
import urllib.request
import urllib.parse
import urllib.error

# 创建带证书的SSL上下文
try:
    import certifi
    ssl_context = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    ssl_context = ssl.create_default_context()
    # macOS fallback: 使用系统证书
    ssl_context.load_default_certs()

CLIENT_ID = os.environ.get("DERIBIT_CLIENT_ID", "")
CLIENT_SECRET = os.environ.get("DERIBIT_CLIENT_SECRET", "")
BASE_URL = os.environ.get("DERIBIT_BASE_URL", "https://www.deribit.com/api/v2")

_token = None
_token_expiry = 0


def api_request(method, params=None, is_private=False):
    """Deribit JSON-RPC 请求"""
    global _token, _token_expiry

    if is_private and (not _token or time.time() > _token_expiry - 30):
        _authenticate()

    url = f"{BASE_URL}/{method}"
    
    if is_private:
        headers = {"Authorization": f"Bearer {_token}"}
        if params:
            query = urllib.parse.urlencode(params)
            url = f"{url}?{query}"
    else:
        headers = {}
        if params:
            query = urllib.parse.urlencode(params)
            url = f"{url}?{query}"

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, context=ssl_context) as resp:
            data = json.loads(resp.read())
            if data.get("error"):
                print(f"❌ API错误: {json.dumps(data['error'], indent=2)}", file=sys.stderr)
                return None
            return data.get("result")
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        print(f"❌ HTTP {e.code}: {body}", file=sys.stderr)
        return None
    except Exception as e:
        print(f"❌ 请求失败: {e}", file=sys.stderr)
        return None


def _authenticate():
    """获取 access token"""
    global _token, _token_expiry
    if not CLIENT_ID or not CLIENT_SECRET:
        print("❌ 未设置 DERIBIT_CLIENT_ID / DERIBIT_CLIENT_SECRET 环境变量", file=sys.stderr)
        return None
    params = {
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "grant_type": "client_credentials"
    }
    result = api_request("public/auth", params, is_private=False)
    if result:
        _token = result["access_token"]
        _token_expiry = time.time() + result["expires_in"]
        return _token
    return None


def cmd_account(currency="BTC"):
    result = api_request(f"private/get_account_summary", {"currency": currency.upper(), "extended": "true"}, is_private=True)
    if result:
        print(f"\n{'='*50}")
        print(f"📍 {currency.upper()} 账户")
        print(f"{'='*50}")
        print(f"用户名:     {result.get('username', 'N/A')}")
        print(f"系统名:     {result.get('system_name', 'N/A')}")
        print(f"保证金模型: {result.get('margin_model', 'N/A')}")
        print(f"交叉抵押:   {'开启' if result.get('cross_collateral_enabled') else '关闭'}")
        print(f"投资组合:   {'开启' if result.get('portfolio_margining_enabled') else '关闭'}")
        print(f"---")
        print(f"余额:       {result.get('balance', 0)}")
        print(f"权益:       {result.get('equity', 0)}")
        print(f"保证金余额: {result.get('margin_balance', 0)}")
        print(f"可用资金:   {result.get('available_funds', 0)}")
        print(f"初始保证金: {result.get('initial_margin', 0)}")
        print(f"维持保证金: {result.get('maintenance_margin', 0)}")
        print(f"未实现盈亏: {result.get('session_upl', 0)}")
        print(f"已实现盈亏: {result.get('session_rpl', 0)}")


def cmd_balance():
    for c in ["BTC", "ETH", "USDC"]:
        cmd_account(c)


def cmd_positions(currency="BTC"):
    result = api_request(f"private/get_positions", {"currency": currency.upper()}, is_private=True)
    if result is None:
        return
    if not result:
        print(f"📭 无 {currency.upper()} 持仓")
        return
    for p in result:
        print(f"\n📊 {p.get('instrument_name', '?')}")
        print(f"   方向:    {'多头' if p.get('size', 0) > 0 else '空头'} | 数量: {abs(p.get('size', 0))}")
        print(f"   开仓价:  {p.get('average_price', 0)}")
        print(f"   标记价:  {p.get('mark_price', 0)}")
        print(f"   未实现:  {p.get('floating_profit_loss', 0)}")
        print(f"   已实现:  {p.get('realized_profit_loss', 0)}")
        print(f"   保证金:  {p.get('initial_margin', 0)}")
        print(f"   杠杆:    {p.get('leverage', '?')}x")


def cmd_orderbook(symbol):
    result = api_request(f"public/get_order_book", {"instrument_name": symbol.upper()})
    if result:
        print(f"\n📖 {result.get('instrument_name', symbol)} 订单簿")
        print(f"   指数: {result.get('index_price', '?')}")
        print(f"   标记: {result.get('mark_price', '?')}")
        print(f"   最新: {result.get('last_price', '?')}")
        print(f"   24h变化: {result.get('change_24h', '?')}%")
        print(f"   24h成交量: {result.get('stats', {}).get('volume', '?')}")
        print(f"   BTC-DV: {result.get('stats', {}).get('low', '?')} ~ {result.get('stats', {}).get('high', '?')}")
        print(f"\n   📈 买盘 (Bids) 前5:")
        for bid in (result.get('bids') or [])[:5]:
            print(f"      {bid[1]:.6f} @ {bid[0]:,.2f}")
        print(f"\n   📉 卖盘 (Asks) 前5:")
        for ask in (result.get('asks') or [])[:5]:
            print(f"      {ask[1]:.6f} @ {ask[0]:,.2f}")


def cmd_ticker(symbol):
    result = api_request(f"public/ticker", {"instrument_name": symbol.upper()})
    if result:
        print(f"\n📊 {result.get('instrument_name', symbol)} 实时行情")
        for k in ["last_price", "mark_price", "index_price", "bid_price", "ask_price",
                   "open_interest", "volume_usd", "stats", "timestamp"]:
            v = result.get(k, '?')
            if k == "stats" and v:
                print(f"   24h 高/低: {v.get('high', '?')} / {v.get('low', '?')}")
                print(f"   24h 成交量: {v.get('volume', '?')}")
                print(f"   24h 变化:  {v.get('change', '?')}%")
            elif k != "stats":
                print(f"   {k}: {v}")


def cmd_place_order(order_json):
    """下单: {"instrument_name":"BTC-PERPETUAL","amount":10,"type":"limit","price":60000,"label":"my-order"}"""
    params = json.loads(order_json)
    result = api_request("private/place_order", params, is_private=True)
    if result:
        print(f"✅ 下单成功!")
        print(f"   订单ID: {result.get('order', {}).get('order_id', '?')}")
        print(f"   状态:   {result.get('order', {}).get('order_state', '?')}")
        print(f"   价格:   {result.get('order', {}).get('price', '?')}")
        print(f"   数量:   {result.get('order', {}).get('amount', '?')}")
        print(f"   已成交: {result.get('order', {}).get('filled_amount', '?')}")
        print(f"   Fee:    {result.get('order', {}).get('commission', '?')}")
        return result
    return None


def cmd_cancel(order_id):
    result = api_request("private/cancel", {"order_id": order_id}, is_private=True)
    if result:
        print(f"✅ 已撤单: {order_id}")


def cmd_cancel_all():
    result = api_request("private/cancel_all", {}, is_private=True)
    if result:
        print(f"✅ 已撤销所有订单")


def cmd_open_orders(currency=None):
    params = {}
    if currency:
        params["currency"] = currency.upper()
    result = api_request("private/get_open_orders", params, is_private=True)
    if result is None:
        return
    if not result:
        print("📭 无当前挂单")
        return
    for o in result:
        print(f"\n📋 {o.get('instrument_name', '?')}")
        print(f"   订单ID: {o.get('order_id', '?')}")
        print(f"   方向:    {'买入' if o.get('direction', '?') == 'buy' else '卖出'}")
        print(f"   类型:    {o.get('order_type', '?')}")
        print(f"   价格:    {o.get('price', '?')}")
        print(f"   数量:    {o.get('amount', '?')} / 已成交: {o.get('filled_amount', '?')}")
        print(f"   状态:    {o.get('order_state', '?')}")


def cmd_funding(currency="BTC"):
    # 从ticker获取资金费率
    inst = f"{currency.upper()}-PERPETUAL"
    result = api_request(f"public/ticker", {"instrument_name": inst})
    if result:
        print(f"\n💸 {inst} 资金费率")
        print(f"   当前资金费率: {float(result.get('current_funding', 0)) * 100:.4f}%")
        print(f"   8小时费率:   {float(result.get('funding_8h', 0)) * 100:.4f}%")
        print(f"   下次资金时间: {result.get('next_funding_timestamp', '?')}")
    else:
        # 试试线性永续
        inst2 = f"{currency.upper()}_USDC-PERPETUAL"
        result = api_request(f"public/ticker", {"instrument_name": inst2})
        if result:
            print(f"\n💸 {inst2} 资金费率")
            print(f"   当前资金费率: {float(result.get('current_funding', 0)) * 100:.6f}%")
            print(f"   8小时费率:   {float(result.get('funding_8h', 0)) * 100:.6f}%")


def cmd_index(currency="BTC"):
    result = api_request("public/get_index", {"currency": currency.upper()})
    if result:
        print(f"\n📊 {currency.upper()} 指数价格: {result.get(f'{currency.lower()}_index', '?')}")


def cmd_instruments(currency="BTC", kind=None):
    params = {"currency": currency.upper(), "expired": "false"}
    if kind:
        params["kind"] = kind
    result = api_request("public/get_instruments", params)
    if result:
        print(f"\n📦 {currency.upper()} 交易品种 ({kind or '全部'}):")
        for inst in result:
            et = "永续" if inst.get("settlement_period") == "perpetual" else f"到期:{inst.get('expiration_timestamp','?')}"
            print(f"   {inst['instrument_name']:<30} 类型:{inst.get('kind','?'):<8} {et}")


def cmd_simulate(order_json):
    """模拟下单: {"symbol":"BTC-PERPETUAL","side":"buy","amount":10,"price":60000}
    不实际执行，仅计算保证金/费用/P&L"""
    import json as _json
    params = _json.loads(order_json) if isinstance(order_json, str) else order_json
    symbol = params.get("symbol") or params.get("instrument_name", "BTC-PERPETUAL")
    side = params.get("side", "buy")
    amount = float(params.get("amount", 10))
    price = params.get("price")
    
    # 获取当前行情
    ticker = api_request("public/ticker", {"instrument_name": symbol})
    if not ticker:
        print("❌ 无法获取行情")
        return
    
    mark_price = float(ticker.get("mark_price", 0))
    index_price = float(ticker.get("index_price", 0))
    bid_price = float(ticker.get("best_bid_price", 0) or 0)
    ask_price = float(ticker.get("best_ask_price", 0) or 0)
    
    exec_price = float(price) if price else (bid_price if side == "sell" else ask_price)
    if not exec_price or exec_price == 0:
        exec_price = mark_price
    
    # 判断产品类型
    sym_upper = symbol.upper()
    base_currency = "BTC"
    is_linear = "_USDC" in sym_upper
    is_perpetual = "PERPETUAL" in sym_upper
    is_option = sym_upper.endswith("-C") or sym_upper.endswith("-P")
    if "ETH" in sym_upper and "BTC" not in sym_upper:
        base_currency = "ETH"
    if "SOL" in sym_upper:
        base_currency = "SOL"
    
    if is_option:
        print(f"\n⚠️ 期权模拟需要执行价和到期日参数，请使用专用工具")
        return
    
    # ---- 反向合约 ----
    if not is_linear:
        csize = 10 if base_currency == "BTC" else 1
        notional = amount * csize  # USD名义价值
        if base_currency == "BTC":
            im_rate = (0.02 + (amount * csize / 100) * 0.005) if is_perpetual else (0.04 + (amount * csize / 100) * 0.005)
            mm_rate = (0.01 + (amount * csize / 100) * 0.005) if is_perpetual else (0.02 + (amount * csize / 100) * 0.005)
        else:
            im_rate = (0.02 + amount * 0.0004) if is_perpetual else (0.04 + amount * 0.0004)
            mm_rate = (0.01 + amount * 0.0004) if is_perpetual else (0.02 + amount * 0.0004)
        
        im_coin = amount * csize * im_rate / exec_price if exec_price else 0
        mm_coin = amount * csize * mm_rate / exec_price if exec_price else 0
        im_usd = im_coin * index_price
        mm_usd = mm_coin * index_price
        
        # 反向PnL: 名义USD * (1/entry - 1/exit)
        if side == "buy":
            pnl_up = notional * (1/exec_price - 1/(exec_price*1.1))
            pnl_down = notional * (1/exec_price - 1/(exec_price*0.9))
        else:
            pnl_up = notional * (1/(exec_price*0.9) - 1/exec_price)
            pnl_down = notional * (1/(exec_price*1.1) - 1/exec_price)
    else:  # ---- 线性合约 ----
        csize_map = {"BTC": 0.0001, "ETH": 0.001, "SOL": 0.1}
        csize = csize_map.get(base_currency, 0.0001)
        if "SOL" in sym_upper: csize = 0.1
        elif "ETH" in sym_upper: csize = 0.001
        
        base_amount = amount * csize
        notional = base_amount * index_price
        
        if base_currency == "BTC":
            im_rate = 0.02 + base_amount * 0.005
            mm_rate = 0.01 + base_amount * 0.005
        elif base_currency == "ETH":
            im_rate = 0.02 + base_amount * 0.0004
            mm_rate = 0.01 + base_amount * 0.0004
        else:
            im_rate = 0.04 + base_amount * 0.0005
            mm_rate = 0.02 + base_amount * 0.0005
        
        im_usd = notional * min(im_rate, 0.5)
        mm_usd = notional * min(mm_rate, 0.5)
        
        # 线性PnL: (exit-entry)*base_amount
        if side == "buy":
            pnl_up = (exec_price*1.1 - exec_price) * base_amount
            pnl_down = (exec_price*0.9 - exec_price) * base_amount
        else:
            pnl_up = (exec_price - exec_price*0.9) * base_amount
            pnl_down = (exec_price - exec_price*1.1) * base_amount
    
    # 费用
    maker_fee = notional * 0.0005
    taker_fee = notional * 0.0005
    leverage = notional / im_usd if im_usd > 0 else 0
    
    # 资金费率
    funding_info = ""
    if is_perpetual:
        cf = float(ticker.get('current_funding', 0)) * 100
        f8h = float(ticker.get('funding_8h', 0)) * 100
        daily = abs(f8h) * 3 / 100 * notional
        direction = "付" if f8h > 0 else "收"
        funding_info = f"\n   💸 资金费率:   当前{cf:.4f}% / 8h: {f8h:.4f}%\n   💸 每日资金成本: ${daily:.2f} (多{direction})"
    
    print(f"\n{'='*55}")
    print(f"  📋 模拟交易 — {symbol} ({'线性USDC' if is_linear else '反向'})")
    print(f"{'='*55}")
    print(f"  方向:        {'🟢 买入' if side == 'buy' else '🔴 卖出'}")
    print(f"  数量:        {amount} 张")
    print(f"  名义价值:    ${notional:,.2f}")
    print(f"  执行价格:    ${exec_price:,.2f}")
    print(f"  标记价:      ${mark_price:,.2f}")
    print(f"  指数价:      ${index_price:,.2f}")
    print(f"{'─'*55}")
    print(f"  💰 保证金")
    print(f"  初始保证金:  ${im_usd:,.2f} ({im_rate*100:.3f}%)")
    print(f"  维持保证金:  ${mm_usd:,.2f} ({mm_rate*100:.3f}%)")
    print(f"  杠杆:        {leverage:.1f}x")
    print(f"{'─'*55}")
    print(f"  📈 P&L场景 (标的±10%)")
    pnl_up_usd = pnl_up * index_price if not is_linear else pnl_up
    pnl_down_usd = pnl_down * index_price if not is_linear else pnl_down
    print(f"  🔺 +10% → {'+' if pnl_up_usd >= 0 else ''}${abs(pnl_up_usd):,.2f}")
    print(f"  🔻 -10% → {'+' if pnl_down_usd >= 0 else ''}${abs(pnl_down_usd):,.2f}")
    print(f"{'─'*55}")
    print(f"  💸 费用")
    print(f"  Maker (0.05%): ${maker_fee:.2f}")
    print(f"  Taker (0.05%): ${taker_fee:.2f}")
    print(f"{funding_info}")
    print(f"{'='*55}")
    print(f"  ✅ 纯模拟 — 未实际下单")
    print(f"{'='*55}")


def print_help():
    print(__doc__)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print_help()
        sys.exit(0)
    
    cmd = sys.argv[1]
    args = sys.argv[2:]
    
    commands = {
        "account": lambda: cmd_account(args[0] if args else "BTC"),
        "balance": cmd_balance,
        "positions": lambda: cmd_positions(args[0] if args else "BTC"),
        "orderbook": lambda: cmd_orderbook(args[0] if args else "BTC-PERPETUAL"),
        "ticker": lambda: cmd_ticker(args[0] if args else "BTC-PERPETUAL"),
        "place_order": lambda: cmd_place_order(args[0] if args else "{}"),
        "cancel": lambda: cmd_cancel(args[0] if args else ""),
        "cancel_all": cmd_cancel_all,
        "open_orders": lambda: cmd_open_orders(args[0] if len(args) > 0 else None),
        "funding": lambda: cmd_funding(args[0] if args else "BTC"),
        "index": lambda: cmd_index(args[0] if args else "BTC"),
        "instruments": lambda: cmd_instruments(args[0] if args else "BTC", args[1] if len(args) > 1 else None),
        "simulate": lambda: cmd_simulate(args[0] if args else '{"symbol":"BTC-PERPETUAL","side":"buy","amount":10}'),
    }
    
    handler = commands.get(cmd)
    if handler:
        handler()
    else:
        print(f"❌ 未知命令: {cmd}")
        print_help()
