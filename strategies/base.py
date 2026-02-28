# 策略基类

from abc import ABC, abstractmethod
import pandas as pd


class Strategy(ABC):
    """
    策略抽象基类。
    子类只需实现 generate_signals 方法，
    在传入的 DataFrame 中添加 'signal' 列并返回。

    signal 值约定：
        1   → 买入信号
       -1   → 卖出信号
        0   → 无操作
    """

    @abstractmethod
    def generate_signals(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        根据历史行情数据生成交易信号。

        Parameters
        ----------
        data : pd.DataFrame
            OHLCV DataFrame，至少包含 open, high, low, close, volume 列

        Returns
        -------
        pd.DataFrame
            在原 DataFrame 基础上添加 'signal' 列（值为 -1 / 0 / 1）
        """
        raise NotImplementedError
