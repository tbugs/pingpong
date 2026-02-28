# Ping-Pong 实盘策略单元测试（Mock API）

import unittest
from unittest.mock import patch, MagicMock, call
import time

from strategies.ping_pong import PingPongStrategy, PingPongConfig
from risk.risk_manager import RiskManager, RiskLimits


def _make_strategy(config=None, risk_manager=None) -> PingPongStrategy:
    return PingPongStrategy(
        api_key="test_key",
        api_secret="test_secret",
        config=config or PingPongConfig(max_rounds=2, cool_down=0),
        risk_manager=risk_manager,
    )


class TestPingPongSign(unittest.TestCase):
    """测试 HMAC 签名"""

    def test_sign_returns_hex_string(self):
        strategy = _make_strategy()
        sig = strategy._sign({"symbol": "BTCUSDT", "timestamp": 1234567890})
        self.assertIsInstance(sig, str)
        self.assertEqual(len(sig), 64)  # SHA-256 输出 64 位十六进制

    def test_sign_deterministic(self):
        """相同参数应生成相同签名"""
        strategy = _make_strategy()
        params = {"symbol": "BTCUSDT", "timestamp": 9999}
        sig1 = strategy._sign(params)
        sig2 = strategy._sign(params)
        self.assertEqual(sig1, sig2)


class TestPingPongOrderbook(unittest.TestCase):
    """测试 orderbook 解析"""

    def test_get_orderbook_parses_correctly(self):
        strategy = _make_strategy()
        mock_resp = {
            "bids": [["42000.00", "0.5"]],
            "asks": [["42001.00", "0.3"]],
        }
        with patch.object(strategy, "_request", return_value=mock_resp):
            ob = strategy._get_orderbook()
        self.assertAlmostEqual(ob["best_bid"], 42000.0)
        self.assertAlmostEqual(ob["best_ask"], 42001.0)
        self.assertAlmostEqual(ob["bid_qty"], 0.5)
        self.assertAlmostEqual(ob["ask_qty"], 0.3)

    def test_get_orderbook_raises_on_empty(self):
        strategy = _make_strategy()
        with patch.object(strategy, "_request", return_value={}):
            with self.assertRaises(RuntimeError):
                strategy._get_orderbook()


class TestPingPongOrders(unittest.TestCase):
    """测试下单、取消、查询"""

    def test_place_maker_order_returns_order_id(self):
        strategy = _make_strategy()
        mock_resp = {"orderId": 12345, "status": "NEW"}
        with patch.object(strategy, "_request", return_value=mock_resp):
            order_id = strategy._place_maker_order("BUY", 42000.0, 0.001)
        self.assertEqual(order_id, 12345)

    def test_place_maker_order_returns_none_on_failure(self):
        strategy = _make_strategy()
        with patch.object(strategy, "_request", return_value={}):
            order_id = strategy._place_maker_order("BUY", 42000.0, 0.001)
        self.assertIsNone(order_id)

    def test_cancel_order_returns_true_on_success(self):
        strategy = _make_strategy()
        with patch.object(strategy, "_request", return_value={"status": "CANCELED"}):
            result = strategy._cancel_order(12345)
        self.assertTrue(result)

    def test_cancel_order_returns_false_on_failure(self):
        strategy = _make_strategy()
        with patch.object(strategy, "_request", return_value={"status": "NEW"}):
            result = strategy._cancel_order(12345)
        self.assertFalse(result)

    def test_query_order_returns_dict(self):
        strategy = _make_strategy()
        expected = {"orderId": 111, "status": "FILLED", "price": "42000.00"}
        with patch.object(strategy, "_request", return_value=expected):
            result = strategy._query_order(111)
        self.assertEqual(result["status"], "FILLED")


class TestWaitForFill(unittest.TestCase):
    """测试等待成交逻辑"""

    def test_wait_returns_order_when_filled(self):
        strategy = _make_strategy(
            config=PingPongConfig(order_timeout=5, cool_down=0)
        )
        filled_order = {"orderId": 1, "status": "FILLED", "price": "42000.00"}
        with patch.object(strategy, "_query_order", return_value=filled_order):
            result = strategy._wait_for_fill(1)
        self.assertEqual(result["status"], "FILLED")

    def test_wait_returns_none_on_canceled(self):
        strategy = _make_strategy(
            config=PingPongConfig(order_timeout=5, cool_down=0)
        )
        canceled_order = {"orderId": 2, "status": "CANCELED"}
        with patch.object(strategy, "_query_order", return_value=canceled_order):
            result = strategy._wait_for_fill(2)
        self.assertIsNone(result)

    def test_wait_cancels_on_timeout(self):
        """超时时应调用 _cancel_order"""
        config = PingPongConfig(order_timeout=1, cool_down=0)
        strategy = _make_strategy(config=config)

        # 始终返回 NEW（未成交）
        with patch.object(strategy, "_query_order",
                          return_value={"status": "NEW"}), \
             patch.object(strategy, "_cancel_order") as mock_cancel, \
             patch("time.sleep"):
            result = strategy._wait_for_fill(99)

        mock_cancel.assert_called_with(99)
        self.assertIsNone(result)


class TestPingPongRiskIntegration(unittest.TestCase):
    """测试风控集成：风控拒绝时不应下单"""

    def test_risk_manager_blocks_trading(self):
        """风控拒绝交易时，本轮应跳过，不调用 _place_maker_order"""
        risk_mgr = RiskManager(RiskLimits(max_spread_pct=0.0))  # 严格限制
        config = PingPongConfig(max_rounds=1, cool_down=0)
        strategy = _make_strategy(config=config, risk_manager=risk_mgr)

        ob = {
            "best_bid": 42000.0,
            "best_ask": 42100.0,  # 价差 > 0，超出限制
            "bid_qty": 1.0,
            "ask_qty": 1.0,
        }

        with patch.object(strategy, "_get_orderbook", return_value=ob), \
             patch.object(strategy, "_get_recent_volatility", return_value=0.001), \
             patch.object(strategy, "_place_maker_order") as mock_place, \
             patch("time.sleep"):
            strategy.run()

        mock_place.assert_not_called()


class TestEmergencyStopLoss(unittest.TestCase):
    """测试紧急止损"""

    def test_emergency_stop_triggers(self):
        """累计亏损达到阈值时策略应立即停止"""
        config = PingPongConfig(
            max_rounds=100,
            emergency_stop_loss=-10.0,
            cool_down=0,
        )
        strategy = _make_strategy(config=config)
        strategy.total_pnl = -15.0  # 已超过阈值

        with patch.object(strategy, "_get_orderbook") as mock_ob, \
             patch("time.sleep"):
            strategy.run()

        # 不应调用 _get_orderbook（因为在首次循环前就应停止）
        mock_ob.assert_not_called()


if __name__ == "__main__":
    unittest.main()
