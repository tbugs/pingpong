# 币安 Ping-Pong 挂单刷量系统

> 生产级加密货币量化交易系统，专为持有币安 **0 Maker 手续费** 优惠的用户设计。

---

## 项目介绍

本系统实现了完整的 **Ping-Pong 刷量策略**（高频 Maker 挂单），通过在买一 / 卖一反复挂单并等待成交，以 0 手续费成本积累交易量，同时赚取买卖价差。

系统同时提供完整的**回测框架**，支持多种量化策略（SMA、RSI、MACD、Ping-Pong）的历史数据回测与绩效对比，并自动生成可视化 HTML 报告。

---

## 系统架构

```
pingpong/
├── README.md                      # 项目说明文档（中文）
├── requirements.txt               # Python 依赖
├── config.py                      # 全局配置
├── main.py                        # 主入口（回测 + 实盘模式选择）
├── data/
│   ├── __init__.py
│   └── fetcher.py                 # 币安历史K线数据获取模块
├── engine/
│   ├── __init__.py
│   ├── backtest.py                # 回测引擎核心
│   └── broker.py                  # 模拟交易经纪人（下单、持仓、手续费）
├── strategies/
│   ├── __init__.py
│   ├── base.py                    # 策略基类
│   ├── ping_pong.py               # 【核心】实盘 Ping-Pong 刷量策略
│   ├── ping_pong_backtest.py      # Ping-Pong 回测版本
│   ├── sma_cross.py               # 均线交叉策略
│   ├── rsi_strategy.py            # RSI 策略
│   └── macd_strategy.py           # MACD 策略
├── risk/
│   ├── __init__.py
│   └── risk_manager.py            # 风控管理模块
├── analysis/
│   ├── __init__.py
│   └── performance.py             # 绩效分析模块
├── visualization/
│   ├── __init__.py
│   └── report.py                  # HTML 可视化报告生成
└── tests/
    ├── __init__.py
    ├── test_fetcher.py
    ├── test_broker.py
    ├── test_backtest.py
    ├── test_ping_pong.py
    └── test_risk_manager.py
```

---

## 安装步骤

```bash
# 克隆仓库
git clone https://github.com/tbugs/pingpong.git
cd pingpong

# 安装依赖
pip install -r requirements.txt
```

---

## 快速开始

### 回测模式

```bash
# 使用默认配置（BTCUSDT 1h 2024全年，Ping-Pong 策略）
python main.py backtest

# 指定交易对、周期和策略
python main.py backtest --symbol ETHUSDT --interval 4h --start 2024-01-01 --end 2024-06-30 --strategy sma

# 可用策略：ping_pong / sma / rsi / macd
```

### 实盘模式

```bash
# 1. 先在 config.py 中填写真实的 API_KEY 和 API_SECRET
# 2. 启动实盘策略
python main.py live
```

### 策略对比模式

```bash
python main.py compare --symbol BTCUSDT --interval 1h
```

---

## 策略说明

### Ping-Pong 策略（核心）

**原理：**

1. 读取实时 orderbook，获取买一价（best_bid）和卖一价（best_ask）
2. 在 best_bid 挂 `LIMIT_MAKER` 买单（保证 100% 为 Maker，不支付手续费）
3. 等待买单成交
4. 重新获取 orderbook，计算安全卖价 = `max(best_ask, 买入价)`（绝不亏卖）
5. 在安全卖价挂 `LIMIT_MAKER` 卖单
6. 等待卖出成交，记录每轮盈亏
7. 循环往复，积累交易量

**为什么能盈利：**

- 0 Maker 手续费 = 每笔买卖均无成本
- 买在 best_bid，卖在 best_ask，赚取最小价差
- 高频积累小利润 + 大交易量

**风险提示：**

- 单边行情时买单成交后价格下跌，可能导致卖单难以成交
- 已内置持仓超时自动止损（默认 120 秒）
- 已内置累计亏损紧急停止（默认 -50 USDT）

### 其他策略（回测）

| 策略 | 信号逻辑 |
|------|----------|
| SMA 交叉 | 短期均线上穿/下穿长期均线 |
| RSI | RSI 穿越超买/超卖线 |
| MACD | MACD 线穿越信号线 |
| Ping-Pong 回测 | 低波动率时交替买卖，高波动率时暂停 |

---

## 风控说明

`risk/risk_manager.py` 实现完整的风控检查，在每轮 Ping-Pong 交易前自动评估：

| 风控项 | 默认阈值 | 说明 |
|--------|----------|------|
| 日最大亏损 | 50 USDT | 超出后当日停止交易 |
| 最大价差 | 0.05% | 价差过大时跳过 |
| 最小盘口深度 | 1 USDT | 深度不足时跳过 |
| 最大连续亏损 | 5 次 | 触发 60 秒冷却 |
| 最大波动率 | 2% | 高波动时暂停 |

---

## 自定义策略指南

继承 `strategies/base.py` 中的 `Strategy` 抽象基类，实现 `generate_signals` 方法：

```python
from strategies.base import Strategy
import pandas as pd

class MyStrategy(Strategy):
    def generate_signals(self, data: pd.DataFrame) -> pd.DataFrame:
        df = data.copy()
        # 在 df 中添加 'signal' 列：1=买入，-1=卖出，0=持仓
        df["signal"] = 0
        # ... 你的策略逻辑 ...
        return df
```

然后在 `main.py` 中注册并使用即可。

---

## 绩效指标说明

回测完成后自动计算并打印以下指标：

- **收益率 / 年化收益率**
- **胜率 / 盈亏比**
- **最大回撤（金额 + 百分比）**
- **夏普比率 / Sortino 比率**（年化，加密货币用 365 天）
- **总手续费 / 最佳最差单笔**

同时在 `reports/` 目录生成包含图表的独立 HTML 报告。

---

## 运行测试

```bash
# 在项目根目录运行所有测试
python -m pytest tests/ -v

# 或使用 unittest
python -m unittest discover tests/
```

---

## 免责声明

> **本系统仅供学习和研究目的。加密货币交易存在极高风险，包括但不限于：价格剧烈波动、流动性风险、技术故障、API 限制等。使用本系统进行实盘交易所产生的任何损失，作者不承担任何责任。请在充分理解风险的前提下谨慎使用。**
