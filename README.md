# Trading Backtest 回测系统

NQ（纳指期货）& GC（黄金期货）策略回测项目。

## 项目结构

```
trading-backtest/
├── strategy1_trend_pullback/    # 策略1：趋势回调入场
│   ├── backtest.py              # 回测脚本
│   ├── *.csv                    # TradingView导出的数据（不上传）
│   └── backtest_report.html     # 生成的报告（不上传）
│
├── strategy2_breakout_retest/   # 策略2：突破回测入场
│   └── ...
│
├── strategy3_liquidity_sweep/   # 策略3：流动性猎取反转
│   └── ...
│
├── requirements.txt
└── README.md
```

## 使用方法

### 1. 安装依赖
```bash
pip install -r requirements.txt
```

### 2. 准备数据
- 在TradingView打开GC或NQ图表（推荐1H时间框架）
- 导出数据：图表右下角 → 导出图表数据 → 保存CSV
- 将CSV文件放到对应策略文件夹中

### 3. 运行回测
```bash
cd strategy1_trend_pullback
python backtest.py
```

如果没有CSV文件，脚本会自动从Yahoo Finance下载数据。

## 三种策略

| 策略 | 适用行情 | 核心逻辑 |
|------|---------|---------|
| 策略1：趋势回调 | 明确趋势 | EMA趋势 + 回调EMA50 + Pin Bar/吞没 |
| 策略2：突破回测 | 突破关键位 | BOS突破 + 回测角色转换位 + 确认 |
| 策略3：流动性猎取 | 有等高/等低点 | 扫损 + CHoCH确认 + 入场 |
