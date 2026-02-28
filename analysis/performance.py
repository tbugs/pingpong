# 绩效分析模块

import numpy as np
import pandas as pd
import logging

logger = logging.getLogger(__name__)

# 加密货币年化用 365 天
TRADING_DAYS_PER_YEAR = 365


class PerformanceAnalyzer:
    """
    计算回测绩效指标：
    收益率、年化收益、夏普比率、Sortino 比率、最大回撤、胜率、盈亏比等。
    """

    def __init__(self, broker):
        """
        Parameters
        ----------
        broker : engine.broker.Broker 实例
        """
        self.broker = broker

    def calculate(self, data: pd.DataFrame) -> dict:
        """
        计算所有绩效指标。

        Parameters
        ----------
        data : 回测使用的 OHLCV DataFrame（含 close 列）

        Returns
        -------
        dict  所有绩效指标
        """
        equity_curve = self.broker.equity_curve
        if not equity_curve:
            return {}

        initial_capital = self.broker.initial_cash
        final_equity = equity_curve[-1]
        total_return = final_equity - initial_capital
        return_pct = total_return / initial_capital * 100

        # ---- 年化收益率 ----
        n_bars = len(equity_curve)
        # 根据数据时间跨度估算年化因子
        if len(data) >= 2:
            duration_days = (data.index[-1] - data.index[0]).total_seconds() / 86400
        else:
            duration_days = n_bars  # 假设每 bar 一天

        if duration_days > 0:
            annual_factor = TRADING_DAYS_PER_YEAR / duration_days
            annual_return_pct = ((final_equity / initial_capital) ** annual_factor - 1) * 100
        else:
            annual_return_pct = 0.0

        # ---- 交易统计 ----
        trade_pairs = self.broker.get_trade_pairs()
        total_trades = len(trade_pairs)
        pnl_list = [t["pnl"] for t in trade_pairs]
        winning_trades = sum(1 for p in pnl_list if p > 0)
        losing_trades = sum(1 for p in pnl_list if p <= 0)
        win_rate = winning_trades / total_trades * 100 if total_trades > 0 else 0.0

        # 盈亏比
        gross_profit = sum(p for p in pnl_list if p > 0)
        gross_loss = abs(sum(p for p in pnl_list if p < 0))
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float("inf")

        best_trade = max(pnl_list) if pnl_list else 0.0
        worst_trade = min(pnl_list) if pnl_list else 0.0

        # ---- 最大回撤 ----
        equity_array = np.array(equity_curve)
        rolling_max = np.maximum.accumulate(equity_array)
        drawdown = rolling_max - equity_array
        max_drawdown = float(drawdown.max()) if len(drawdown) > 0 else 0.0
        max_drawdown_pct = float(
            (drawdown / rolling_max).max() * 100
        ) if len(drawdown) > 0 else 0.0

        # ---- 夏普比率 ----
        returns = pd.Series(equity_curve).pct_change().dropna()
        sharpe_ratio = self._sharpe(returns, duration_days, n_bars)

        # ---- Sortino 比率 ----
        sortino_ratio = self._sortino(returns, duration_days, n_bars)

        # ---- 总手续费 ----
        total_commission = self.broker.get_total_commission()

        metrics = {
            "initial_capital": initial_capital,
            "final_equity": final_equity,
            "total_return": total_return,
            "return_pct": return_pct,
            "annual_return_pct": annual_return_pct,
            "total_trades": total_trades,
            "winning_trades": winning_trades,
            "losing_trades": losing_trades,
            "win_rate": win_rate,
            "profit_factor": profit_factor,
            "max_drawdown": max_drawdown,
            "max_drawdown_pct": max_drawdown_pct,
            "sharpe_ratio": sharpe_ratio,
            "sortino_ratio": sortino_ratio,
            "total_commission": total_commission,
            "best_trade": best_trade,
            "worst_trade": worst_trade,
        }
        logger.info("绩效计算完成: 总收益 %.4f USDT (%.2f%%)", total_return, return_pct)
        return metrics

    @staticmethod
    def _annualize_factor(duration_days: float, n_bars: int) -> float:
        """计算年化系数（每 bar 对应的年化倍数）"""
        if duration_days <= 0 or n_bars <= 1:
            return 0.0
        return TRADING_DAYS_PER_YEAR / (duration_days / n_bars)

    def _sharpe(self, returns: pd.Series, duration_days: float, n_bars: int) -> float:
        """年化夏普比率（无风险利率为 0）"""
        if len(returns) < 2 or returns.std() == 0:
            return 0.0
        ann_factor = self._annualize_factor(duration_days, n_bars)
        return float(returns.mean() / returns.std() * np.sqrt(ann_factor))

    def _sortino(self, returns: pd.Series, duration_days: float, n_bars: int) -> float:
        """年化 Sortino 比率（只考虑下行波动）"""
        if len(returns) < 2:
            return 0.0
        downside = returns[returns < 0]
        if len(downside) == 0 or downside.std() == 0:
            return float("inf") if returns.mean() > 0 else 0.0
        ann_factor = self._annualize_factor(duration_days, n_bars)
        return float(returns.mean() / downside.std() * np.sqrt(ann_factor))
