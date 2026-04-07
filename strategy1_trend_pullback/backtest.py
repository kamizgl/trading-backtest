"""
策略1回测：趋势回调入场（GC黄金期货）
数据来源：TradingView导出的CSV

使用方法：
1. 在TradingView打开GC图表（推荐1H时间框架）
2. 导出数据：点击图表右下角"导出图表数据" → 保存为CSV
3. 运行：python backtest_strategy1.py

如果没有TV数据，脚本会自动用yfinance下载GC数据
"""

import csv
import os
import sys
from datetime import datetime, timedelta
from dataclasses import dataclass, field
from typing import List, Optional


# ========== 数据结构 ==========

@dataclass
class Candle:
    time: str
    open: float
    high: float
    low: float
    close: float
    volume: float = 0

    @property
    def is_bullish(self):
        return self.close > self.open

    @property
    def is_bearish(self):
        return self.close < self.open

    @property
    def body(self):
        return abs(self.close - self.open)

    @property
    def upper_wick(self):
        return self.high - max(self.open, self.close)

    @property
    def lower_wick(self):
        return min(self.open, self.close) - self.low

    @property
    def full_range(self):
        return self.high - self.low


@dataclass
class Trade:
    entry_time: str
    direction: str
    entry_price: float
    stop_loss: float
    take_profit: float
    exit_time: str = ""
    exit_price: float = 0.0
    pnl: float = 0.0
    result: str = ""
    entry_reason: str = ""
    rr_ratio: float = 0.0


# ========== 数据加载 ==========

def load_tv_csv(filepath: str) -> List[Candle]:
    """加载TradingView导出的CSV"""
    candles = []
    with open(filepath, 'r', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        for row in reader:
            # TV的CSV列名可能有多种格式
            time_key = None
            for k in row:
                if 'time' in k.lower() or 'date' in k.lower():
                    time_key = k
                    break

            open_key = close_key = high_key = low_key = vol_key = None
            for k in row:
                kl = k.lower().strip()
                if kl == 'open': open_key = k
                elif kl == 'high': high_key = k
                elif kl == 'low': low_key = k
                elif kl == 'close': close_key = k
                elif 'volume' in kl: vol_key = k

            if not all([time_key, open_key, high_key, low_key, close_key]):
                continue

            try:
                candles.append(Candle(
                    time=row[time_key].strip(),
                    open=float(row[open_key]),
                    high=float(row[high_key]),
                    low=float(row[low_key]),
                    close=float(row[close_key]),
                    volume=float(row[vol_key]) if vol_key and row[vol_key] else 0
                ))
            except (ValueError, KeyError):
                continue

    return candles


def download_gc_data() -> List[Candle]:
    """用yfinance下载GC数据"""
    try:
        import yfinance as yf
    except ImportError:
        print("正在安装 yfinance...")
        os.system(f"{sys.executable} -m pip install yfinance -q")
        import yfinance as yf

    print("正在从Yahoo Finance下载GC（黄金期货）数据...")
    ticker = yf.Ticker("GC=F")
    df = ticker.history(period="6mo", interval="1h")

    if df.empty:
        # 如果1h数据不可用，尝试日线
        print("1H数据不可用，切换到日线数据...")
        df = ticker.history(period="2y", interval="1d")

    if df.empty:
        print("错误：无法获取数据")
        sys.exit(1)

    candles = []
    for idx, row in df.iterrows():
        candles.append(Candle(
            time=str(idx),
            open=float(row['Open']),
            high=float(row['High']),
            low=float(row['Low']),
            close=float(row['Close']),
            volume=float(row.get('Volume', 0))
        ))

    print(f"下载完成：{len(candles)} 根K线\n")
    return candles


# ========== 技术指标 ==========

def calc_ema(candles: List[Candle], period: int) -> List[Optional[float]]:
    """计算EMA"""
    ema = [None] * len(candles)
    if len(candles) < period:
        return ema

    # 初始SMA
    sma = sum(c.close for c in candles[:period]) / period
    ema[period - 1] = sma
    multiplier = 2 / (period + 1)

    for i in range(period, len(candles)):
        ema[i] = (candles[i].close - ema[i - 1]) * multiplier + ema[i - 1]

    return ema


def find_swing_lows(candles: List[Candle], lookback: int = 3) -> List[int]:
    """找摆动低点（左右各lookback根K线都比它高）"""
    swings = []
    for i in range(lookback, len(candles) - lookback):
        is_swing = True
        for j in range(1, lookback + 1):
            if candles[i - j].low <= candles[i].low or candles[i + j].low <= candles[i].low:
                is_swing = False
                break
        if is_swing:
            swings.append(i)
    return swings


def find_swing_highs(candles: List[Candle], lookback: int = 3) -> List[int]:
    """找摆动高点"""
    swings = []
    for i in range(lookback, len(candles) - lookback):
        is_swing = True
        for j in range(1, lookback + 1):
            if candles[i - j].high >= candles[i].high or candles[i + j].high >= candles[i].high:
                is_swing = False
                break
        if is_swing:
            swings.append(i)
    return swings


def calc_atr(candles: List[Candle], period: int = 14) -> List[Optional[float]]:
    """计算ATR"""
    atr = [None] * len(candles)
    if len(candles) < period + 1:
        return atr

    trs = []
    for i in range(1, len(candles)):
        tr = max(
            candles[i].high - candles[i].low,
            abs(candles[i].high - candles[i - 1].close),
            abs(candles[i].low - candles[i - 1].close)
        )
        trs.append(tr)

    # 初始ATR = 前period个TR的平均
    if len(trs) >= period:
        atr[period] = sum(trs[:period]) / period
        for i in range(period + 1, len(candles)):
            atr[i] = (atr[i - 1] * (period - 1) + trs[i - 1]) / period

    return atr


# ========== 入场信号检测 ==========

def is_bullish_pinbar(c: Candle, avg_range: float) -> bool:
    """看涨Pin Bar：长下影线 ≥ 实体2倍，实体在上半部分"""
    if c.full_range < avg_range * 0.5:
        return False
    return c.lower_wick >= c.body * 2 and c.body > 0 and c.upper_wick < c.body


def is_bearish_pinbar(c: Candle, avg_range: float) -> bool:
    """看跌Pin Bar"""
    if c.full_range < avg_range * 0.5:
        return False
    return c.upper_wick >= c.body * 2 and c.body > 0 and c.lower_wick < c.body


def is_bullish_engulfing(prev: Candle, curr: Candle, avg_range: float) -> bool:
    """看涨吞没"""
    if curr.full_range < avg_range * 0.5:
        return False
    return (prev.is_bearish and curr.is_bullish and
            curr.close > prev.open and curr.open <= prev.close and
            curr.body > prev.body)


def is_bearish_engulfing(prev: Candle, curr: Candle, avg_range: float) -> bool:
    """看跌吞没"""
    if curr.full_range < avg_range * 0.5:
        return False
    return (prev.is_bullish and curr.is_bearish and
            curr.close < prev.open and curr.open >= prev.close and
            curr.body > prev.body)


def is_pullback_to_ema(candle: Candle, ema50: float, ema200: float, atr: float) -> bool:
    """价格回调到EMA50附近（距离在1个ATR以内）"""
    if ema50 is None or atr is None:
        return False
    distance = abs(candle.low - ema50)
    return distance <= atr * 1.2 and candle.low <= ema50 * 1.005


def is_pullback_to_ema_short(candle: Candle, ema50: float, ema200: float, atr: float) -> bool:
    """做空回调到EMA50上方"""
    if ema50 is None or atr is None:
        return False
    distance = abs(candle.high - ema50)
    return distance <= atr * 1.2 and candle.high >= ema50 * 0.995


# ========== 回测引擎 ==========

def backtest(candles: List[Candle], rr_target: float = 2.0) -> List[Trade]:
    """
    策略1回测：趋势回调入场

    规则：
    - 趋势判断：EMA50 > EMA200 = 上升趋势，反之下降
    - 回调：价格回到EMA50附近
    - 入场信号：看涨/看跌Pin Bar 或 吞没形态
    - 止损：最近摆动低/高点外侧 + ATR*0.2缓冲
    - 止盈：1:2 风险回报比
    """
    if len(candles) < 210:
        print(f"数据不足：需要至少210根K线，当前{len(candles)}根")
        return []

    ema50 = calc_ema(candles, 50)
    ema200 = calc_ema(candles, 200)
    atr = calc_atr(candles, 14)
    swing_lows = find_swing_lows(candles, 3)
    swing_highs = find_swing_highs(candles, 3)

    # 平均K线范围（用于过滤太小的K线）
    ranges = [c.full_range for c in candles[-100:] if c.full_range > 0]
    avg_range = sum(ranges) / len(ranges) if ranges else 1

    trades: List[Trade] = []
    in_trade = False
    current_trade: Optional[Trade] = None

    for i in range(201, len(candles)):
        c = candles[i]
        prev = candles[i - 1]
        e50 = ema50[i]
        e200 = ema200[i]
        current_atr = atr[i]

        if e50 is None or e200 is None or current_atr is None:
            continue

        # 如果在交易中，检查止损/止盈
        if in_trade and current_trade:
            if current_trade.direction == "Long":
                if c.low <= current_trade.stop_loss:
                    current_trade.exit_time = c.time
                    current_trade.exit_price = current_trade.stop_loss
                    current_trade.pnl = current_trade.stop_loss - current_trade.entry_price
                    current_trade.result = "止损"
                    trades.append(current_trade)
                    in_trade = False
                    current_trade = None
                    continue
                elif c.high >= current_trade.take_profit:
                    current_trade.exit_time = c.time
                    current_trade.exit_price = current_trade.take_profit
                    current_trade.pnl = current_trade.take_profit - current_trade.entry_price
                    current_trade.result = "止盈"
                    trades.append(current_trade)
                    in_trade = False
                    current_trade = None
                    continue
            else:  # Short
                if c.high >= current_trade.stop_loss:
                    current_trade.exit_time = c.time
                    current_trade.exit_price = current_trade.stop_loss
                    current_trade.pnl = current_trade.entry_price - current_trade.stop_loss
                    current_trade.result = "止损"
                    trades.append(current_trade)
                    in_trade = False
                    current_trade = None
                    continue
                elif c.low <= current_trade.take_profit:
                    current_trade.exit_time = c.time
                    current_trade.exit_price = current_trade.take_profit
                    current_trade.pnl = current_trade.entry_price - current_trade.take_profit
                    current_trade.result = "止盈"
                    trades.append(current_trade)
                    in_trade = False
                    current_trade = None
                    continue
            continue

        # ===== 寻找入场信号 =====

        # 上升趋势：EMA50 > EMA200
        if e50 > e200:
            # 检查是否回调到EMA50
            if is_pullback_to_ema(c, e50, e200, current_atr):
                signal = None
                reason = ""

                if is_bullish_pinbar(c, avg_range):
                    signal = "Long"
                    reason = "上升趋势 + 回调EMA50 + 看涨Pin Bar"
                elif is_bullish_engulfing(prev, c, avg_range):
                    signal = "Long"
                    reason = "上升趋势 + 回调EMA50 + 看涨吞没"

                if signal:
                    # 找最近的摆动低点作为止损
                    recent_swing_lows = [s for s in swing_lows if s < i and s > i - 30]
                    if recent_swing_lows:
                        sl_idx = recent_swing_lows[-1]
                        sl = candles[sl_idx].low - current_atr * 0.2
                    else:
                        sl = c.low - current_atr * 1.5

                    entry = c.close
                    risk = entry - sl
                    if risk <= 0 or risk < current_atr * 0.3:
                        continue

                    tp = entry + risk * rr_target

                    current_trade = Trade(
                        entry_time=c.time, direction="Long",
                        entry_price=entry, stop_loss=sl, take_profit=tp,
                        entry_reason=reason, rr_ratio=rr_target
                    )
                    in_trade = True

        # 下降趋势：EMA50 < EMA200
        elif e50 < e200:
            if is_pullback_to_ema_short(c, e50, e200, current_atr):
                signal = None
                reason = ""

                if is_bearish_pinbar(c, avg_range):
                    signal = "Short"
                    reason = "下降趋势 + 回调EMA50 + 看跌Pin Bar"
                elif is_bearish_engulfing(prev, c, avg_range):
                    signal = "Short"
                    reason = "下降趋势 + 回调EMA50 + 看跌吞没"

                if signal:
                    recent_swing_highs = [s for s in swing_highs if s < i and s > i - 30]
                    if recent_swing_highs:
                        sh_idx = recent_swing_highs[-1]
                        sl = candles[sh_idx].high + current_atr * 0.2
                    else:
                        sl = c.high + current_atr * 1.5

                    entry = c.close
                    risk = sl - entry
                    if risk <= 0 or risk < current_atr * 0.3:
                        continue

                    tp = entry - risk * rr_target

                    current_trade = Trade(
                        entry_time=c.time, direction="Short",
                        entry_price=entry, stop_loss=sl, take_profit=tp,
                        entry_reason=reason, rr_ratio=rr_target
                    )
                    in_trade = True

    return trades


# ========== 报告生成 ==========

def generate_report(trades: List[Trade], candles: List[Candle]):
    """生成回测报告"""
    print("=" * 70)
    print("   策略1回测报告：趋势回调入场（GC黄金期货）")
    print("=" * 70)
    print(f"\n数据范围：{candles[0].time[:10]} ~ {candles[-1].time[:10]}")
    print(f"K线总数：{len(candles)} 根")
    print()

    if not trades:
        print("没有产生任何交易信号。")
        print("可能原因：数据量不够、时间段内没有明确趋势、或信号条件较严格")
        return

    # 基本统计
    total = len(trades)
    wins = [t for t in trades if t.pnl > 0]
    losses = [t for t in trades if t.pnl <= 0]
    win_rate = len(wins) / total * 100

    total_pnl = sum(t.pnl for t in trades)
    avg_win = sum(t.pnl for t in wins) / len(wins) if wins else 0
    avg_loss = sum(t.pnl for t in losses) / len(losses) if losses else 0
    avg_rr_actual = abs(avg_win / avg_loss) if avg_loss != 0 else 0

    # 最大连续亏损
    max_consec_loss = 0
    curr_consec = 0
    for t in trades:
        if t.pnl <= 0:
            curr_consec += 1
            max_consec_loss = max(max_consec_loss, curr_consec)
        else:
            curr_consec = 0

    # 最大回撤
    cumulative = 0
    peak = 0
    max_drawdown = 0
    for t in trades:
        cumulative += t.pnl
        peak = max(peak, cumulative)
        drawdown = peak - cumulative
        max_drawdown = max(max_drawdown, drawdown)

    # 多空分布
    longs = [t for t in trades if t.direction == "Long"]
    shorts = [t for t in trades if t.direction == "Short"]
    long_wins = [t for t in longs if t.pnl > 0]
    short_wins = [t for t in shorts if t.pnl > 0]

    print("─" * 50)
    print("  📊 总体统计")
    print("─" * 50)
    print(f"  总交易数：{total} 笔")
    print(f"  盈利：{len(wins)} 笔 | 亏损：{len(losses)} 笔")
    print(f"  胜率：{win_rate:.1f}%")
    print(f"  总盈亏：{total_pnl:+.2f} 点")
    print(f"  平均盈利：{avg_win:+.2f} 点")
    print(f"  平均亏损：{avg_loss:+.2f} 点")
    print(f"  实际盈亏比：1:{avg_rr_actual:.2f}")
    print(f"  最大连续亏损：{max_consec_loss} 笔")
    print(f"  最大回撤：{max_drawdown:.2f} 点")

    print()
    print("─" * 50)
    print("  📈 多空分布")
    print("─" * 50)
    print(f"  做多：{len(longs)} 笔，胜率 {len(long_wins)/len(longs)*100:.1f}%" if longs else "  做多：0 笔")
    print(f"  做空：{len(shorts)} 笔，胜率 {len(short_wins)/len(shorts)*100:.1f}%" if shorts else "  做空：0 笔")

    # 入场理由统计
    reason_stats = {}
    for t in trades:
        r = t.entry_reason
        if r not in reason_stats:
            reason_stats[r] = {"wins": 0, "total": 0, "pnl": 0}
        reason_stats[r]["total"] += 1
        reason_stats[r]["pnl"] += t.pnl
        if t.pnl > 0:
            reason_stats[r]["wins"] += 1

    print()
    print("─" * 50)
    print("  🎯 入场理由统计")
    print("─" * 50)
    for reason, s in reason_stats.items():
        wr = s["wins"] / s["total"] * 100
        print(f"  {reason}")
        print(f"    交易数：{s['total']} | 胜率：{wr:.0f}% | 总盈亏：{s['pnl']:+.2f}点")

    # 权益曲线（文字版）
    print()
    print("─" * 50)
    print("  📈 权益曲线")
    print("─" * 50)
    cumulative = 0
    max_cum = 0
    for i, t in enumerate(trades):
        cumulative += t.pnl
        max_cum = max(max_cum, abs(cumulative))

    scale = 40
    cumulative = 0
    for i, t in enumerate(trades):
        cumulative += t.pnl
        if max_cum > 0:
            bar_len = int(abs(cumulative) / max_cum * scale)
        else:
            bar_len = 0
        if cumulative >= 0:
            bar = " " * scale + "│" + "█" * bar_len
        else:
            bar = " " * (scale - bar_len) + "█" * bar_len + "│"
        result_mark = "✓" if t.pnl > 0 else "✗"
        print(f"  {i+1:3d} {result_mark} {bar} {cumulative:+.1f}")

    # 每笔交易详情
    print()
    print("─" * 50)
    print("  📝 交易明细")
    print("─" * 50)
    print(f"  {'#':>3} {'方向':>4} {'入场价':>10} {'止损':>10} {'止盈':>10} {'盈亏':>10} {'结果':>4}")
    print(f"  {'─'*3} {'─'*4} {'─'*10} {'─'*10} {'─'*10} {'─'*10} {'─'*4}")
    for i, t in enumerate(trades):
        dir_str = "多" if t.direction == "Long" else "空"
        pnl_str = f"{t.pnl:+.2f}"
        print(f"  {i+1:3d} {dir_str:>4} {t.entry_price:10.2f} {t.stop_loss:10.2f} {t.take_profit:10.2f} {pnl_str:>10} {t.result:>4}")

    # 结论
    print()
    print("=" * 70)
    print("  💡 结论")
    print("=" * 70)
    if win_rate >= 40 and avg_rr_actual >= 1.5:
        print("  ✅ 策略可行！胜率和盈亏比组合能产生正期望值")
    elif win_rate >= 40:
        print("  ⚠️ 胜率还行，但盈亏比需要优化（目标1:2以上）")
    elif avg_rr_actual >= 1.5:
        print("  ⚠️ 盈亏比不错，但胜率偏低（可以放宽入场条件）")
    else:
        print("  ❌ 需要优化：胜率和盈亏比都不够理想")

    print(f"\n  理论期望值 = 胜率×平均盈利 + (1-胜率)×平均亏损")
    ev = (win_rate/100) * avg_win + (1 - win_rate/100) * avg_loss
    print(f"             = {win_rate:.0f}%×{avg_win:.1f} + {100-win_rate:.0f}%×{avg_loss:.1f}")
    print(f"             = {ev:+.2f} 点/笔")
    if ev > 0:
        print(f"  → 每笔交易期望赚 {ev:.2f} 点 ✅")
    else:
        print(f"  → 每笔交易期望亏 {abs(ev):.2f} 点 ❌ 需要调整参数")

    print()
    print("  建议优化方向：")
    print("  1. 调整RR目标（当前1:2，可试1:2.5或1:3）")
    print("  2. 增加过滤条件（如只在欧盘/美盘交易）")
    print("  3. 加入供需区/订单块作为回调区域（替代EMA）")
    print("  4. 用更多数据回测验证稳定性")
    print("=" * 70)


# ========== 生成HTML报告 ==========

def generate_html_report(trades: List[Trade], candles: List[Candle]):
    """生成HTML可视化报告"""
    if not trades:
        return

    total = len(trades)
    wins = [t for t in trades if t.pnl > 0]
    losses = [t for t in trades if t.pnl <= 0]
    win_rate = len(wins) / total * 100
    total_pnl = sum(t.pnl for t in trades)
    avg_win = sum(t.pnl for t in wins) / len(wins) if wins else 0
    avg_loss = sum(t.pnl for t in losses) / len(losses) if losses else 0
    avg_rr = abs(avg_win / avg_loss) if avg_loss != 0 else 0

    # 权益曲线数据
    eq_points = []
    cum = 0
    for t in trades:
        cum += t.pnl
        eq_points.append(cum)

    min_eq = min(0, min(eq_points))
    max_eq = max(0, max(eq_points))
    eq_range = max_eq - min_eq if max_eq != min_eq else 1

    w, h = 760, 200
    pad = 40
    svg_points = []
    for i, val in enumerate(eq_points):
        x = pad + (i / (len(eq_points) - 1)) * (w - 2 * pad) if len(eq_points) > 1 else pad
        y = pad + (1 - (val - min_eq) / eq_range) * (h - 2 * pad)
        svg_points.append(f"{x:.1f},{y:.1f}")

    zero_y = pad + (1 - (0 - min_eq) / eq_range) * (h - 2 * pad)
    polyline = " ".join(svg_points)
    dots = "\n".join(
        f'<circle cx="{svg_points[i].split(",")[0]}" cy="{svg_points[i].split(",")[1]}" r="4" fill="{("#00d97e" if eq_points[i]>=0 else "#e74c3c")}"/>'
        for i in range(len(eq_points))
    )

    # 交易行
    trade_rows = ""
    for i, t in enumerate(trades):
        dir_class = "profit" if t.direction == "Long" else "loss"
        dir_text = "做多" if t.direction == "Long" else "做空"
        pnl_class = "profit" if t.pnl > 0 else "loss"
        trade_rows += f"""<tr>
            <td>{i+1}</td><td class="{dir_class}">{dir_text}</td>
            <td>{t.entry_price:.2f}</td><td>{t.stop_loss:.2f}</td><td>{t.take_profit:.2f}</td>
            <td class="{pnl_class}" style="font-weight:bold">{t.pnl:+.2f}</td>
            <td>{t.result}</td><td style="font-size:11px;color:#888">{t.entry_reason}</td></tr>"""

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>回测报告 — 策略1：趋势回调入场（GC）</title>
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{background:#1a1a2e;color:#eee;font-family:'Microsoft YaHei',sans-serif;padding:30px}}
h1{{text-align:center;color:#ffd740;margin-bottom:8px;font-size:24px}}
.sub{{text-align:center;color:#888;font-size:13px;margin-bottom:30px}}
.stats{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:14px;margin-bottom:24px}}
.stat{{background:#16213e;border-radius:10px;padding:18px;text-align:center}}
.stat-val{{font-size:24px;font-weight:bold;margin-bottom:4px}}
.stat-lbl{{font-size:11px;color:#888}}
.profit{{color:#00d97e}} .loss{{color:#e74c3c}} .neutral{{color:#4fc3f7}}
.card{{background:#16213e;border-radius:12px;padding:24px;margin-bottom:24px}}
.card-title{{font-size:16px;color:#ffd740;margin-bottom:14px;padding-bottom:8px;border-bottom:1px solid #333}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th{{color:#888;font-weight:normal;text-align:left;padding:8px;border-bottom:1px solid #333}}
td{{padding:8px;border-bottom:1px solid #222}}
tr:hover td{{background:#0f3460}}
</style></head><body>
<h1>回测报告 — 策略1：趋势回调入场</h1>
<p class="sub">GC黄金期货 | {candles[0].time[:10]} ~ {candles[-1].time[:10]} | {len(candles)}根K线</p>
<div class="stats">
<div class="stat"><div class="stat-val neutral">{total}</div><div class="stat-lbl">总交易数</div></div>
<div class="stat"><div class="stat-val {"profit" if win_rate>=50 else "loss"}">{win_rate:.1f}%</div><div class="stat-lbl">胜率</div></div>
<div class="stat"><div class="stat-val {"profit" if total_pnl>=0 else "loss"}">{total_pnl:+.2f}</div><div class="stat-lbl">总盈亏（点）</div></div>
<div class="stat"><div class="stat-val" style="color:#ffd740">1:{avg_rr:.2f}</div><div class="stat-lbl">实际盈亏比</div></div>
<div class="stat"><div class="stat-val profit">{len(wins)}</div><div class="stat-lbl">盈利笔数</div></div>
<div class="stat"><div class="stat-val loss">{len(losses)}</div><div class="stat-lbl">亏损笔数</div></div>
<div class="stat"><div class="stat-val profit">{avg_win:+.2f}</div><div class="stat-lbl">平均盈利</div></div>
<div class="stat"><div class="stat-val loss">{avg_loss:+.2f}</div><div class="stat-lbl">平均亏损</div></div>
</div>
<div class="card"><div class="card-title">权益曲线</div>
<svg viewBox="0 0 {w} {h}" style="width:100%;height:auto">
<line x1="{pad}" y1="{zero_y:.1f}" x2="{w-pad}" y2="{zero_y:.1f}" stroke="#333" stroke-width="1" stroke-dasharray="4,3"/>
<text x="{pad-5}" y="{zero_y+4:.1f}" fill="#555" font-size="10" text-anchor="end">0</text>
<text x="{pad-5}" y="{pad+4}" fill="#555" font-size="10" text-anchor="end">{max_eq:.0f}</text>
<polyline points="{polyline}" fill="none" stroke="{"#00d97e" if eq_points[-1]>=0 else "#e74c3c"}" stroke-width="2.5" stroke-linejoin="round"/>
{dots}
</svg></div>
<div class="card"><div class="card-title">交易明细</div>
<div style="overflow-x:auto"><table>
<thead><tr><th>#</th><th>方向</th><th>入场价</th><th>止损</th><th>止盈</th><th>盈亏</th><th>结果</th><th>入场理由</th></tr></thead>
<tbody>{trade_rows}</tbody></table></div></div>
</body></html>"""

    report_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backtest_report.html")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"\n📄 HTML报告已生成：{report_path}")
    print("   用浏览器打开查看可视化报告")


# ========== 主程序 ==========

def main():
    print()
    print("╔══════════════════════════════════════════════════╗")
    print("║   策略1回测：趋势回调入场（GC黄金期货）           ║")
    print("╚══════════════════════════════════════════════════╝")
    print()

    # 查找CSV文件
    script_dir = os.path.dirname(os.path.abspath(__file__))
    csv_files = [f for f in os.listdir(script_dir) if f.endswith('.csv')]

    candles = []

    if csv_files:
        print(f"找到CSV文件：{csv_files}")
        print(f"使用：{csv_files[0]}")
        candles = load_tv_csv(os.path.join(script_dir, csv_files[0]))
        print(f"加载完成：{len(candles)} 根K线\n")
    else:
        print("未找到CSV文件，将自动下载GC数据...")
        print("（你也可以从TradingView导出CSV放到同一目录）\n")
        candles = download_gc_data()

    if len(candles) < 210:
        print(f"错误：数据不足，需要至少210根K线（当前{len(candles)}根）")
        print("建议：在TradingView中使用更长的时间范围导出数据")
        return

    # 运行回测
    print("正在运行回测...")
    print(f"策略规则：EMA50/200趋势 + 回调EMA50 + Pin Bar/吞没 + R:R=1:2\n")

    trades = backtest(candles, rr_target=2.0)

    # 生成报告
    generate_report(trades, candles)
    generate_html_report(trades, candles)


if __name__ == "__main__":
    main()
