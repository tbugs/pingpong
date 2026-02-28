# 主入口：回测模式 / 实盘模式 / 策略对比模式

import os
import sys
import logging
import argparse
import pandas as pd

import config
from data.fetcher import DataFetcher
from engine.backtest import BacktestEngine
from strategies.ping_pong_backtest import PingPongBacktestStrategy
from strategies.sma_cross import SmaCrossStrategy
from strategies.rsi_strategy import RsiStrategy
from strategies.macd_strategy import MacdStrategy

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


# ===================================================================== #
#  回测模式
# ===================================================================== #

def run_backtest(
    symbol: str = config.DEFAULT_SYMBOL,
    interval: str = config.DEFAULT_INTERVAL,
    start_date: str = config.DEFAULT_START_DATE,
    end_date: str = config.DEFAULT_END_DATE,
    strategy_name: str = "ping_pong",
) -> dict:
    """
    回测模式：获取历史数据 → 选择策略 → 运行回测 → 生成报告

    Parameters
    ----------
    symbol        : 交易对
    interval      : K 线周期
    start_date    : 起始日期
    end_date      : 结束日期
    strategy_name : 策略名称（ping_pong / sma / rsi / macd）

    Returns
    -------
    dict  绩效指标
    """
    print(f"\n[回测模式] {symbol} {interval} {start_date} ~ {end_date} | 策略: {strategy_name}")

    # 获取历史数据
    fetcher = DataFetcher(data_dir=config.DATA_DIR)
    data = fetcher.fetch_or_load(symbol, interval, start_date, end_date)

    if data.empty:
        print("无法获取历史数据，请检查网络连接或参数配置。")
        return {}

    print(f"历史数据加载完成：{len(data)} 条 K 线")

    # 选择策略
    strategy = _build_strategy(strategy_name)

    # 运行回测
    engine = BacktestEngine(
        strategy=strategy,
        initial_cash=config.INITIAL_CAPITAL,
        commission_rate=config.COMMISSION_RATE,
        slippage=config.SLIPPAGE,
        report_dir=config.REPORT_DIR,
    )
    metrics = engine.run(data, symbol=symbol)
    return metrics


def _build_strategy(name: str):
    """根据名称构建策略实例"""
    name = name.lower()
    if name in ("ping_pong", "pingpong"):
        return PingPongBacktestStrategy()
    elif name == "sma":
        return SmaCrossStrategy()
    elif name == "rsi":
        return RsiStrategy()
    elif name == "macd":
        return MacdStrategy()
    else:
        print(f"未知策略 '{name}'，使用 ping_pong 策略")
        return PingPongBacktestStrategy()


# ===================================================================== #
#  实盘模式
# ===================================================================== #

def run_live() -> None:
    """
    实盘模式：启动 Ping-Pong 策略。
    需在 config.py 中配置 API_KEY 和 API_SECRET。
    """
    from strategies.ping_pong import PingPongStrategy, PingPongConfig
    from risk.risk_manager import RiskManager, RiskLimits

    if config.API_KEY == "YOUR_API_KEY_HERE":
        print("请先在 config.py 中配置 API_KEY 和 API_SECRET！")
        sys.exit(1)

    print("\n[实盘模式] 启动 Ping-Pong 刷量策略")
    print("警告：实盘交易存在风险，请确认已配置好 API 权限和风控参数！")
    confirm = input("输入 'yes' 确认继续: ").strip().lower()
    if confirm != "yes":
        print("已取消")
        return

    pp_config = PingPongConfig(
        symbol=config.PING_PONG_SYMBOL,
        trade_quantity=config.PING_PONG_QUANTITY,
        price_offset_ticks=config.PING_PONG_PRICE_OFFSET_TICKS,
        order_timeout=config.PING_PONG_ORDER_TIMEOUT,
        max_rounds=config.PING_PONG_MAX_ROUNDS,
        cool_down=config.PING_PONG_COOL_DOWN,
        max_loss_per_round=config.PING_PONG_MAX_LOSS_PER_ROUND,
        tick_size=config.PING_PONG_TICK_SIZE,
        position_timeout=config.PING_PONG_POSITION_TIMEOUT,
        emergency_stop_loss=config.PING_PONG_EMERGENCY_STOP_LOSS,
    )

    risk_mgr = RiskManager(RiskLimits())
    strategy = PingPongStrategy(
        api_key=config.API_KEY,
        api_secret=config.API_SECRET,
        config=pp_config,
        risk_manager=risk_mgr,
    )
    strategy.run()


# ===================================================================== #
#  策略对比模式
# ===================================================================== #

def run_compare(
    symbol: str = config.DEFAULT_SYMBOL,
    interval: str = config.DEFAULT_INTERVAL,
    start_date: str = config.DEFAULT_START_DATE,
    end_date: str = config.DEFAULT_END_DATE,
) -> None:
    """策略对比模式：多策略回测对比"""
    print(f"\n[策略对比模式] {symbol} {interval} {start_date} ~ {end_date}")

    fetcher = DataFetcher(data_dir=config.DATA_DIR)
    data = fetcher.fetch_or_load(symbol, interval, start_date, end_date)

    if data.empty:
        print("无法获取历史数据")
        return

    strategies = {
        "ping_pong": PingPongBacktestStrategy(),
        "sma": SmaCrossStrategy(),
        "rsi": RsiStrategy(),
        "macd": MacdStrategy(),
    }

    results = []
    for name, strategy in strategies.items():
        print(f"\n正在回测策略: {name}")
        engine = BacktestEngine(
            strategy=strategy,
            initial_cash=config.INITIAL_CAPITAL,
            commission_rate=config.COMMISSION_RATE,
            slippage=config.SLIPPAGE,
            report_dir=config.REPORT_DIR,
        )
        metrics = engine.run(data.copy(), symbol=symbol)
        results.append({"策略": name, **{
            k: metrics.get(k, 0)
            for k in ["return_pct", "win_rate", "sharpe_ratio",
                      "max_drawdown_pct", "total_trades"]
        }})

    # 打印对比表
    df = pd.DataFrame(results).set_index("策略")
    df.columns = ["收益率%", "胜率%", "夏普", "最大回撤%", "交易次数"]
    print("\n\n" + "=" * 60)
    print("  策略对比结果")
    print("=" * 60)
    print(df.to_string(float_format=lambda x: f"{x:.4f}"))
    print("=" * 60)


# ===================================================================== #
#  命令行入口
# ===================================================================== #

def main() -> None:
    parser = argparse.ArgumentParser(
        description="币安 Ping-Pong 刷量系统",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument(
        "mode",
        nargs="?",
        default="backtest",
        choices=["backtest", "live", "compare"],
        help=(
            "运行模式:\n"
            "  backtest - 回测模式（默认）\n"
            "  live     - 实盘模式\n"
            "  compare  - 策略对比模式"
        ),
    )
    parser.add_argument("--symbol", default=config.DEFAULT_SYMBOL, help="交易对，如 BTCUSDT")
    parser.add_argument("--interval", default=config.DEFAULT_INTERVAL, help="K 线周期，如 1h")
    parser.add_argument("--start", default=config.DEFAULT_START_DATE, help="起始日期 YYYY-MM-DD")
    parser.add_argument("--end", default=config.DEFAULT_END_DATE, help="结束日期 YYYY-MM-DD")
    parser.add_argument(
        "--strategy",
        default="ping_pong",
        choices=["ping_pong", "sma", "rsi", "macd"],
        help="策略选择（仅回测模式）",
    )
    args = parser.parse_args()

    os.makedirs(config.REPORT_DIR, exist_ok=True)
    os.makedirs(config.DATA_DIR, exist_ok=True)

    if args.mode == "backtest":
        run_backtest(
            symbol=args.symbol,
            interval=args.interval,
            start_date=args.start,
            end_date=args.end,
            strategy_name=args.strategy,
        )
    elif args.mode == "live":
        run_live()
    elif args.mode == "compare":
        run_compare(
            symbol=args.symbol,
            interval=args.interval,
            start_date=args.start,
            end_date=args.end,
        )


if __name__ == "__main__":
    main()
