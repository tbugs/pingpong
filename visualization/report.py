# HTML 可视化报告生成模块
# 使用 matplotlib 生成图表，嵌入独立 HTML 文件（base64 编码图片）

import io
import base64
import logging
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")  # 非交互式后端，适用于服务器/无界面环境
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

logger = logging.getLogger(__name__)

# 设置中文字体（使用 matplotlib 内置的 sans-serif，避免字体问题）
plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False


class ReportGenerator:
    """生成独立 HTML 回测报告（图表以 base64 内嵌）"""

    def __init__(self, broker, metrics: dict):
        """
        Parameters
        ----------
        broker  : engine.broker.Broker 实例
        metrics : PerformanceAnalyzer.calculate() 返回的绩效字典
        """
        self.broker = broker
        self.metrics = metrics

    # ------------------------------------------------------------------ #
    #  图表生成
    # ------------------------------------------------------------------ #

    def _fig_to_base64(self, fig) -> str:
        """将 matplotlib Figure 转换为 base64 编码字符串"""
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=120, bbox_inches="tight")
        buf.seek(0)
        encoded = base64.b64encode(buf.read()).decode("utf-8")
        plt.close(fig)
        return encoded

    def _plot_equity_curve(self) -> str:
        """资金曲线图"""
        equity = self.broker.equity_curve
        fig, ax = plt.subplots(figsize=(12, 4))
        ax.plot(equity, color="#1f77b4", linewidth=1.5, label="Equity")
        ax.axhline(self.broker.initial_cash, color="gray", linestyle="--",
                   linewidth=1, label="Initial Capital")
        ax.set_title("Equity Curve")
        ax.set_xlabel("Bar")
        ax.set_ylabel("USDT")
        ax.legend()
        ax.grid(True, alpha=0.3)
        return self._fig_to_base64(fig)

    def _plot_price_signals(self, data: pd.DataFrame) -> str:
        """价格走势 + 买卖信号标记图"""
        fig, ax = plt.subplots(figsize=(12, 4))
        ax.plot(data.index, data["close"], color="#555", linewidth=1, label="Close Price")

        # 标记买卖信号
        buy_orders = [o for o in self.broker.orders
                      if o.side == "BUY" and o.status == "FILLED"]
        sell_orders = [o for o in self.broker.orders
                       if o.side == "SELL" and o.status == "FILLED"]

        for order in buy_orders:
            ax.axvline(x=order.timestamp, color="#2ca02c", alpha=0.3, linewidth=0.8)
        for order in sell_orders:
            ax.axvline(x=order.timestamp, color="#d62728", alpha=0.3, linewidth=0.8)

        ax.set_title("Price & Trade Signals")
        ax.set_xlabel("Time")
        ax.set_ylabel("Price (USDT)")
        ax.legend(["Close", "Buy", "Sell"])
        ax.grid(True, alpha=0.3)
        return self._fig_to_base64(fig)

    def _plot_drawdown(self) -> str:
        """回撤曲线图"""
        equity = np.array(self.broker.equity_curve)
        rolling_max = np.maximum.accumulate(equity)
        drawdown_pct = (rolling_max - equity) / rolling_max * 100

        fig, ax = plt.subplots(figsize=(12, 3))
        ax.fill_between(range(len(drawdown_pct)), drawdown_pct,
                        color="#d62728", alpha=0.5, label="Drawdown")
        ax.set_title("Drawdown (%)")
        ax.set_xlabel("Bar")
        ax.set_ylabel("Drawdown %")
        ax.grid(True, alpha=0.3)
        return self._fig_to_base64(fig)

    # ------------------------------------------------------------------ #
    #  HTML 组装
    # ------------------------------------------------------------------ #

    def _trade_table_html(self) -> str:
        """生成交易记录 HTML 表格"""
        pairs = self.broker.get_trade_pairs()
        if not pairs:
            return "<p>暂无交易记录</p>"

        rows = ""
        for i, t in enumerate(pairs, 1):
            pnl_color = "green" if t["pnl"] >= 0 else "red"
            rows += (
                f"<tr>"
                f"<td>{i}</td>"
                f"<td>{t['buy_time']}</td>"
                f"<td>{t['sell_time']}</td>"
                f"<td>{t['buy_price']:.4f}</td>"
                f"<td>{t['sell_price']:.4f}</td>"
                f"<td>{t['quantity']:.6f}</td>"
                f"<td>{t['commission']:.6f}</td>"
                f"<td style='color:{pnl_color};font-weight:bold'>{t['pnl']:+.4f}</td>"
                f"</tr>"
            )

        return f"""
        <table border="1" cellpadding="6" cellspacing="0"
               style="border-collapse:collapse;width:100%;font-size:13px">
          <thead style="background:#f0f0f0">
            <tr>
              <th>#</th><th>买入时间</th><th>卖出时间</th>
              <th>买入价</th><th>卖出价</th><th>数量</th>
              <th>手续费</th><th>盈亏(USDT)</th>
            </tr>
          </thead>
          <tbody>{rows}</tbody>
        </table>
        """

    def _metrics_table_html(self) -> str:
        """生成绩效指标 HTML 表格"""
        m = self.metrics
        rows = [
            ("初始资金", f"{m.get('initial_capital', 0):,.2f} USDT"),
            ("最终资金", f"{m.get('final_equity', 0):,.2f} USDT"),
            ("总收益", f"{m.get('total_return', 0):+,.2f} USDT"),
            ("收益率", f"{m.get('return_pct', 0):+.2f}%"),
            ("年化收益率", f"{m.get('annual_return_pct', 0):+.2f}%"),
            ("总交易次数", str(m.get("total_trades", 0))),
            ("胜率", f"{m.get('win_rate', 0):.2f}%"),
            ("盈亏比", f"{m.get('profit_factor', 0):.4f}"),
            ("最大回撤", f"{m.get('max_drawdown', 0):,.2f} USDT ({m.get('max_drawdown_pct', 0):.2f}%)"),
            ("夏普比率", f"{m.get('sharpe_ratio', 0):.4f}"),
            ("Sortino 比率", f"{m.get('sortino_ratio', 0):.4f}"),
            ("总手续费", f"{m.get('total_commission', 0):.4f} USDT"),
            ("最佳单笔", f"{m.get('best_trade', 0):+.4f} USDT"),
            ("最差单笔", f"{m.get('worst_trade', 0):+.4f} USDT"),
        ]
        table_rows = "".join(
            f"<tr><td style='font-weight:bold;padding:6px 12px'>{k}</td>"
            f"<td style='padding:6px 12px'>{v}</td></tr>"
            for k, v in rows
        )
        return f"""
        <table border="1" cellpadding="4" cellspacing="0"
               style="border-collapse:collapse;font-size:14px">
          {table_rows}
        </table>
        """

    def generate(self, data: pd.DataFrame, output_path: str, title: str = "回测报告") -> str:
        """
        生成独立 HTML 报告文件。

        Parameters
        ----------
        data        : 回测使用的 OHLCV DataFrame
        output_path : 输出文件路径
        title       : 报告标题

        Returns
        -------
        str  输出文件路径
        """
        logger.info("正在生成报告: %s", output_path)

        equity_b64 = self._plot_equity_curve()
        price_b64 = self._plot_price_signals(data)
        drawdown_b64 = self._plot_drawdown()
        metrics_table = self._metrics_table_html()
        trade_table = self._trade_table_html()

        html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <title>{title}</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 20px; background: #fafafa; }}
    h1 {{ color: #333; }}
    h2 {{ color: #555; margin-top: 30px; }}
    .section {{ background: white; padding: 16px; margin-bottom: 20px;
                border-radius: 6px; box-shadow: 0 1px 3px rgba(0,0,0,.1); }}
    img {{ max-width: 100%; }}
  </style>
</head>
<body>
  <h1>{title}</h1>

  <div class="section">
    <h2>绩效指标</h2>
    {metrics_table}
  </div>

  <div class="section">
    <h2>资金曲线</h2>
    <img src="data:image/png;base64,{equity_b64}" alt="Equity Curve">
  </div>

  <div class="section">
    <h2>价格走势与交易信号</h2>
    <img src="data:image/png;base64,{price_b64}" alt="Price & Signals">
  </div>

  <div class="section">
    <h2>回撤曲线</h2>
    <img src="data:image/png;base64,{drawdown_b64}" alt="Drawdown">
  </div>

  <div class="section">
    <h2>交易记录</h2>
    {trade_table}
  </div>
</body>
</html>
"""
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(html)
        logger.info("报告已保存至: %s", output_path)
        return output_path
