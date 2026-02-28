# Ping-Pong 回测版策略
# 通过波动率判断，低波动率时模拟刷量场景，高波动率时暂停。

import numpy as np
import pandas as pd

from strategies.base import Strategy


class PingPongBacktestStrategy(Strategy):
    """
    Ping-Pong 回测版本。

    逻辑：
    - 计算滚动波动率（收益率标准差）
    - 低波动率 + 无持仓 → 买入信号 (1)
    - 低波动率 + 有持仓 → 卖出信号 (-1)
    - 高波动率 → 如有持仓卖出，否则不操作

    通过这种方式模拟低波动期间的 Ping-Pong 刷量行为。
    """

    def __init__(
        self,
        volatility_window: int = 20,
        high_volatility_threshold: float = 0.02,
        commission_rate: float = 0.0,   # 模拟 0 Maker 手续费
    ):
        """
        Parameters
        ----------
        volatility_window          : 波动率计算窗口
        high_volatility_threshold  : 高波动率阈值（超过则暂停交易）
        commission_rate            : 手续费率（0 = 0 Maker 手续费）
        """
        self.volatility_window = volatility_window
        self.high_volatility_threshold = high_volatility_threshold
        self.commission_rate = commission_rate

    def generate_signals(self, data: pd.DataFrame) -> pd.DataFrame:
        """生成交易信号"""
        df = data.copy()

        # 计算对数收益率
        df["log_return"] = np.log(df["close"] / df["close"].shift(1))

        # 计算滚动波动率（标准差）
        df["volatility"] = df["log_return"].rolling(
            window=self.volatility_window, min_periods=self.volatility_window
        ).std()

        # 初始化信号列
        df["signal"] = 0

        # 用状态机逐行生成信号（买卖交替）
        in_position = False
        for i in range(len(df)):
            vol = df["volatility"].iloc[i]
            if pd.isna(vol):
                df.iloc[i, df.columns.get_loc("signal")] = 0
                continue

            high_vol = vol >= self.high_volatility_threshold

            if high_vol:
                # 高波动率：如有持仓则平仓
                if in_position:
                    df.iloc[i, df.columns.get_loc("signal")] = -1
                    in_position = False
                else:
                    df.iloc[i, df.columns.get_loc("signal")] = 0
            else:
                # 低波动率：交替买卖
                if not in_position:
                    df.iloc[i, df.columns.get_loc("signal")] = 1
                    in_position = True
                else:
                    df.iloc[i, df.columns.get_loc("signal")] = -1
                    in_position = False

        return df
