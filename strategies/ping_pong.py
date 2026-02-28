# 【核心】实盘 Ping-Pong 刷量策略
# 用户拥有币安 0 Maker 手续费，通过高频挂单吃价差积累交易量。

import time
import hmac
import hashlib
import logging
from dataclasses import dataclass, field
from typing import Optional

import requests

logger = logging.getLogger(__name__)


@dataclass
class PingPongConfig:
    """Ping-Pong 策略配置"""
    symbol: str = "BTCUSDT"                 # 交易对
    trade_quantity: float = 0.001           # 每笔交易量
    price_offset_ticks: int = 0             # 价格偏移 tick 数（0 = 挂在买一/卖一）
    order_timeout: int = 30                 # 订单超时秒数
    max_rounds: int = 1000                  # 最大交易轮数
    cool_down: float = 0.5                  # 每轮间隔秒数
    max_loss_per_round: float = 0.50        # 单轮最大允许亏损（USDT）
    tick_size: float = 0.01                 # 最小价格变动单位
    position_timeout: int = 120             # 持仓超时秒数（买入后长时间卖不出则止损）
    emergency_stop_loss: float = -50.0      # 累计亏损紧急停止阈值（USDT）


class PingPongStrategy:
    """
    实盘 Ping-Pong 刷量策略。

    核心逻辑：
    1. 在买一价挂 LIMIT_MAKER 买单（保证为 Maker）
    2. 等待买单成交
    3. 在卖一价（且 >= 买入价）挂 LIMIT_MAKER 卖单
    4. 等待卖出成交
    5. 循环，统计盈亏和交易量

    风控：
    - 与 RiskManager 集成，检查价差 / 波动率 / 亏损限制
    - 持仓超时自动市价止损
    - 累计亏损达阈值紧急停止
    - KeyboardInterrupt 时优雅退出（取消所有挂单）
    """

    BASE_URL = "https://api.binance.com"

    def __init__(
        self,
        api_key: str,
        api_secret: str,
        config: Optional[PingPongConfig] = None,
        risk_manager=None,
    ):
        self.api_key = api_key
        self.api_secret = api_secret
        self.config = config or PingPongConfig()
        self.risk_manager = risk_manager

        # 统计数据
        self.completed_rounds = 0
        self.total_volume = 0.0         # 累计交易量（base asset）
        self.total_pnl = 0.0            # 累计盈亏（USDT）
        self.winning_rounds = 0
        self.current_buy_order_id: Optional[int] = None
        self.current_sell_order_id: Optional[int] = None

        self._session = requests.Session()
        self._session.headers.update({
            "X-MBX-APIKEY": self.api_key,
            "Content-Type": "application/x-www-form-urlencoded",
        })

    # ------------------------------------------------------------------ #
    #  API 签名与请求
    # ------------------------------------------------------------------ #

    def _sign(self, params: dict) -> str:
        """使用 HMAC-SHA256 对请求参数生成签名"""
        query_string = "&".join(f"{k}={v}" for k, v in params.items())
        signature = hmac.new(
            self.api_secret.encode("utf-8"),
            query_string.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return signature

    def _request(
        self,
        method: str,
        endpoint: str,
        params: Optional[dict] = None,
        signed: bool = False,
        retries: int = 3,
    ) -> dict:
        """发送 HTTP 请求，支持签名和重试"""
        params = params or {}
        if signed:
            params["timestamp"] = int(time.time() * 1000)
            params["signature"] = self._sign(params)

        url = self.BASE_URL + endpoint
        for attempt in range(retries):
            try:
                if method == "GET":
                    resp = self._session.get(url, params=params, timeout=5)
                elif method == "POST":
                    resp = self._session.post(url, data=params, timeout=5)
                elif method == "DELETE":
                    resp = self._session.delete(url, params=params, timeout=5)
                else:
                    raise ValueError(f"不支持的 HTTP 方法: {method}")

                if resp.status_code == 200:
                    return resp.json()
                # 429 / 418 触发频率限制，等待后重试
                if resp.status_code in (429, 418):
                    wait = 2 ** (attempt + 1)
                    logger.warning("触发频率限制，等待 %ds 后重试", wait)
                    time.sleep(wait)
                    continue
                logger.warning("请求失败 [%d]: %s", resp.status_code, resp.text)
                return {}
            except requests.RequestException as exc:
                logger.warning("第 %d 次请求异常: %s", attempt + 1, exc)
                if attempt < retries - 1:
                    time.sleep(1)
        return {}

    # ------------------------------------------------------------------ #
    #  市场数据
    # ------------------------------------------------------------------ #

    def _get_orderbook(self) -> dict:
        """
        获取 orderbook 买一 / 卖一。
        返回 {"best_bid": float, "best_ask": float,
               "bid_qty": float, "ask_qty": float}
        """
        data = self._request("GET", "/api/v3/depth", {
            "symbol": self.config.symbol,
            "limit": 5,
        })
        if not data or "bids" not in data or "asks" not in data:
            raise RuntimeError("获取 orderbook 失败")
        best_bid = float(data["bids"][0][0])
        best_ask = float(data["asks"][0][0])
        bid_qty = float(data["bids"][0][1])
        ask_qty = float(data["asks"][0][1])
        return {
            "best_bid": best_bid,
            "best_ask": best_ask,
            "bid_qty": bid_qty,
            "ask_qty": ask_qty,
        }

    def _get_ticker_price(self) -> float:
        """获取最新成交价"""
        data = self._request("GET", "/api/v3/ticker/price", {
            "symbol": self.config.symbol,
        })
        return float(data.get("price", 0))

    def _get_recent_volatility(self) -> Optional[float]:
        """获取近期波动率（用 5 分钟 K 线的收盘价标准差 / 均值）"""
        try:
            data = self._request("GET", "/api/v3/klines", {
                "symbol": self.config.symbol,
                "interval": "5m",
                "limit": 20,
            })
            if not data:
                return None
            closes = [float(k[4]) for k in data]
            import statistics
            mean = sum(closes) / len(closes)
            if mean == 0:
                return None
            std = statistics.stdev(closes)
            return std / mean
        except Exception:
            return None

    # ------------------------------------------------------------------ #
    #  订单操作
    # ------------------------------------------------------------------ #

    def _place_maker_order(
        self, side: str, price: float, quantity: float
    ) -> Optional[int]:
        """
        下 LIMIT_MAKER 限价单（确保 100% 为 Maker）。
        若该订单会成为 Taker，币安自动拒绝。
        返回订单 ID，失败返回 None。
        """
        # 价格保留 tick_size 精度
        price = round(price / self.config.tick_size) * self.config.tick_size
        price = round(price, 8)

        params = {
            "symbol": self.config.symbol,
            "side": side,
            "type": "LIMIT_MAKER",
            "quantity": quantity,
            "price": f"{price:.8f}".rstrip("0").rstrip("."),
        }
        data = self._request("POST", "/api/v3/order", params, signed=True)
        order_id = data.get("orderId")
        if order_id:
            logger.info("下单成功 [%s] %.6f @ %.4f，订单ID: %d",
                        side, quantity, price, order_id)
        else:
            logger.warning("下单失败: %s", data)
        return order_id

    def _cancel_order(self, order_id: int) -> bool:
        """取消订单，返回是否成功"""
        data = self._request("DELETE", "/api/v3/order", {
            "symbol": self.config.symbol,
            "orderId": order_id,
        }, signed=True)
        success = data.get("status") in ("CANCELED", "PENDING_CANCEL")
        if success:
            logger.info("订单 %d 已取消", order_id)
        return success

    def _query_order(self, order_id: int) -> dict:
        """查询订单状态"""
        return self._request("GET", "/api/v3/order", {
            "symbol": self.config.symbol,
            "orderId": order_id,
        }, signed=True)

    def _wait_for_fill(self, order_id: int) -> Optional[dict]:
        """
        轮询等待订单成交。
        超时后取消订单并返回 None；成交后返回订单详情。
        """
        deadline = time.time() + self.config.order_timeout
        while time.time() < deadline:
            order = self._query_order(order_id)
            status = order.get("status", "")
            if status == "FILLED":
                logger.info("订单 %d 已成交", order_id)
                return order
            if status in ("CANCELED", "EXPIRED", "REJECTED"):
                logger.info("订单 %d 状态: %s", order_id, status)
                return None
            time.sleep(0.5)

        # 超时取消
        logger.info("订单 %d 超时，执行取消", order_id)
        self._cancel_order(order_id)
        return None

    def _market_sell_all(self) -> bool:
        """
        紧急市价卖出所有持仓（止损用）。
        返回是否下单成功。
        """
        logger.warning("触发紧急市价止损！")
        params = {
            "symbol": self.config.symbol,
            "side": "SELL",
            "type": "MARKET",
            "quantity": self.config.trade_quantity,
        }
        data = self._request("POST", "/api/v3/order", params, signed=True)
        success = data.get("orderId") is not None
        if success:
            logger.info("市价止损成功，订单ID: %d", data["orderId"])
        else:
            logger.error("市价止损失败: %s", data)
        return success

    def _cancel_all_open_orders(self) -> None:
        """取消该交易对所有未成交挂单（优雅退出时使用）"""
        data = self._request("DELETE", "/api/v3/openOrders", {
            "symbol": self.config.symbol,
        }, signed=True)
        logger.info("已取消所有未成交挂单: %s", data)

    # ------------------------------------------------------------------ #
    #  核心循环
    # ------------------------------------------------------------------ #

    def run(self) -> None:
        """
        主循环：循环执行 Ping-Pong 刷量策略直至达到 max_rounds 或触发止损。
        支持 KeyboardInterrupt 优雅退出。
        """
        cfg = self.config
        logger.info("Ping-Pong 策略启动 | 交易对: %s | 数量: %.6f",
                    cfg.symbol, cfg.trade_quantity)
        print(f"\n{'='*55}")
        print(f"  Ping-Pong 策略启动")
        print(f"  交易对: {cfg.symbol}  每笔数量: {cfg.trade_quantity}")
        print(f"  最大轮数: {cfg.max_rounds}  超时: {cfg.order_timeout}s")
        print(f"{'='*55}\n")

        try:
            for round_num in range(1, cfg.max_rounds + 1):
                # ---- 紧急止损检查 ----
                if self.total_pnl <= cfg.emergency_stop_loss:
                    logger.error("累计亏损 %.4f 达到紧急止损阈值，策略停止",
                                 self.total_pnl)
                    print(f"\n[紧急止损] 累计亏损 {self.total_pnl:.4f} USDT，策略停止！")
                    break

                # ---- 获取盘口 ----
                try:
                    ob = self._get_orderbook()
                except RuntimeError as exc:
                    logger.warning("获取盘口失败，跳过本轮: %s", exc)
                    time.sleep(2)
                    continue

                best_bid = ob["best_bid"]
                best_ask = ob["best_ask"]
                spread_pct = (best_ask - best_bid) / best_bid * 100
                depth = min(ob["bid_qty"] * best_bid, ob["ask_qty"] * best_ask)

                # ---- 风控检查 ----
                if self.risk_manager is not None:
                    volatility = self._get_recent_volatility()
                    can_trade, reason = self.risk_manager.check_can_trade(
                        spread_pct, depth, volatility
                    )
                    if not can_trade:
                        logger.info("风控拒绝交易 [%s]，等待...", reason)
                        time.sleep(5)
                        continue

                # ---- 计算买入价（含偏移 tick） ----
                buy_price = best_bid - cfg.price_offset_ticks * cfg.tick_size

                # ---- 挂 LIMIT_MAKER 买单 ----
                buy_order_id = self._place_maker_order(
                    "BUY", buy_price, cfg.trade_quantity
                )
                if buy_order_id is None:
                    time.sleep(1)
                    continue
                self.current_buy_order_id = buy_order_id

                # ---- 等待买单成交 ----
                buy_result = self._wait_for_fill(buy_order_id)
                self.current_buy_order_id = None

                if buy_result is None:
                    # 超时未成交，跳过本轮
                    logger.info("第 %d 轮买单未成交，跳过", round_num)
                    time.sleep(cfg.cool_down)
                    continue

                actual_buy_price = float(buy_result.get("price", buy_price))
                buy_time = time.time()

                # ---- 重新获取盘口，计算卖出价 ----
                try:
                    ob2 = self._get_orderbook()
                    new_best_ask = ob2["best_ask"]
                except RuntimeError:
                    new_best_ask = actual_buy_price

                # 卖价 = max(当前卖一, 买入价)，绝不亏卖
                sell_price = max(new_best_ask, actual_buy_price)
                sell_price += cfg.price_offset_ticks * cfg.tick_size

                # ---- 挂 LIMIT_MAKER 卖单 ----
                sell_order_id = self._place_maker_order(
                    "SELL", sell_price, cfg.trade_quantity
                )
                if sell_order_id is None:
                    # 下单失败，市价止损
                    self._market_sell_all()
                    time.sleep(cfg.cool_down)
                    continue
                self.current_sell_order_id = sell_order_id

                # ---- 等待卖单成交（含持仓超时检查） ----
                sell_result = None
                sell_deadline = time.time() + cfg.order_timeout

                while time.time() < sell_deadline:
                    order = self._query_order(sell_order_id)
                    status = order.get("status", "")
                    if status == "FILLED":
                        sell_result = order
                        break
                    if status in ("CANCELED", "EXPIRED", "REJECTED"):
                        break

                    # 持仓超时检查
                    held_seconds = time.time() - buy_time
                    if held_seconds >= cfg.position_timeout:
                        logger.warning("持仓超时 (%.0fs)，取消卖单并市价止损",
                                       held_seconds)
                        self._cancel_order(sell_order_id)
                        self._market_sell_all()
                        sell_result = None
                        break
                    time.sleep(0.5)

                if sell_result is None and time.time() >= sell_deadline:
                    # 超时未成交，取消并市价止损
                    self._cancel_order(sell_order_id)
                    self._market_sell_all()

                self.current_sell_order_id = None

                # ---- 统计本轮盈亏 ----
                if sell_result and sell_result.get("status") == "FILLED":
                    actual_sell_price = float(sell_result.get("price", sell_price))
                    round_pnl = (actual_sell_price - actual_buy_price) * cfg.trade_quantity
                    self.total_pnl += round_pnl
                    self.total_volume += cfg.trade_quantity * 2  # 一买一卖
                    self.completed_rounds += 1
                    if round_pnl >= 0:
                        self.winning_rounds += 1

                    # 通知风控
                    if self.risk_manager is not None:
                        self.risk_manager.record_trade(round_pnl)

                    # 每轮打印
                    print(
                        f"  第 {round_num:4d} 轮 | "
                        f"买 {actual_buy_price:.4f} → 卖 {actual_sell_price:.4f} | "
                        f"本轮 PnL: {round_pnl:+.4f} USDT | "
                        f"累计 PnL: {self.total_pnl:+.4f} USDT | "
                        f"成交量: {self.total_volume:.4f}"
                    )

                    # 每 10 轮打印阶段统计
                    if self.completed_rounds % 10 == 0:
                        self._print_stage_stats()

                time.sleep(cfg.cool_down)

        except KeyboardInterrupt:
            print("\n[中断] 收到退出信号，正在取消所有挂单...")
            self._cancel_all_open_orders()
            logger.info("用户中断，策略退出")

        finally:
            self._print_final_stats()

    # ------------------------------------------------------------------ #
    #  统计输出
    # ------------------------------------------------------------------ #

    def _print_stage_stats(self) -> None:
        """每 10 轮打印阶段统计"""
        win_rate = (self.winning_rounds / self.completed_rounds * 100
                    if self.completed_rounds else 0)
        avg_pnl = self.total_pnl / self.completed_rounds if self.completed_rounds else 0
        print(f"\n  --- 阶段统计 ({self.completed_rounds} 轮) ---")
        print(f"  累计 PnL: {self.total_pnl:+.4f} USDT | "
              f"平均每轮: {avg_pnl:+.6f} USDT | "
              f"胜率: {win_rate:.1f}%")
        print(f"  累计成交量: {self.total_volume:.6f} {self.config.symbol[:3]}\n")

    def _print_final_stats(self) -> None:
        """打印最终统计"""
        win_rate = (self.winning_rounds / self.completed_rounds * 100
                    if self.completed_rounds else 0)
        avg_pnl = self.total_pnl / self.completed_rounds if self.completed_rounds else 0
        print(f"\n{'='*55}")
        print(f"  Ping-Pong 策略最终统计")
        print(f"{'='*55}")
        print(f"  完成轮数:   {self.completed_rounds:>10}")
        print(f"  累计成交量: {self.total_volume:>12.6f} {self.config.symbol[:3]}")
        print(f"  累计盈亏:   {self.total_pnl:>+12.4f} USDT")
        print(f"  平均每轮:   {avg_pnl:>+12.6f} USDT")
        print(f"  胜率:       {win_rate:>11.1f}%")
        print(f"{'='*55}\n")
