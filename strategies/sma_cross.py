# 均线交叉策略
# 短期均线上穿长期均线 → 买入，下穿 → 卖出

import pandas as pd

from strategies.base import Strategy


class SmaCrossStrategy(Strategy):
    """
    简单均线交叉策略。

    - 短期 SMA 上穿长期 SMA → signal = 1（买入）
    - 短期 SMA 下穿长期 SMA → signal = -1（卖出）
    """

    def __init__(self, short_window: int = 10, long_window: int = 30):
        """
        Parameters
        ----------
        short_window : 短期均线窗口
        long_window  : 长期均线窗口
        """
        if short_window >= long_window:
            raise ValueError("short_window 必须小于 long_window")
        self.short_window = short_window
        self.long_window = long_window

    def generate_signals(self, data: pd.DataFrame) -> pd.DataFrame:
        df = data.copy()
        df["sma_short"] = df["close"].rolling(window=self.short_window, min_periods=self.short_window).mean()
        df["sma_long"] = df["close"].rolling(window=self.long_window, min_periods=self.long_window).mean()

        # 金叉（短上穿长）→ 1，死叉（短下穿长）→ -1，其余 → 0
        df["signal"] = 0
        df.loc[
            (df["sma_short"] > df["sma_long"]) &
            (df["sma_short"].shift(1) <= df["sma_long"].shift(1)),
            "signal",
        ] = 1
        df.loc[
            (df["sma_short"] < df["sma_long"]) &
            (df["sma_short"].shift(1) >= df["sma_long"].shift(1)),
            "signal",
        ] = -1

        return df
