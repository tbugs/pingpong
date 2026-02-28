# Broker 单元测试：买卖逻辑、手续费计算、资金管理

import unittest
import pandas as pd

from engine.broker import Broker, Order, Position


class TestBroker(unittest.TestCase):

    def setUp(self):
        """每个测试用例前重新初始化 Broker"""
        self.broker = Broker(
            initial_cash=10000.0,
            commission_rate=0.001,  # 0.1% 手续费
            slippage=0.0001,
        )

    # ------------------------------------------------------------------ #
    #  初始化检查
    # ------------------------------------------------------------------ #

    def test_initial_state(self):
        """初始状态检查"""
        self.assertEqual(self.broker.cash, 10000.0)
        self.assertEqual(self.broker.position.side, "FLAT")
        self.assertEqual(len(self.broker.orders), 0)

    # ------------------------------------------------------------------ #
    #  买入测试
    # ------------------------------------------------------------------ #

    def test_buy_full_position(self):
        """全仓买入后，现金应减少，持仓应建立"""
        order = self.broker.buy("2024-01-01", 100.0)
        self.assertIsNotNone(order)
        self.assertEqual(order.status, "FILLED")
        self.assertEqual(order.side, "BUY")
        self.assertEqual(self.broker.position.side, "LONG")
        self.assertLess(self.broker.cash, 10000.0)  # 现金已减少

    def test_buy_with_quantity(self):
        """指定数量买入"""
        order = self.broker.buy("2024-01-01", 100.0, quantity=10.0)
        self.assertIsNotNone(order)
        self.assertEqual(order.quantity, 10.0)
        self.assertAlmostEqual(self.broker.position.quantity, 10.0, places=5)

    def test_buy_applies_slippage(self):
        """买入价格应包含正向滑点"""
        order = self.broker.buy("2024-01-01", 100.0, quantity=1.0)
        self.assertGreater(order.price, 100.0)  # 买入价 > 报价

    def test_buy_deducts_commission(self):
        """买入应收取手续费"""
        order = self.broker.buy("2024-01-01", 100.0, quantity=1.0)
        self.assertGreater(order.commission, 0.0)

    def test_buy_rejected_insufficient_funds(self):
        """资金不足时应返回 REJECTED 状态"""
        order = self.broker.buy("2024-01-01", 100.0, quantity=200.0)  # 超出资金
        self.assertEqual(order.status, "REJECTED")

    def test_buy_twice_ignored(self):
        """已有持仓时再次买入应返回 None"""
        self.broker.buy("2024-01-01", 100.0, quantity=1.0)
        result = self.broker.buy("2024-01-01", 100.0, quantity=1.0)
        self.assertIsNone(result)

    # ------------------------------------------------------------------ #
    #  卖出测试
    # ------------------------------------------------------------------ #

    def test_sell_closes_position(self):
        """卖出后持仓应清空"""
        self.broker.buy("2024-01-01", 100.0, quantity=1.0)
        order = self.broker.sell("2024-01-02", 110.0)
        self.assertIsNotNone(order)
        self.assertEqual(order.status, "FILLED")
        self.assertEqual(self.broker.position.side, "FLAT")

    def test_sell_without_position_returns_none(self):
        """无持仓时卖出应返回 None"""
        result = self.broker.sell("2024-01-01", 100.0)
        self.assertIsNone(result)

    def test_sell_applies_slippage(self):
        """卖出价格应包含负向滑点"""
        self.broker.buy("2024-01-01", 100.0, quantity=1.0)
        order = self.broker.sell("2024-01-02", 110.0)
        self.assertLess(order.price, 110.0)  # 卖出价 < 报价

    def test_sell_pnl_positive_on_profit(self):
        """盈利交易的 pnl 应为正"""
        self.broker.buy("2024-01-01", 100.0, quantity=1.0)
        order = self.broker.sell("2024-01-02", 120.0)
        self.assertGreater(order.pnl, 0.0)

    def test_sell_pnl_negative_on_loss(self):
        """亏损交易的 pnl 应为负"""
        self.broker.buy("2024-01-01", 100.0, quantity=1.0)
        order = self.broker.sell("2024-01-02", 80.0)
        self.assertLess(order.pnl, 0.0)

    # ------------------------------------------------------------------ #
    #  资金曲线
    # ------------------------------------------------------------------ #

    def test_record_equity(self):
        """record_equity 应记录当前资产"""
        equity = self.broker.record_equity(100.0)
        self.assertEqual(len(self.broker.equity_curve), 1)
        self.assertAlmostEqual(equity, 10000.0, places=2)

    def test_equity_increases_with_unrealized_gain(self):
        """持有盈利仓位时，总资产应大于初始资金"""
        self.broker.buy("2024-01-01", 100.0, quantity=1.0)
        equity = self.broker.record_equity(200.0)  # 价格翻倍
        self.assertGreater(equity, 10000.0)

    # ------------------------------------------------------------------ #
    #  手续费统计
    # ------------------------------------------------------------------ #

    def test_total_commission(self):
        """累计手续费应为所有成交订单手续费之和"""
        self.broker.buy("2024-01-01", 100.0, quantity=1.0)
        self.broker.sell("2024-01-02", 110.0)
        total = self.broker.get_total_commission()
        self.assertGreater(total, 0.0)

    def test_zero_commission_rate(self):
        """手续费率为 0 时，手续费应为 0"""
        broker = Broker(initial_cash=10000.0, commission_rate=0.0, slippage=0.0)
        broker.buy("2024-01-01", 100.0, quantity=1.0)
        broker.sell("2024-01-02", 110.0)
        self.assertEqual(broker.get_total_commission(), 0.0)

    # ------------------------------------------------------------------ #
    #  交易对统计
    # ------------------------------------------------------------------ #

    def test_get_trade_pairs(self):
        """get_trade_pairs 应返回正确数量的配对记录"""
        self.broker.buy("2024-01-01", 100.0, quantity=1.0)
        self.broker.sell("2024-01-02", 110.0)
        self.broker.buy("2024-01-03", 105.0, quantity=1.0)
        self.broker.sell("2024-01-04", 115.0)
        pairs = self.broker.get_trade_pairs()
        self.assertEqual(len(pairs), 2)

    # ------------------------------------------------------------------ #
    #  重置
    # ------------------------------------------------------------------ #

    def test_reset(self):
        """reset 后状态应恢复初始值"""
        self.broker.buy("2024-01-01", 100.0, quantity=1.0)
        self.broker.reset()
        self.assertEqual(self.broker.cash, 10000.0)
        self.assertEqual(self.broker.position.side, "FLAT")
        self.assertEqual(len(self.broker.orders), 0)
        self.assertEqual(len(self.broker.equity_curve), 0)


if __name__ == "__main__":
    unittest.main()
