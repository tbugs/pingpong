# 模拟交易经纪人（下单、持仓、手续费）

from dataclasses import dataclass, field
from typing import Optional
import logging

logger = logging.getLogger(__name__)


@dataclass
class Order:
    """订单记录"""
    timestamp: object           # 时间戳（pd.Timestamp 或 str）
    side: str                   # "BUY" 或 "SELL"
    price: float                # 下单价格
    quantity: float             # 数量
    commission: float = 0.0     # 手续费（USDT）
    slippage_cost: float = 0.0  # 滑点成本（USDT）
    status: str = "FILLED"      # "FILLED" 或 "REJECTED"
    pnl: float = 0.0            # 本笔交易盈亏（USDT）


@dataclass
class Position:
    """持仓状态"""
    side: str = "FLAT"          # "LONG" 或 "FLAT"
    entry_price: float = 0.0    # 开仓均价
    quantity: float = 0.0       # 持仓数量
    unrealized_pnl: float = 0.0 # 浮动盈亏（USDT）

    def update_unrealized(self, current_price: float) -> None:
        """根据最新价格更新浮动盈亏"""
        if self.side == "LONG" and self.quantity > 0:
            self.unrealized_pnl = (current_price - self.entry_price) * self.quantity
        else:
            self.unrealized_pnl = 0.0


class Broker:
    """
    模拟交易经纪人。
    负责管理现金、持仓，以及模拟买卖操作（含滑点和手续费）。
    """

    def __init__(
        self,
        initial_cash: float = 10000.0,
        commission_rate: float = 0.0,
        slippage: float = 0.0001,
    ):
        self.initial_cash = initial_cash
        self.cash = initial_cash
        self.commission_rate = commission_rate
        self.slippage = slippage

        self.position = Position()
        self.orders: list[Order] = []
        self.equity_curve: list[float] = []  # 资金曲线

    # ------------------------------------------------------------------ #
    #  内部工具
    # ------------------------------------------------------------------ #

    def _apply_slippage(self, price: float, side: str) -> float:
        """计算含滑点的实际成交价格"""
        if side == "BUY":
            return price * (1 + self.slippage)
        else:
            return price * (1 - self.slippage)

    # ------------------------------------------------------------------ #
    #  交易方法
    # ------------------------------------------------------------------ #

    def buy(
        self,
        timestamp,
        price: float,
        quantity: Optional[float] = None,
    ) -> Optional[Order]:
        """
        执行买入操作。
        quantity 为 None 时全仓买入（用当前所有现金）。
        返回 Order，资金不足时返回 REJECTED 订单。
        """
        if self.position.side == "LONG":
            logger.debug("已有多头持仓，跳过买入")
            return None

        actual_price = self._apply_slippage(price, "BUY")

        if quantity is None:
            # 全仓买入：预留手续费后计算最大可买数量
            quantity = self.cash / (actual_price * (1 + self.commission_rate)
                                    if self.commission_rate > 0 else actual_price)

        cost = actual_price * quantity
        commission = cost * self.commission_rate
        total_cost = cost + commission

        if total_cost > self.cash + 1e-8:  # 允许极小的浮点误差
            order = Order(
                timestamp=timestamp,
                side="BUY",
                price=actual_price,
                quantity=quantity,
                commission=commission,
                slippage_cost=(actual_price - price) * quantity,
                status="REJECTED",
            )
            logger.warning("资金不足，买入被拒绝")
            self.orders.append(order)
            return order

        self.cash -= total_cost
        self.position = Position(
            side="LONG",
            entry_price=actual_price,
            quantity=quantity,
        )

        order = Order(
            timestamp=timestamp,
            side="BUY",
            price=actual_price,
            quantity=quantity,
            commission=commission,
            slippage_cost=(actual_price - price) * quantity,
            status="FILLED",
        )
        self.orders.append(order)
        logger.debug("买入 %.6f @ %.4f，手续费 %.4f", quantity, actual_price, commission)
        return order

    def sell(
        self,
        timestamp,
        price: float,
        quantity: Optional[float] = None,
    ) -> Optional[Order]:
        """
        执行卖出操作。
        quantity 为 None 时全仓卖出。
        返回 Order，无持仓时返回 None。
        """
        if self.position.side != "LONG":
            logger.debug("无多头持仓，跳过卖出")
            return None

        actual_price = self._apply_slippage(price, "SELL")

        if quantity is None:
            quantity = self.position.quantity

        proceeds = actual_price * quantity
        commission = proceeds * self.commission_rate
        net_proceeds = proceeds - commission

        # 计算已实现盈亏
        pnl = (actual_price - self.position.entry_price) * quantity - commission
        # 减去买入时的手续费（已在 buy() 中扣除，此处仅记录本次卖出 pnl）

        self.cash += net_proceeds

        order = Order(
            timestamp=timestamp,
            side="SELL",
            price=actual_price,
            quantity=quantity,
            commission=commission,
            slippage_cost=(price - actual_price) * quantity,
            status="FILLED",
            pnl=pnl,
        )
        self.orders.append(order)

        # 全部卖出则清仓
        remaining = self.position.quantity - quantity
        if remaining <= 1e-10:
            self.position = Position()
        else:
            self.position.quantity = remaining

        logger.debug("卖出 %.6f @ %.4f，盈亏 %.4f", quantity, actual_price, pnl)
        return order

    # ------------------------------------------------------------------ #
    #  资金曲线
    # ------------------------------------------------------------------ #

    def record_equity(self, current_price: float) -> float:
        """记录当前总资产（现金 + 持仓市值）"""
        self.position.update_unrealized(current_price)
        equity = self.cash + self.position.quantity * current_price
        self.equity_curve.append(equity)
        return equity

    # ------------------------------------------------------------------ #
    #  查询方法
    # ------------------------------------------------------------------ #

    def get_equity(self, current_price: float) -> float:
        """获取当前总资产"""
        if self.position.side == "LONG":
            return self.cash + self.position.quantity * current_price
        return self.cash

    def get_trade_pairs(self) -> list[dict]:
        """
        将买卖订单配对，返回每对交易的详情。
        假设买卖交替出现（每次买入对应一次卖出）。
        """
        pairs = []
        buy_orders = [o for o in self.orders if o.side == "BUY" and o.status == "FILLED"]
        sell_orders = [o for o in self.orders if o.side == "SELL" and o.status == "FILLED"]
        for buy, sell in zip(buy_orders, sell_orders):
            pairs.append({
                "buy_time": buy.timestamp,
                "sell_time": sell.timestamp,
                "buy_price": buy.price,
                "sell_price": sell.price,
                "quantity": buy.quantity,
                "commission": buy.commission + sell.commission,
                "pnl": sell.pnl,
            })
        return pairs

    def get_total_commission(self) -> float:
        """获取累计手续费"""
        return sum(o.commission for o in self.orders if o.status == "FILLED")

    def reset(self) -> None:
        """重置经纪人状态（用于新一轮回测）"""
        self.cash = self.initial_cash
        self.position = Position()
        self.orders.clear()
        self.equity_curve.clear()
