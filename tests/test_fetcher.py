# 数据获取模块单元测试

import unittest
from unittest.mock import patch, MagicMock
import pandas as pd
import os
import tempfile

from data.fetcher import DataFetcher


# 模拟币安 API 返回的 K 线数据（2 条）
MOCK_KLINES = [
    [
        1704067200000, "42000.00", "42500.00", "41800.00", "42200.00",
        "100.5", 1704070799999, "4235000.00", 2500,
        "55.2", "2330000.00", "0",
    ],
    [
        1704070800000, "42200.00", "42800.00", "42100.00", "42600.00",
        "120.3", 1704074399999, "5124000.00", 3000,
        "66.1", "2800000.00", "0",
    ],
]


class TestDataFetcher(unittest.TestCase):

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.fetcher = DataFetcher(data_dir=self.tmpdir)

    # ------------------------------------------------------------------ #
    #  _to_dataframe 测试
    # ------------------------------------------------------------------ #

    def test_to_dataframe_columns(self):
        """转换后 DataFrame 应包含标准 OHLCV 列"""
        df = DataFetcher._to_dataframe(MOCK_KLINES)
        expected_cols = {"open", "high", "low", "close", "volume", "quote_volume", "trades"}
        self.assertEqual(set(df.columns), expected_cols)

    def test_to_dataframe_dtypes(self):
        """数值列应为 float，trades 列应为 int"""
        df = DataFetcher._to_dataframe(MOCK_KLINES)
        self.assertEqual(df["close"].dtype, float)
        self.assertEqual(df["trades"].dtype, int)

    def test_to_dataframe_empty(self):
        """空列表应返回空 DataFrame"""
        df = DataFetcher._to_dataframe([])
        self.assertTrue(df.empty)

    def test_to_dataframe_index_is_datetime(self):
        """索引应为 DatetimeIndex"""
        df = DataFetcher._to_dataframe(MOCK_KLINES)
        self.assertIsInstance(df.index, pd.DatetimeIndex)

    # ------------------------------------------------------------------ #
    #  CSV 持久化测试
    # ------------------------------------------------------------------ #

    def test_save_and_load_csv(self):
        """保存后加载，数据应一致"""
        df = DataFetcher._to_dataframe(MOCK_KLINES)
        path = self.fetcher.save_csv(df, "BTCUSDT", "1h")
        self.assertTrue(os.path.exists(path))

        loaded = self.fetcher.load_csv("BTCUSDT", "1h")
        self.assertIsNotNone(loaded)
        self.assertEqual(len(loaded), len(df))

    def test_load_csv_not_exist(self):
        """文件不存在时应返回 None"""
        result = self.fetcher.load_csv("ETHUSDT", "1d")
        self.assertIsNone(result)

    # ------------------------------------------------------------------ #
    #  fetch 测试（Mock HTTP）
    # ------------------------------------------------------------------ #

    @patch("data.fetcher.requests.get")
    def test_fetch_returns_dataframe(self, mock_get):
        """fetch 应返回非空 DataFrame"""
        mock_resp = MagicMock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.json.return_value = MOCK_KLINES
        mock_get.return_value = mock_resp

        df = self.fetcher.fetch("BTCUSDT", "1h", "2024-01-01", "2024-01-02")
        self.assertFalse(df.empty)
        self.assertIn("close", df.columns)

    @patch("data.fetcher.requests.get")
    def test_fetch_retry_on_failure(self, mock_get):
        """请求失败后应重试，最终抛出 RuntimeError"""
        import requests as req
        mock_get.side_effect = req.RequestException("网络错误")
        with self.assertRaises(RuntimeError):
            self.fetcher._fetch_klines_page("BTCUSDT", "1h", 0, 99999999999)

    # ------------------------------------------------------------------ #
    #  fetch_or_load 测试
    # ------------------------------------------------------------------ #

    def test_fetch_or_load_uses_cache(self):
        """有缓存时应直接从缓存加载，不发起 HTTP 请求"""
        df = DataFetcher._to_dataframe(MOCK_KLINES)
        self.fetcher.save_csv(df, "BTCUSDT", "1h")

        with patch.object(self.fetcher, "fetch") as mock_fetch:
            loaded = self.fetcher.fetch_or_load("BTCUSDT", "1h", "2024-01-01", "2024-01-02")
            mock_fetch.assert_not_called()
        self.assertFalse(loaded.empty)


if __name__ == "__main__":
    unittest.main()
