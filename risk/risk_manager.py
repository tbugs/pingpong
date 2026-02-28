# 风控管理模块

import time
import logging
from dataclasses import dataclass, field
from typing import Optional, Tuple

logger = logging.getLogger(__name__)


@dataclass
class RiskLimits:
    """风控参数配置"""
    max_daily_loss: float = 50.0            # 日最大亏损（USDT）
    max_position_value: float = 500.0       # 最大持仓价值（USDT）
    max_spread_pct: float = 0.05            # 最大允许价差（%）
    min_orderbook_depth: float = 1.0        # 最小盘口深度（USDT）
    max_consecutive_losses: int = 5         # 最大连续亏损次数
    cooldown_after_loss: int = 60           # 连续亏损后冷却时间（秒）
    max_volatility: float = 0.02            # 最大允许波动率
    volatility_lookback: int = 20           # 波动率计算回看周期


class RiskManager:
    """
    风控管理器。
    负责检查交易条件、记录交易结果、管理冷却期。
    """

    def __init__(self, limits: Optional[RiskLimits] = None):
        self.limits = limits or RiskLimits()

        # 日内统计
        self.daily_pnl: float = 0.0
        self.daily_trades: int = 0
        self._day_start: str = self._today()

        # 连续亏损统计
        self.consecutive_losses: int = 0
        self._last_loss_time: Optional[float] = None

        # 历史记录
        self.trade_history: list[float] = []

    # ------------------------------------------------------------------ #
    #  工具方法
    # ------------------------------------------------------------------ #

    @staticmethod
    def _today() -> str:
        """返回当前日期字符串（用于日内重置判断）"""
        from datetime import date
        return str(date.today())

    def _check_daily_reset(self) -> None:
        """检测跨日，自动重置日内统计"""
        today = self._today()
        if today != self._day_start:
            logger.info("新的交易日，重置日内风控统计")
            self.reset_daily()
            self._day_start = today

    # ------------------------------------------------------------------ #
    #  主要接口
    # ------------------------------------------------------------------ #

    def check_can_trade(
        self,
        spread_pct: float,
        depth: float,
        volatility: Optional[float] = None,
    ) -> Tuple[bool, str]:
        """
        综合检查当前市场条件是否允许交易。

        Parameters
        ----------
        spread_pct  : 当前买卖价差百分比
        depth       : 当前盘口深度（USDT）
        volatility  : 当前波动率（可选）

        Returns
        -------
        (True, "OK") 表示可以交易；(False, reason) 表示不能交易及原因
        """
        self._check_daily_reset()

        # 检查日亏损限制
        if self.daily_pnl <= -self.limits.max_daily_loss:
            return False, f"日亏损 {self.daily_pnl:.4f} 已达上限 {self.limits.max_daily_loss}"

        # 检查价差
        if spread_pct > self.limits.max_spread_pct:
            return False, f"价差 {spread_pct:.4f}% 超出上限 {self.limits.max_spread_pct}%"

        # 检查盘口深度
        if depth < self.limits.min_orderbook_depth:
            return False, f"盘口深度 {depth:.4f} 低于最小值 {self.limits.min_orderbook_depth}"

        # 检查连续亏损冷却
        if self.is_in_cooldown():
            remaining = self._cooldown_remaining()
            return False, f"连续亏损冷却中，还需等待 {remaining:.0f}s"

        # 检查波动率
        if volatility is not None and volatility > self.limits.max_volatility:
            return False, f"波动率 {volatility:.4f} 超出上限 {self.limits.max_volatility}"

        return True, "OK"

    def record_trade(self, pnl: float) -> None:
        """
        记录一笔交易结果，更新连续亏损计数器和日内统计。
        """
        self.daily_pnl += pnl
        self.daily_trades += 1
        self.trade_history.append(pnl)

        if pnl < 0:
            self.consecutive_losses += 1
            self._last_loss_time = time.time()
            logger.info("连续亏损次数: %d", self.consecutive_losses)
            if self.consecutive_losses >= self.limits.max_consecutive_losses:
                logger.warning(
                    "连续亏损 %d 次达到上限，触发冷却 %ds",
                    self.consecutive_losses,
                    self.limits.cooldown_after_loss,
                )
        else:
            self.consecutive_losses = 0
            self._last_loss_time = None

    def is_in_cooldown(self) -> bool:
        """判断当前是否处于连续亏损冷却期"""
        if self.consecutive_losses < self.limits.max_consecutive_losses:
            return False
        if self._last_loss_time is None:
            return False
        elapsed = time.time() - self._last_loss_time
        return elapsed < self.limits.cooldown_after_loss

    def _cooldown_remaining(self) -> float:
        """返回冷却剩余秒数"""
        if self._last_loss_time is None:
            return 0.0
        elapsed = time.time() - self._last_loss_time
        return max(0.0, self.limits.cooldown_after_loss - elapsed)

    def reset_daily(self) -> None:
        """每日重置统计（保留历史记录）"""
        self.daily_pnl = 0.0
        self.daily_trades = 0
        self.consecutive_losses = 0
        self._last_loss_time = None

    def get_status(self) -> dict:
        """返回当前风控状态字典"""
        return {
            "daily_pnl": self.daily_pnl,
            "daily_trades": self.daily_trades,
            "consecutive_losses": self.consecutive_losses,
            "in_cooldown": self.is_in_cooldown(),
            "cooldown_remaining": self._cooldown_remaining(),
            "total_trades": len(self.trade_history),
            "max_daily_loss": self.limits.max_daily_loss,
            "max_consecutive_losses": self.limits.max_consecutive_losses,
        }
