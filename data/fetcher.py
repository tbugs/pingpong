# 币安历史K线数据获取模块

import os
import time
import logging
import requests
import pandas as pd

logger = logging.getLogger(__name__)

# 币安 K 线接口
KLINES_URL = "https://api.binance.com/api/v3/klines"
# 单次请求最大条数
MAX_LIMIT = 1000
# 请求间隔（秒），避免触发频率限制
REQUEST_INTERVAL = 0.2


class DataFetcher:
    """从币安 REST API 获取历史 K 线数据"""

    def __init__(self, data_dir: str = "data/cache"):
        self.data_dir = data_dir
        os.makedirs(data_dir, exist_ok=True)

    # ------------------------------------------------------------------ #
    #  内部工具方法
    # ------------------------------------------------------------------ #

    def _fetch_klines_page(
        self,
        symbol: str,
        interval: str,
        start_ms: int,
        end_ms: int,
        limit: int = MAX_LIMIT,
        retries: int = 3,
    ) -> list:
        """请求单页 K 线数据，带重试机制"""
        params = {
            "symbol": symbol,
            "interval": interval,
            "startTime": start_ms,
            "endTime": end_ms,
            "limit": limit,
        }
        for attempt in range(retries):
            try:
                resp = requests.get(KLINES_URL, params=params, timeout=10)
                resp.raise_for_status()
                return resp.json()
            except requests.RequestException as exc:
                logger.warning("第 %d 次请求失败: %s", attempt + 1, exc)
                if attempt < retries - 1:
                    time.sleep(2 ** attempt)
        raise RuntimeError(f"获取 {symbol} {interval} K 线数据失败，已重试 {retries} 次")

    @staticmethod
    def _to_dataframe(raw: list) -> pd.DataFrame:
        """将原始列表转换为格式化 DataFrame"""
        if not raw:
            return pd.DataFrame()
        columns = [
            "open_time", "open", "high", "low", "close", "volume",
            "close_time", "quote_volume", "trades",
            "taker_buy_base", "taker_buy_quote", "ignore",
        ]
        df = pd.DataFrame(raw, columns=columns)
        # 转换数值类型
        numeric_cols = ["open", "high", "low", "close", "volume",
                        "quote_volume", "taker_buy_base", "taker_buy_quote"]
        df[numeric_cols] = df[numeric_cols].astype(float)
        df["trades"] = df["trades"].astype(int)
        # 时间戳转 datetime
        df["open_time"] = pd.to_datetime(df["open_time"], unit="ms")
        df["close_time"] = pd.to_datetime(df["close_time"], unit="ms")
        df = df.set_index("open_time")
        df = df[["open", "high", "low", "close", "volume",
                 "quote_volume", "trades"]]
        return df

    # ------------------------------------------------------------------ #
    #  公开接口
    # ------------------------------------------------------------------ #

    def fetch(
        self,
        symbol: str,
        interval: str,
        start_date: str,
        end_date: str,
    ) -> pd.DataFrame:
        """
        获取指定交易对和周期的完整历史 K 线数据。
        自动分页，处理币安单次 1000 条上限。

        Parameters
        ----------
        symbol      : 交易对，如 "BTCUSDT"
        interval    : K 线周期，如 "1h"
        start_date  : 起始日期字符串，如 "2024-01-01"
        end_date    : 结束日期字符串，如 "2024-12-31"

        Returns
        -------
        pd.DataFrame  索引为 open_time（UTC datetime），列为 OHLCV
        """
        start_ms = int(pd.Timestamp(start_date).timestamp() * 1000)
        end_ms = int(pd.Timestamp(end_date).replace(
            hour=23, minute=59, second=59).timestamp() * 1000)

        all_rows = []
        current_ms = start_ms

        while current_ms < end_ms:
            page = self._fetch_klines_page(symbol, interval, current_ms, end_ms)
            if not page:
                break
            all_rows.extend(page)
            # 下一页起点 = 最后一条 K 线的收盘时间 + 1ms
            current_ms = page[-1][6] + 1
            time.sleep(REQUEST_INTERVAL)
            if len(page) < MAX_LIMIT:
                break

        df = self._to_dataframe(all_rows)
        logger.info("获取 %s %s 数据共 %d 条", symbol, interval, len(df))
        return df

    def fetch_multiple(
        self,
        symbols: list,
        interval: str,
        start_date: str,
        end_date: str,
    ) -> dict:
        """批量获取多个交易对的 K 线数据，返回 {symbol: DataFrame} 字典"""
        result = {}
        for symbol in symbols:
            logger.info("正在获取 %s 数据...", symbol)
            result[symbol] = self.fetch(symbol, interval, start_date, end_date)
        return result

    # ------------------------------------------------------------------ #
    #  CSV 持久化
    # ------------------------------------------------------------------ #

    def save_csv(self, df: pd.DataFrame, symbol: str, interval: str) -> str:
        """将 DataFrame 保存为 CSV 文件，返回文件路径"""
        path = os.path.join(self.data_dir, f"{symbol}_{interval}.csv")
        df.to_csv(path)
        logger.info("数据已保存至 %s", path)
        return path

    def load_csv(self, symbol: str, interval: str) -> pd.DataFrame | None:
        """从 CSV 加载数据，文件不存在时返回 None"""
        path = os.path.join(self.data_dir, f"{symbol}_{interval}.csv")
        if not os.path.exists(path):
            return None
        df = pd.read_csv(path, index_col="open_time", parse_dates=True)
        logger.info("从缓存加载 %s %s 数据共 %d 条", symbol, interval, len(df))
        return df

    def fetch_or_load(
        self,
        symbol: str,
        interval: str,
        start_date: str,
        end_date: str,
    ) -> pd.DataFrame:
        """优先从本地缓存加载，缓存不存在时从 API 获取并保存"""
        df = self.load_csv(symbol, interval)
        if df is not None:
            return df
        df = self.fetch(symbol, interval, start_date, end_date)
        if not df.empty:
            self.save_csv(df, symbol, interval)
        return df
