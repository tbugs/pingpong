# 回测引擎核心

import os
import logging
import pandas as pd

from engine.broker import Broker
from analysis.performance import PerformanceAnalyzer
from visualization.report import ReportGenerator

logger = logging.getLogger(__name__)


class BacktestEngine:
    """
    逐 K 线回放引擎。
    流程：加载数据 → 策略生成信号 → 逐 K 线执行交易 → 计算绩效 → 生成报告
    """

    def __init__(
        self,
        strategy,
        initial_cash: float = 10000.0,
        commission_rate: float = 0.0,
        slippage: float = 0.0001,
        report_dir: str = "reports",
    ):
        self.strategy = strategy
        self.broker = Broker(
            initial_cash=initial_cash,
            commission_rate=commission_rate,
            slippage=slippage,
        )
        self.report_dir = report_dir
        os.makedirs(report_dir, exist_ok=True)

    def run(self, data: pd.DataFrame, symbol: str = "BTCUSDT") -> dict:
        """
        执行回测。

        Parameters
        ----------
        data   : OHLCV DataFrame，索引为 open_time
        symbol : 交易对名称（用于报告标题）

        Returns
        -------
        dict  绩效指标字典
        """
        self.broker.reset()

        # 策略生成信号
        df = self.strategy.generate_signals(data.copy())

        if "signal" not in df.columns:
            raise ValueError("策略未在 DataFrame 中添加 'signal' 列")

        # 逐 K 线回放
        for timestamp, row in df.iterrows():
            price = float(row["close"])
            signal = int(row.get("signal", 0))

            # signal = 1 买入，signal = -1 卖出
            if signal == 1:
                self.broker.buy(timestamp, price)
            elif signal == -1:
                self.broker.sell(timestamp, price)

            # 记录资金曲线
            self.broker.record_equity(price)

        # 回测结束强制平仓
        last_price = float(df["close"].iloc[-1])
        last_ts = df.index[-1]
        if self.broker.position.side == "LONG":
            logger.info("回测结束，强制平仓 @ %.4f", last_price)
            self.broker.sell(last_ts, last_price)

        # 计算绩效
        analyzer = PerformanceAnalyzer(self.broker)
        metrics = analyzer.calculate(df)

        # 生成报告
        report_gen = ReportGenerator(self.broker, metrics)
        report_path = os.path.join(
            self.report_dir,
            f"{symbol}_{self.strategy.__class__.__name__}_report.html",
        )
        report_gen.generate(df, report_path, title=f"{symbol} 回测报告")

        # 打印结果摘要
        self._print_summary(metrics, report_path)

        return metrics

    @staticmethod
    def _print_summary(metrics: dict, report_path: str) -> None:
        """打印格式化回测结果摘要"""
        print("\n" + "=" * 55)
        print("  回测结果摘要")
        print("=" * 55)
        print(f"  初始资金:       {metrics.get('initial_capital', 0):>12,.2f} USDT")
        print(f"  最终资金:       {metrics.get('final_equity', 0):>12,.2f} USDT")
        print(f"  总收益:         {metrics.get('total_return', 0):>12,.2f} USDT")
        print(f"  收益率:         {metrics.get('return_pct', 0):>11,.2f}%")
        print(f"  年化收益率:     {metrics.get('annual_return_pct', 0):>11,.2f}%")
        print("-" * 55)
        print(f"  总交易次数:     {metrics.get('total_trades', 0):>12}")
        print(f"  盈利次数:       {metrics.get('winning_trades', 0):>12}")
        print(f"  亏损次数:       {metrics.get('losing_trades', 0):>12}")
        print(f"  胜率:           {metrics.get('win_rate', 0):>11,.2f}%")
        print(f"  盈亏比:         {metrics.get('profit_factor', 0):>12,.2f}")
        print("-" * 55)
        print(f"  最大回撤:       {metrics.get('max_drawdown', 0):>12,.2f} USDT")
        print(f"  最大回撤率:     {metrics.get('max_drawdown_pct', 0):>11,.2f}%")
        print(f"  夏普比率:       {metrics.get('sharpe_ratio', 0):>12,.4f}")
        print(f"  Sortino 比率:   {metrics.get('sortino_ratio', 0):>12,.4f}")
        print("-" * 55)
        print(f"  总手续费:       {metrics.get('total_commission', 0):>12,.4f} USDT")
        print(f"  最佳单笔:       {metrics.get('best_trade', 0):>12,.4f} USDT")
        print(f"  最差单笔:       {metrics.get('worst_trade', 0):>12,.4f} USDT")
        print("=" * 55)
        print(f"  报告已生成: {report_path}")
        print("=" * 55 + "\n")
