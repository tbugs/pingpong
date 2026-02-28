# 全局配置文件

# ===== 币安 API 配置 =====
BASE_URL = "https://api.binance.com"
API_KEY = "YOUR_API_KEY_HERE"
API_SECRET = "YOUR_API_SECRET_HERE"

# ===== 回测默认参数 =====
DEFAULT_SYMBOL = "BTCUSDT"
DEFAULT_INTERVAL = "1h"
DEFAULT_START_DATE = "2024-01-01"
DEFAULT_END_DATE = "2024-12-31"

# ===== 交易参数 =====
INITIAL_CAPITAL = 10000.0       # 初始资金（USDT）
COMMISSION_RATE = 0.0           # 手续费率（0 = 0 Maker 手续费）
SLIPPAGE = 0.0001               # 滑点（0.01%）

# ===== 支持的交易对 =====
SUPPORTED_SYMBOLS = [
    "BTCUSDT",
    "ETHUSDT",
    "BNBUSDT",
    "SOLUSDT",
    "XRPUSDT",
]

# ===== 支持的 K 线周期 =====
SUPPORTED_INTERVALS = [
    "1m", "3m", "5m", "15m", "30m",
    "1h", "2h", "4h", "6h", "8h", "12h",
    "1d", "3d", "1w", "1M",
]

# ===== Ping-Pong 策略专属配置 =====
PING_PONG_SYMBOL = "BTCUSDT"
PING_PONG_QUANTITY = 0.001          # 每笔交易量（BTC）
PING_PONG_PRICE_OFFSET_TICKS = 0    # 价格偏移 tick 数（0 = 挂在买一/卖一）
PING_PONG_ORDER_TIMEOUT = 30        # 订单超时秒数
PING_PONG_MAX_ROUNDS = 1000         # 最大交易轮数
PING_PONG_COOL_DOWN = 0.5           # 每轮间隔秒数
PING_PONG_MAX_LOSS_PER_ROUND = 0.50 # 单轮最大允许亏损（USDT）
PING_PONG_TICK_SIZE = 0.01          # 最小价格变动单位
PING_PONG_POSITION_TIMEOUT = 120    # 持仓超时秒数
PING_PONG_EMERGENCY_STOP_LOSS = -50.0  # 累计亏损紧急停止阈值（USDT）

# ===== 数据持久化路径 =====
DATA_DIR = "data/cache"

# ===== 报告输出路径 =====
REPORT_DIR = "reports"
