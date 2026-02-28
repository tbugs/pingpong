# MACD 策略
# MACD 线上穿信号线 → 买入，下穿 → 卖出

import pandas as pd

from strategies.base import Strategy


class MacdStrategy(Strategy):
    """
    MACD 金叉死叉策略。

    - MACD 线上穿信号线 → signal = 1（买入）
    - MACD 线下穿信号线 → signal = -1（卖出）
    """

    def __init__(
        self,
        fast: int = 12,
        slow: int = 26,
        signal_period: int = 9,
    ):
        self.fast = fast
        self.slow = slow
        self.signal_period = signal_period

    def generate_signals(self, data: pd.DataFrame) -> pd.DataFrame:
        df = data.copy()

        # 计算 MACD 线
        ema_fast = df["close"].ewm(span=self.fast, adjust=False).mean()
        ema_slow = df["close"].ewm(span=self.slow, adjust=False).mean()
        df["macd"] = ema_fast - ema_slow

        # 计算信号线（MACD 的 EMA）
        df["macd_signal"] = df["macd"].ewm(
            span=self.signal_period, adjust=False
        ).mean()

        # 计算柱状图
        df["macd_hist"] = df["macd"] - df["macd_signal"]

        df["signal"] = 0
        # MACD 上穿信号线 → 买入
        df.loc[
            (df["macd"] > df["macd_signal"]) &
            (df["macd"].shift(1) <= df["macd_signal"].shift(1)),
            "signal",
        ] = 1
        # MACD 下穿信号线 → 卖出
        df.loc[
            (df["macd"] < df["macd_signal"]) &
            (df["macd"].shift(1) >= df["macd_signal"].shift(1)),
            "signal",
        ] = -1

        return df
