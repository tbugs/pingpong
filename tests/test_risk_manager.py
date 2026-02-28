# 风控管理模块单元测试

import unittest
import time
from unittest.mock import patch

from risk.risk_manager import RiskManager, RiskLimits


class TestRiskLimits(unittest.TestCase):
    """测试 RiskLimits 默认值"""

    def test_default_values(self):
        limits = RiskLimits()
        self.assertEqual(limits.max_daily_loss, 50.0)
        self.assertEqual(limits.max_position_value, 500.0)
        self.assertEqual(limits.max_spread_pct, 0.05)
        self.assertEqual(limits.min_orderbook_depth, 1.0)
        self.assertEqual(limits.max_consecutive_losses, 5)
        self.assertEqual(limits.cooldown_after_loss, 60)
        self.assertEqual(limits.max_volatility, 0.02)


class TestCheckCanTrade(unittest.TestCase):

    def setUp(self):
        # 宽松的风控限制，默认允许交易
        self.limits = RiskLimits(
            max_daily_loss=100.0,
            max_spread_pct=1.0,
            min_orderbook_depth=0.01,
            max_consecutive_losses=5,
            cooldown_after_loss=1,
            max_volatility=0.1,
        )
        self.rm = RiskManager(self.limits)

    def test_normal_conditions_allow_trade(self):
        """正常市场条件应允许交易"""
        can, reason = self.rm.check_can_trade(
            spread_pct=0.01,
            depth=100.0,
            volatility=0.005,
        )
        self.assertTrue(can)
        self.assertEqual(reason, "OK")

    def test_daily_loss_limit(self):
        """日亏损达到限制时应拒绝"""
        self.rm.daily_pnl = -110.0  # 超过 100.0 限制
        can, reason = self.rm.check_can_trade(0.01, 100.0)
        self.assertFalse(can)
        self.assertIn("日亏损", reason)

    def test_spread_too_large(self):
        """价差过大时应拒绝"""
        can, reason = self.rm.check_can_trade(spread_pct=2.0, depth=100.0)
        self.assertFalse(can)
        self.assertIn("价差", reason)

    def test_insufficient_depth(self):
        """盘口深度不足时应拒绝"""
        can, reason = self.rm.check_can_trade(spread_pct=0.01, depth=0.001)
        self.assertFalse(can)
        self.assertIn("深度", reason)

    def test_volatility_too_high(self):
        """波动率过高时应拒绝"""
        can, reason = self.rm.check_can_trade(
            spread_pct=0.01,
            depth=100.0,
            volatility=0.5,  # 超过 0.1 阈值
        )
        self.assertFalse(can)
        self.assertIn("波动率", reason)

    def test_no_volatility_check_when_none(self):
        """volatility=None 时不检查波动率"""
        can, _ = self.rm.check_can_trade(0.01, 100.0, volatility=None)
        self.assertTrue(can)


class TestRecordTrade(unittest.TestCase):

    def setUp(self):
        self.rm = RiskManager(RiskLimits(
            max_consecutive_losses=3,
            cooldown_after_loss=60,
        ))

    def test_profit_resets_consecutive_losses(self):
        """盈利交易应重置连续亏损计数"""
        self.rm.consecutive_losses = 2
        self.rm.record_trade(10.0)
        self.assertEqual(self.rm.consecutive_losses, 0)

    def test_loss_increments_consecutive_losses(self):
        """亏损交易应累加连续亏损计数"""
        self.rm.record_trade(-5.0)
        self.assertEqual(self.rm.consecutive_losses, 1)

    def test_daily_pnl_accumulates(self):
        """日盈亏应正确累计"""
        self.rm.record_trade(10.0)
        self.rm.record_trade(-3.0)
        self.assertAlmostEqual(self.rm.daily_pnl, 7.0)

    def test_trade_history_recorded(self):
        """所有交易应记录在历史中"""
        self.rm.record_trade(5.0)
        self.rm.record_trade(-2.0)
        self.assertEqual(len(self.rm.trade_history), 2)


class TestCooldown(unittest.TestCase):

    def setUp(self):
        self.rm = RiskManager(RiskLimits(
            max_consecutive_losses=2,
            cooldown_after_loss=60,
        ))

    def test_not_in_cooldown_initially(self):
        """初始状态不应处于冷却期"""
        self.assertFalse(self.rm.is_in_cooldown())

    def test_in_cooldown_after_consecutive_losses(self):
        """达到连续亏损上限后应进入冷却期"""
        self.rm.record_trade(-1.0)
        self.rm.record_trade(-1.0)
        self.assertTrue(self.rm.is_in_cooldown())

    def test_cooldown_blocks_trading(self):
        """冷却期内应拒绝交易"""
        self.rm.record_trade(-1.0)
        self.rm.record_trade(-1.0)
        can, reason = self.rm.check_can_trade(0.01, 100.0)
        self.assertFalse(can)
        self.assertIn("冷却", reason)

    def test_not_in_cooldown_after_profit(self):
        """盈利后连续亏损次数重置，不应处于冷却期"""
        self.rm.record_trade(-1.0)
        self.rm.record_trade(5.0)  # 盈利，重置连续亏损
        self.assertFalse(self.rm.is_in_cooldown())


class TestResetDaily(unittest.TestCase):

    def test_reset_daily(self):
        """reset_daily 应清零日内统计"""
        rm = RiskManager()
        rm.daily_pnl = -30.0
        rm.daily_trades = 5
        rm.consecutive_losses = 3
        rm.reset_daily()
        self.assertEqual(rm.daily_pnl, 0.0)
        self.assertEqual(rm.daily_trades, 0)
        self.assertEqual(rm.consecutive_losses, 0)

    def test_trade_history_preserved_after_reset(self):
        """reset_daily 不应清除历史交易记录"""
        rm = RiskManager()
        rm.record_trade(10.0)
        rm.record_trade(-5.0)
        rm.reset_daily()
        self.assertEqual(len(rm.trade_history), 2)


class TestGetStatus(unittest.TestCase):

    def test_get_status_keys(self):
        """get_status 应返回所有必要键"""
        rm = RiskManager()
        status = rm.get_status()
        expected_keys = [
            "daily_pnl", "daily_trades", "consecutive_losses",
            "in_cooldown", "cooldown_remaining", "total_trades",
            "max_daily_loss", "max_consecutive_losses",
        ]
        for key in expected_keys:
            self.assertIn(key, status, msg=f"缺少状态键: {key}")

    def test_get_status_values(self):
        """get_status 应返回正确的当前值"""
        rm = RiskManager()
        rm.record_trade(20.0)
        status = rm.get_status()
        self.assertEqual(status["total_trades"], 1)
        self.assertAlmostEqual(status["daily_pnl"], 20.0)


if __name__ == "__main__":
    unittest.main()
