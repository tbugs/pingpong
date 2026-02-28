# 回测引擎单元测试

import unittest
import numpy as np
import pandas as pd

from engine.backtest import BacktestEngine
from strategies.base import Strategy
from strategies.sma_cross import SmaCrossStrategy
from strategies.rsi_strategy import RsiStrategy
from strategies.macd_strategy import MacdStrategy
from strategies.ping_pong_backtest import PingPongBacktestStrategy


def _make_data(n: int = 200, seed: int = 42) -> pd.DataFrame:
    """生成模拟 OHLCV 数据"""
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2024-01-01", periods=n, freq="1h")
    close = 40000 + np.cumsum(rng.normal(0, 100, n))
    close = np.maximum(close, 100)  # 避免负价格
    high = close + rng.uniform(10, 200, n)
    low = close - rng.uniform(10, 200, n)
    open_ = close + rng.normal(0, 50, n)
    volume = rng.uniform(0.5, 5.0, n)
    df = pd.DataFrame({
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "volume": volume,
    }, index=dates)
    return df


class _AlwaysBuyStrategy(Strategy):
    """测试用：始终产生买入信号（第一条 bar 买入，此后无操作）"""
    def generate_signals(self, data: pd.DataFrame) -> pd.DataFrame:
        df = data.copy()
        df["signal"] = 0
        df.iloc[0, df.columns.get_loc("signal")] = 1  # 第一条 bar 买入
        return df


class _BuySellAlternateStrategy(Strategy):
    """测试用：每隔 10 根 bar 交替产生买卖信号"""
    def generate_signals(self, data: pd.DataFrame) -> pd.DataFrame:
        df = data.copy()
        df["signal"] = 0
        signal = 1
        for i in range(0, len(df), 10):
            df.iloc[i, df.columns.get_loc("signal")] = signal
            signal = -signal
        return df


class TestBacktestEngine(unittest.TestCase):

    def _engine(self, strategy, commission=0.0):
        import tempfile
        tmpdir = tempfile.mkdtemp()
        return BacktestEngine(
            strategy=strategy,
            initial_cash=10000.0,
            commission_rate=commission,
            slippage=0.0,
            report_dir=tmpdir,
        )

    # ------------------------------------------------------------------ #
    #  基本流程测试
    # ------------------------------------------------------------------ #

    def test_run_returns_metrics_dict(self):
        """run() 应返回绩效指标字典"""
        engine = self._engine(_BuySellAlternateStrategy())
        metrics = engine.run(_make_data())
        self.assertIsInstance(metrics, dict)
        self.assertIn("total_trades", metrics)

    def test_metrics_keys_present(self):
        """绩效指标字典应包含所有必要键"""
        engine = self._engine(_BuySellAlternateStrategy())
        metrics = engine.run(_make_data())
        expected_keys = [
            "initial_capital", "final_equity", "total_return", "return_pct",
            "annual_return_pct", "total_trades", "winning_trades", "losing_trades",
            "win_rate", "profit_factor", "max_drawdown", "max_drawdown_pct",
            "sharpe_ratio", "sortino_ratio", "total_commission", "best_trade", "worst_trade",
        ]
        for key in expected_keys:
            self.assertIn(key, metrics, msg=f"缺少指标: {key}")

    def test_initial_capital_in_metrics(self):
        """initial_capital 应等于 Broker 初始资金"""
        engine = self._engine(_BuySellAlternateStrategy())
        metrics = engine.run(_make_data())
        self.assertEqual(metrics["initial_capital"], 10000.0)

    def test_force_close_at_end(self):
        """回测结束后应强制平仓，持仓应为 FLAT"""
        engine = self._engine(_AlwaysBuyStrategy())
        engine.run(_make_data())
        self.assertEqual(engine.broker.position.side, "FLAT")

    def test_equity_curve_length(self):
        """资金曲线长度应等于数据条数"""
        data = _make_data(100)
        engine = self._engine(_BuySellAlternateStrategy())
        engine.run(data)
        self.assertEqual(len(engine.broker.equity_curve), 100)

    # ------------------------------------------------------------------ #
    #  无信号场景
    # ------------------------------------------------------------------ #

    def test_no_signal_no_trades(self):
        """无信号时不应产生任何交易"""
        class _NoSignalStrategy(Strategy):
            def generate_signals(self, data):
                data["signal"] = 0
                return data

        engine = self._engine(_NoSignalStrategy())
        metrics = engine.run(_make_data())
        self.assertEqual(metrics["total_trades"], 0)

    # ------------------------------------------------------------------ #
    #  手续费测试
    # ------------------------------------------------------------------ #

    def test_commission_deducted(self):
        """有手续费时总手续费应 > 0"""
        engine = self._engine(_BuySellAlternateStrategy(), commission=0.001)
        metrics = engine.run(_make_data())
        self.assertGreater(metrics["total_commission"], 0.0)

    def test_zero_commission(self):
        """手续费率为 0 时，总手续费应为 0"""
        engine = self._engine(_BuySellAlternateStrategy(), commission=0.0)
        metrics = engine.run(_make_data())
        self.assertEqual(metrics["total_commission"], 0.0)

    # ------------------------------------------------------------------ #
    #  内置策略冒烟测试
    # ------------------------------------------------------------------ #

    def test_sma_cross_runs(self):
        """SMA 交叉策略应正常完成回测"""
        engine = self._engine(SmaCrossStrategy(short_window=5, long_window=20))
        metrics = engine.run(_make_data(200))
        self.assertIn("total_trades", metrics)

    def test_rsi_strategy_runs(self):
        """RSI 策略应正常完成回测"""
        engine = self._engine(RsiStrategy())
        metrics = engine.run(_make_data(200))
        self.assertIn("total_trades", metrics)

    def test_macd_strategy_runs(self):
        """MACD 策略应正常完成回测"""
        engine = self._engine(MacdStrategy())
        metrics = engine.run(_make_data(200))
        self.assertIn("total_trades", metrics)

    def test_ping_pong_backtest_runs(self):
        """Ping-Pong 回测策略应正常完成回测"""
        engine = self._engine(PingPongBacktestStrategy())
        metrics = engine.run(_make_data(200))
        self.assertIn("total_trades", metrics)

    # ------------------------------------------------------------------ #
    #  策略未添加 signal 列时应抛出异常
    # ------------------------------------------------------------------ #

    def test_missing_signal_column_raises(self):
        """策略未添加 signal 列时应抛出 ValueError"""
        class _BadStrategy(Strategy):
            def generate_signals(self, data):
                return data  # 故意不添加 signal 列

        engine = self._engine(_BadStrategy())
        with self.assertRaises(ValueError):
            engine.run(_make_data())


if __name__ == "__main__":
    unittest.main()
