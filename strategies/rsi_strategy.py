# RSI 策略
# RSI 从下方穿越超卖线 → 买入，从上方穿越超买线 → 卖出

import numpy as np
import pandas as pd

from strategies.base import Strategy


class RsiStrategy(Strategy):
    """
    RSI 超买超卖策略。
    使用 Wilder's 平滑方法计算 RSI。

    - RSI 从下方穿越 oversold → signal = 1（买入）
    - RSI 从上方穿越 overbought → signal = -1（卖出）
    """

    def __init__(
        self,
        period: int = 14,
        oversold: float = 30.0,
        overbought: float = 70.0,
    ):
        self.period = period
        self.oversold = oversold
        self.overbought = overbought

    @staticmethod
    def _wilder_rsi(series: pd.Series, period: int) -> pd.Series:
        """使用 Wilder's 平滑法计算 RSI"""
        delta = series.diff()
        gain = delta.clip(lower=0)
        loss = (-delta).clip(lower=0)

        # 初始化均值（前 period 个数据的简单平均）
        avg_gain = gain.ewm(
            com=period - 1,
            min_periods=period,
            adjust=False,
        ).mean()
        avg_loss = loss.ewm(
            com=period - 1,
            min_periods=period,
            adjust=False,
        ).mean()

        rs = avg_gain / avg_loss.replace(0, np.nan)
        rsi = 100 - (100 / (1 + rs))
        return rsi

    def generate_signals(self, data: pd.DataFrame) -> pd.DataFrame:
        df = data.copy()
        df["rsi"] = self._wilder_rsi(df["close"], self.period)

        df["signal"] = 0
        # RSI 从超卖区上穿 → 买入
        df.loc[
            (df["rsi"] > self.oversold) & (df["rsi"].shift(1) <= self.oversold),
            "signal",
        ] = 1
        # RSI 从超买区下穿 → 卖出
        df.loc[
            (df["rsi"] < self.overbought) & (df["rsi"].shift(1) >= self.overbought),
            "signal",
        ] = -1

        return df
