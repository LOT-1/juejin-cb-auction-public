# coding=utf-8
"""01 进攻盘 · 多引擎（打板主引擎 + 趋势观察）v69

一句话：打板不是目的，只是高胜率窗口里的一个引擎。现在分三档：
  1) 高封板率、早板、封单厚：打板接力（主引擎，最多 2 只 18%）；
  2) 炸板低吸：默认关闭，只保留候选日志；需要 A/B 时用 BF_B=1 打开；
  3) 没 A+ 机会、情绪差、指数破位：空仓，不为了交易而交易。
A 引擎最多 2 只、约 36% 仓位；今天买、明天 09:35 兑现，不做死扛。

v79.4（2026-12-16 午间）：修 12-15 09:35 起整整两天没在交易的两个 bug。
1) v79.3 加日志节流时写了一个不存在的 `_sec()`（02 有、01 没有）——
   `_log_once('sent_gate', ...)` 在情绪闸第一次触发时直接 NameError，
   gm.callback 把异常吞掉后进程以 code=0 退出，runner 当正常结束。
   改用 time.time()（此处只用来算"距上次打印多少秒"，不需要日内秒）。
2) 跨日复位只 _save(**state) 合并写盘，昨天 14:55 落下的 algo/risk=True
   （以及 algo_at='14:55'）原样留到今天。runner 的 due_task 看到
   date==今天 且 algo==True 就认为"今天已跑完"——13:05 / 14:45 两个
   窗口全部跳过，进程盘中崩了也不会被重启。现在跨日时一并清掉
   algo / risk / algo_at。

v79.2（2026-12-14）：可用资金硬闸。12-14 上午 01 每 10 分钟挂一笔买单，10:02
起 6 笔全是废单，拒因 "委托冻结 172556 > 可用资金 82052"。根因：买单的
pending_meta 600 秒过期后被清掉，敞口模型看不见仍冻结在柜台的 17 万，按 18%
净值继续下单。现在 _buy 先读柜台 available/order_frozen：冻结额按 nav 折算进
敞口（与 pending 取 max，避免重复计），再用 "need <= available*0.98" 兜底，
不够就缩量、低于 2% 直接跳过。行为不变，只是不再把废单当成交机会。

v79（2026-12-11 凌晨）：单票 14%→18%。S5 关掉后 01 的真实敞口上限不是
MAX_TOTAL_EXPOSURE=0.80，而是 A 2 只×14% + S4 2 只×10% = 48%——总敞口那条线
从来没被碰到。既然 A 引擎审计是 +3.17%/笔、t=77、八年全正，压 14% 是当年
"接力期望偏弱"的旧假设，已经不成立。提到 18% 后 A 段 36%、合计 56%。
尾部要认：最坏情形（昨日 2-3 板、今日摸板后炸开、按涨停价成交）单笔 -11%，
18% 仓位就是单票 -2.0% 净值；生产代码有 `px < price*0.995 就不买` 的闸，
只吃小幅开板不接深炸，真实尾部远小于这个数。这是加杠杆，不是加 alpha——
01 真正的瓶颈是成交率，不是仓位，所以这一步只能线性放大，不能改变胜率。

v78（2026-12-11 凌晨）：关掉 S5 龙头首阴，三个引擎第一次被放到同一口径下审计。
- 口径：收盘买（封板时就是涨停价，与成交一致）、次日开盘卖、13bp 成本、
  剔除一字板与 <2 元与 20 日额<2000 万，样本 2019-01 至 2026-12。
- S5（昨日 3 板以上、今日 -5%~0 首阴、最低不破 0.94、成交>=5000 万）：
  338 笔，单笔 -2.55%，t=-11.5，胜率 24.6%，2019-2026 八年全负；
  加 -3% 止损也只回到 -1.94%。这是全系统里唯一一个期望显著为负还开着真单的引擎，关掉。
- S4 弱转强（昨日炸板、今日封住）：2,382 笔，+1.42%，t=15.0，八年全正，
  2026 年最弱（+0.77%）但没转负。保留。
- A 主引擎（2-3 板封住）：15,843 笔，+3.17%；只算换手板 +2.73%；
  八年全正（2019 +3.32% ~ 2026 +2.56%）。次日开盘卖优于次日收盘卖（+2.73% vs +1.98%）。
  注意：这是"成交了"的条件收益。2-3 板当天最终炸板的比例是 63.5%、封住 30.9%、
  一字板 5.6%；若在涨停价被成交于炸板日，单笔 -11.05%（胜率 2.9%）。
  生产代码有"现价低于参考价 0.5% 不买"的闸，实际只吃小幅开板，不接深炸，
  所以真实成交介于两者之间偏正。成交率必须靠实盘日志核对，不再靠回测假设。

v69 多引擎：打板主引擎 + 趋势观察。

v65 的三处升级（来自书系研究 + 全 A 回测）：
- 加沪深300 MA20 指数闸：指数跌破 MA20 超过 1% 才关闭新开仓；
  快引擎用短均线，不用 MA200/MA50 那种慢闸，避免把 2-3 板窗口整段错过。
  CANSLIM 无大盘滤网年化 2.42%，加 M200 后 18.09%；海龟55 从 -6.23% 到 12.92%。
- B 引擎默认关闭：O'Neil/Minervini 不买失败突破；此前拾贝研究里首板炸板
  5 日 -0.96%、超额 -0.50%，与"买强不买回踩"一致。B 只留作观察，不再下真单。
- 保留 5% 硬止损与 18% 单票：18%×5%=0.9% 组合风险，接近 Tharp 的 1% 上限；
  书里的 8%/20 日版本在 A 股是 18.09% 年化、-65% 回撤，不适合 100 万小账户。

v66 的两处升级（来自妙想 MCP 2026-12-08 复盘）：
- 宽度修复型普涨：涨停>=90、连板/涨停<=16%、最高板<=4、封板率>=75% 时，
  只给 3 只 16%，不按“进攻”档 4 只 18% 满仓；因为历史上这种“一日宽度、
  二日分化”的存量普涨，次日追高容易吃分歧。
- 盘前研究条：research/mx_regime_latest.json 的 trade_date 与当天一致且
  mode=caution 时，直接压到 3 只/16%/最多 5 只，并关闭 B 引擎。
  研究条缺失或日期不符则完全忽略，不改变原有逻辑。

v67 的三处升级（来自妙想 MCP 全样本 + 组合风险）：
- 同行业最多 2 只：12-08 机器人 24 只涨停占全场 22%，若按分数排序很容易
  4 只全压一个板块，次日板块一分歧就是组合级回撤；加行业上限比调仓位更有效。
- 极窄高度再降一档：连板/涨停<=12% 时从 3 只 16% 降到 3 只 15%、最多 4 只，  只有 12%-16% 才用 3 只 16%；宽度越假，越要留现金。
- 盘前研究条升级为 mx_preopen.py 自动生成：不再手写 JSON，MCP 直接算
  宽度、成交额变化、510300 MA20、转债温度与热门板块，盘前跑一次即可。

v68 的高频改造（上一轮重点）：
- 主循环从 30 秒降到 10 秒；温度 15 秒、入场 15 秒、风险 30 秒。
  打板买入仍然只在涨停价附近成交，但封板/炸板/持仓止损的发现速度提高 3 倍。
- 持仓报价改为一次批量快照（stock_snapshot），不再逐只 current；
  4 只持仓原来 4 次行情调用，现在 1 次，给 10 秒循环留出时间。
- 快照延迟超过 30 秒直接跳过止损/入场，避免拿收盘旧价或断线前旧价下单。

v69 的研究型升级（本轮重点）：
- 日亏熔断真正持久化：v68 触发后只写盘、没有改内存 state，下一轮 _risk
  仍读到 halt=False，可能在同一天重新开仓；现在 state['halt'] 同步置位。
- 加入盘中情绪拐点闸：记录当日涨停/封板率峰值，10:30 后若涨停数跌到峰值的
  60% 以下且封板率跌破 60%，或炸板数明显放大，停止新开仓，只留卖出。
- 20cm/30cm 首板不接：2024-2026 的实盘研究显示 20% 涨停首板炸板率超过 60%，
  次日平均溢价只有约 3.2%；首板只做 10% 主板主线，20cm 只做 2-3 板确认。
- 席位净卖否决更严格：研究显示 2025 年百强营业部净卖出后次日胜率>50% 的
  有 95 家，而净买入后>50% 的只有 24 家；净卖信号比净买信号可靠。
- 接每日学习闭环：evolution.py 用滚动 20-30 笔交易做贝叶斯收缩、盈亏比、
  回撤/波动缩放，参数最多 0.5~1.2 倍，样本不足不动。

v76 的低位闸（本轮，来自 GitHub 首板低开项目的复刻检验）：
- S3 加 60 日相对位置 <=0.5：7,877 个首板事件里，位置在下半区的次日开收
  +0.43%/胜率 51.1%，上半区 -0.30%/43.7%；按 0.2 分五档是从 +1.35% 单调
  降到 -0.24%，不是挑出来的单点。落到 S3 的缺口档（-3%~+3%），下半区
  +0.39%、触及 -3% 的比例 47%；上半区 -0.14%、56%。
- 阈值取 0.5 是那个 GitHub 项目的原值，不是我们在样本里往更窄调的结果
  （0.4 的样本是 +0.52%，但我们不用调出来的阈值）。
- 取不到 60 日高低点时放行，不因为数据问题把候选全掐死；每票每天只算一次。

为什么不是"看到涨停就追"：
- 东财涨停池的 fund/amount 是封单强度，zbc 是开板次数，fbt 是首封时间；
  这三个字段比涨幅更能区分"真封"和"烂板"。
- 只做 lbc 1~3：4 板以上接力盈亏比已经不适合 100 万小账户。
- 首板只留同板块>=3 只涨停的主线补位，不做杂毛首板。

回测（日线近似，收盘买/次日收盘卖，成本 0.2%）：
  打板 2019-2026 年化 12%~18%，最大回撤 -44%~-57%；2024 起样本外年化 48%~61%。
  这个数字不能当实盘预期：日线没有封单排队，买不买得到是另一回事。
  实盘用涨停池的封单/开板数据做二次过滤，成交率会明显低于回测。
"""
from __future__ import print_function, absolute_import, unicode_literals

import json
import math
import os
import sys
import time
from datetime import datetime

from gm.api import *

BASE = r'C:\Users\user\quant_sim'
if BASE not in sys.path:
    sys.path.insert(0, BASE)
try:
    import hot_money
except Exception:
    hot_money = None
try:
    import evolution
except Exception:
    evolution = None

ADAPT_CACHE = None
_INTRADAY = {'peak_zt': 0, 'peak_seal': 0.0, 'peak_streak': 0, 'phase': '早盘'}

ACCOUNT_ID = '00000012-0000-4000-8000-000000000012'
TAG = '**ST-v79.5'
_LOG_DIR = os.environ.get('BF01_LOG_DIR') or os.path.join(BASE, 'logs')   # 环境变量仅供测试隔离
FORCE_EXIT_FLAG = os.path.join(_LOG_DIR, 'cutover_01.force_exit')   # v22.2：迁移前强制清旧仓
STATE_PATH = os.path.join(_LOG_DIR, 'dp_state_01.json')
LOG_PATH = os.path.join(_LOG_DIR, 'dp_01.log')
RESET_STATE = os.path.join(_LOG_DIR, 'reset_capital_state.json')
CAP = 1000000.0
CAP_MODE = False
_API_POS_FAIL = False   # get_position 失败时，绝不能把“查不到”当成空仓

MAX_POS = 0          # v22.2：迁移至转债二号，旧 01 只清仓不再开新仓（S4 已被面板证伪）
MAX_TOTAL = 6        # 五模块合计最多 6 只
MAX_W = 0.18         # A 引擎单票上限（v79：14%→18%）
MAX_PER_SECTOR = 2   # 同一行业最多 2 只，避免单一主线过度集中
HOT_POS = 2
HOT_W = 0.16
COLD_POS = 1
COLD_W = 0.12
B_ENABLE = os.environ.get('BF_B', '0').strip().lower() in ('1', 'true', 'yes', 'on')
B_MAX_POS = 2
B_W = 0.08
B_STOP = -0.03
# v72 多情景模块：S3 首板回调 / S4 弱转强 / S5 龙头首阴
# 三块都只做“次日兑现”的 T+1 小仓，不跟 A 打板共用同一套止损。
S3_ENABLE = (os.environ.get('BF_S3') or '0').strip().lower() in ('1', 'true', 'yes', 'on')
S3_MAX_POS = 3
S3_W = 0.12          # S3 是唯一有样本外正期望的核心，仓位从 10% 提到 12%
S3_STOP = -0.03
S3_TAKE = 0.03
S3_W_MIN = 0.09       # 封板质量弱的 S3，单票降到 9%
S3_CROWD_N = 6        # 同一天首板回调候选>=6，说明是普跌后的群体修复
S3_CROWD_KEEP = 2     # 群体修复只做质量最高的 2 只，不摊 3 只
S3_START_HM = 14 * 60 + 25
S3_END_HM = 14 * 60 + 50
# v76 低位闸：首板当日的 60 日相对位置（0=区间最低，1=最高）必须 <= 0.5。
# 2026-06~12 的 7,877 个首板事件：位置<=50% 的次日开收 +0.43%、胜率 51.1%；
# >50% 的 -0.30%、43.7%；五档（0.2 一档）从 +1.35% 单调降到 -0.24%。
# 在 S3 的缺口档（-3%~+3%）里，<=50% 是 +0.39%/触损 47%，>50% 是 -0.14%/56%。
# 阈值取 0.5 是 GitHub 那套首板低开的原值，不是我们调出来的更窄阈值。
S3_RP_MAX = 0.5
S4_ENABLE = (os.environ.get('BF_S4') or '0').strip().lower() in ('1', 'true', 'yes', 'on')   # v22.2：生产口径 S4 面板证伪（-0.60%/笔、八年全负），默认关
S4_MAX_POS = 2
S4_W = 0.10
S4_STOP = -0.03
S4_TAKE = 0.03
S4_START_HM = 9 * 60 + 45
S4_END_HM = 10 * 60 + 30
S5_ENABLE = (os.environ.get('BF_S5') or '0').strip().lower() in ('1', 'true', 'yes', 'on')
S5_MAX_POS = 1
S5_W = 0.10
S5_STOP = -0.03
S5_TAKE = 0.03
S5_START_HM = 10 * 60 + 30
S5_END_HM = 14 * 60 + 30
MAX_TOTAL_EXPOSURE = 0.80   # 总暴露压到 80%，强制留 20% 现金应对隔日兑现
# 存量超限压缩：只处理隔日 A 仓，09:35 后、14:30 前把单票压回 14%。
# 603169/002456 是 v69 遗留，不压下来 v74 的总暴露会一直卡在 76%。
TRIM_START_HM = 9 * 60 + 35
TRIM_END_HM = 14 * 60 + 30
INDEX_SYMBOL = 'SHSE.510300'
INDEX_MA = 20
INDEX_BUFFER = -0.01
INDEX_SLOPE_MIN = -0.01
INDEX_GATE = os.environ.get('BF_INDEX', '1').strip().lower() not in ('0', 'false', 'no', 'off')
INDEX_GATE_SEC = 180
PREOPEN_FILE = (os.environ.get('MX_PREOPEN_FILE')
                or r'C:\Users\user\掘金\research\mx_regime_latest.json')  # 由 mx_preopen.py 生成，原挂在旧 BASE 下
REGIME_HOT = 65
REGIME_WARM = 50
REGIME_COOL = 35
BUY_CUTOFF_HM = 14 * 60 + 30
HARD_STOP_HM = 14 * 60 + 55
SELL_PREV_TO_HM = 9 * 60 + 55
PREV_STRONG_HOLD = 0.03    # 隔日高开/浮盈超过3%，不盲卖，转移动止盈
A_TRAIL_DIST = 0.020       # 从持仓最高点回撤2%才走
MODULE_EDGE_ENABLE = True  # v74：按模块近20笔真实盈亏做资金再分配
MODULE_EDGE_N = 20
MODULE_EDGE_MIN_N = 8
FAST_SECONDS = 10
TEMP_SECONDS = 15
ENTRY_SECONDS = 15
STALE_QUOTE_SEC = 30
RISK_SECONDS = 30
FAST_BEAT = os.path.join(BASE, 'logs', 'fast_beat_01.txt')
STOP_LOSS = -0.05
DAY_LOSS_LIMIT = 0.05
MIN_FUND = 5e7
MIN_AMOUNT = 1.5e8
MIN_LTSZ = 2e9
MAX_LTSZ = 3e10
MAX_FBT = 103000

_INDEX_CACHE = {'ts': 0.0, 'ok': True, 'detail': '未读取', 'px': 0.0, 'ma': 0.0}



def _log(msg):
    line = '{} {}'.format(datetime.now().strftime('%H:%M:%S'), msg)
    print(line, flush=True)
    try:
        with open(LOG_PATH, 'a', encoding='utf-8') as fh:
            fh.write(line + '\n')
    except Exception:
        pass


def _fast_beat():
    try:
        with open(FAST_BEAT + '.tmp', 'w', encoding='utf-8') as fh:
            fh.write(datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
        os.replace(FAST_BEAT + '.tmp', FAST_BEAT)
    except Exception:
        pass


def _load():
    try:
        with open(STATE_PATH, 'r', encoding='utf-8') as fh:
            return json.load(fh)
    except Exception:
        return {}


_STATE_MUTEX = []


def _mutex(name, wait_ms=4000):
    """跨进程命名互斥体。两个进程同时写同一份 state 时，先到先写，后到的排队。

    12-10 的 dp_state_01.json 一天出现 59 次 WinError 32，就是两个进程
    在抢同一个临时文件。互斥体只管写，不碰读，代价可以忽略。
    """
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, name)
        if not handle:
            return None
        if kernel32.WaitForSingleObject(handle, wait_ms) not in (0, 0x80):
            kernel32.CloseHandle(handle)
            return None
        return handle
    except Exception:
        return None


def _unmutex(handle):
    if not handle:
        return
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        kernel32.ReleaseMutex(handle)
        kernel32.CloseHandle(handle)
    except Exception:
        pass


def _save(**fields):
    handle = _mutex('gm_state_' + os.path.basename(STATE_PATH))
    try:
        # 读也要在锁里：先读后锁的写法下，另一个进程读完再写，会把这一笔的
        # trades/positions 整段覆盖掉。12-10 的 59 次写冲突里有一部分就是这个。
        data = _load()
        data.update(fields)
        os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
        tmp = STATE_PATH + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(data, fh, ensure_ascii=False)
        for i in range(8):
            try:
                os.replace(tmp, STATE_PATH)
                break
            except PermissionError:
                time.sleep(0.05 * (i + 1))
        else:
            raise PermissionError('状态文件连续 8 次被占用')
    except Exception as exc:
        try:
            os.remove(STATE_PATH + '.tmp')
        except Exception:
            pass
        _log('状态落盘失败 {}'.format(exc))
    finally:
        _unmutex(handle)


def _today():
    return datetime.now().strftime('%Y-%m-%d')


def _hm(now=None):
    now = now or datetime.now()
    return now.hour * 60 + now.minute


def _in_session(now=None):
    now = now or datetime.now()
    if now.weekday() >= 5:
        return False
    m = _hm(now)
    return (9 * 60 + 30 <= m <= 11 * 60 + 30) or (13 * 60 <= m <= 14 * 60 + 55)


def _trading_day():
    try:
        from trading_calendar import is_trading_day
        return is_trading_day(datetime.now().date())
    except Exception:
        return datetime.now().weekday() < 5


def _nav():
    try:
        return float(get_cash(account_id=ACCOUNT_ID).get('nav') or 0.0)
    except Exception:
        return 0.0


def _index_gate(force=False):
    """沪深300 MA50 指数闸：指数在 50 日线上方才允许新开仓。

    数据失败时 fail-open，避免因为一次 history_n 超时把整天交易停掉；
    失败原因会写进 detail，盘后可以回查。
    """
    now = time.time()
    if not force and now - _INDEX_CACHE['ts'] < INDEX_GATE_SEC:
        return bool(_INDEX_CACHE['ok']), _INDEX_CACHE['detail']
    ok, detail, px, ma = True, '', 0.0, 0.0
    try:
        import live_feed
        try:
            live_feed._gm()   # 复用数据层的 set_token，避免 history_n 报“无效 token”
        except Exception:
            pass
        from gm.api import history_n
        d = history_n(symbol=INDEX_SYMBOL, frequency='1d', count=INDEX_MA + 10,
                      fields='close,eob', df=True)
        if d is None or len(d) < INDEX_MA + 5:
            raise RuntimeError('日线不足 {} 根'.format(INDEX_MA + 5))
        closes = [float(x) for x in d['close'].values if x == x]
        ma = sum(closes[-INDEX_MA:]) / float(INDEX_MA)
        ma_prev = sum(closes[-INDEX_MA - 5:-5]) / float(INDEX_MA)
        slope = ma / ma_prev - 1.0 if ma_prev > 0 else 0.0
        px = closes[-1]
        try:
            import live_feed
            snap = live_feed.index_snapshot(INDEX_SYMBOL)
            if snap.get('price'):
                px = float(snap['price'])
        except Exception:
            pass
        ok = (px > ma * (1.0 + INDEX_BUFFER)) and (slope >= INDEX_SLOPE_MIN)
        detail = '沪深300 {:.2f} vs MA{} {:.2f}，MA5日斜率{:+.2%}'.format(
            px, INDEX_MA, ma, slope)
    except Exception as exc:
        ok = True
        detail = '指数数据失败，放行: {}'.format(exc)
    _INDEX_CACHE.update({'ts': now, 'ok': ok, 'detail': detail, 'px': px, 'ma': ma})
    return bool(ok), detail


def _reset_done():
    try:
        with open(RESET_STATE, 'r', encoding='utf-8') as fh:
            st = json.load(fh)
        return sum(1 for v in st.values() if isinstance(v, dict) and v.get('ok')) >= 2
    except Exception:
        return False


def _wait_reset():
    """09:30 的重置任务没跑完前，先不要下单，避免和出金抢现金。"""
    if _reset_done():
        return True
    deadline = 9 * 60 + 40
    while _hm() < deadline:
        _fast_beat()
        if _reset_done():
            _log('本金重置已完成，开始交易')
            return True
        time.sleep(5)
    _log('本金重置未确认，按 100 万上限交易')
    return False


def _cap_weight(weight):
    """重置未完成时，把仓位按 100 万本金折算，避免用 150 万满仓。"""
    nav = _nav()
    if nav <= 0 or not CAP_MODE or nav <= CAP:
        return weight
    return weight * CAP / nav


_POS_EMPTY = {'n': 0, 'since': 0.0, 'last_ok': 0.0}
_MISS = {}   # v79.1：逐标的清仓确认计数（替代'整户读空'守卫）


def _positions():
    """柜台持仓。空列表不等于空仓：12-10 的 13:32 与 14:47 两次，
    接口成功返回了空列表，策略把 5 只持仓全删了，模块标签也一起丢了。
    这里记下"连续空了几次、从什么时候开始空"，删除交给 _sync_state 判断。
    """
    global _API_POS_FAIL
    try:
        _API_POS_FAIL = False
        rows = get_position(account_id=ACCOUNT_ID) or []
        pos = {p['symbol']: p for p in rows}
    except Exception:
        _API_POS_FAIL = True
        pos = {}
    if pos:
        _POS_EMPTY.update({'n': 0, 'since': 0.0, 'last_ok': time.time()})
    else:
        if not _POS_EMPTY['n']:
            _POS_EMPTY['since'] = time.time()
        _POS_EMPTY['n'] += 1
    return pos


def _tick(symbol):
    try:
        rows = current(symbols=symbol)
        return rows[0] if rows else {}
    except Exception:
        return {}


def _px(symbol, pos=None):
    tick = _tick(symbol)
    if tick and tick.get('price'):
        return float(tick['price'])
    if pos:
        try:
            return float(pos.get('vwap') or 0)
        except Exception:
            pass
    return None


_RS_CACHE = {}


def _range_pos(symbol, px):
    """60 日相对位置：0=区间最低，1=最高。

    只用于 S3 的低位闸。取不到就返回 None，调用方按"不排除"处理——
    数据出问题宁可少一个过滤，也不能把候选全掐死。
    每天每只票只算一次，日内复用。
    """
    key = (symbol, _today())
    if key in _RS_CACHE:
        return _RS_CACHE[key]
    val = None
    try:
        import datetime as _dt
        from gm.api import history_n
        # 用昨天 15:00 作终点，把今天这根还没走完的日线排除在外
        end = (_dt.date.today() - _dt.timedelta(days=1)).strftime('%Y-%m-%d') + ' 15:00:00'
        df = history_n(symbol=symbol, frequency='1d', count=60,
                       end_time=end, fields='high,low', df=True)
        if df is not None and len(df) >= 30:
            hi = float(df['high'].max())
            lo = float(df['low'].min())
            if hi > lo > 0:
                val = (px - lo) / (hi - lo)
    except Exception:
        val = None
    _RS_CACHE[key] = val
    return val


def _fresh_px(symbol):
    """入场专用：行情快照超过 30 秒就不用，避免拿旧价追板/低吸。"""
    tick = _tick(symbol)
    if not tick or not tick.get('price'):
        return None
    try:
        import live_feed
        age = live_feed.quote_age(tick)
        if age is not None and age > STALE_QUOTE_SEC:
            return None
    except Exception:
        pass
    return float(tick['price'])


def _best_bid(symbol, pos=None):
    """卖一价：A 股卖出不能用低于跌停价的限价，否则会被柜台直接废单。"""
    tick = _tick(symbol)
    book = (tick or {}).get('quotes') or []
    if book:
        try:
            bid = float(book[0].get('bid_p') or 0)
            if bid > 0:
                return bid
        except Exception:
            pass
    return _px(symbol, pos)


def _sell(symbol, pos, reason, px=None, state=None):
    volume = float(pos.get('available') or 0)
    if volume <= 0:
        _log('{} 无可卖数量，跳过（T+1 或已挂单）'.format(symbol))
        return False
    # 同一只票的卖单在 30 秒内不要重复提交；等柜台回报/持仓变化。
    if state is not None:
        mark = (state.get('pending_sell') or {}).get(symbol) or {}
        if mark and time.time() - float(mark.get('ts') or 0) < 30:
            return False
    px = float(px or 0) or _px(symbol, pos)
    if not px:
        _log('{} 无价格，跳过卖出'.format(symbol))
        return False
    # 用买一价做限价，别用 px*0.94：603169 在 6.32 时 0.94 倍已跌破
    # 当日跌停价，委托被柜台废单，策略却误以为已经卖出。
    price = _best_bid(symbol, pos) or px
    # 直接用买一价，不再乘 0.999：在跌停边缘 0.1% 的让价就可能把委托打到跌停下方。
    price = round(float(price), 2)
    if price <= 0:
        return False
    try:
        order_target_percent(symbol=symbol, percent=0.0, order_type=OrderType_Limit,
                             position_side=PositionSide_Long, price=price, account=ACCOUNT_ID)
        _log('卖出委托 {} {} 股 参考价 {:.2f} 限价 {:.2f}（{}）'.format(
            symbol, int(volume), px, price, reason))
        if state is not None:
            state.setdefault('pending_sell', {})[symbol] = {
                'reason': reason, 'px': float(price), 'ts': time.time(),
                # 没有这个标记，_sync_state 会把"已报卖单"当成"还没报"，
                # 持仓消失后既不记账也不清理，估算记账那条路永远走不到。
                'submitted': True,
            }
            _save(pending_sell=state['pending_sell'])
        return True
    except Exception as exc:
        _log('卖出 {} 失败: {}'.format(symbol, exc))
        return False


def _created_date(pos):
    """持仓建立日期：用柜台 created_at，拿不到才退回今天。"""
    raw = str((pos or {}).get('created_at') or '')[:10]
    return raw if len(raw) == 10 and raw[0] == '2' else _today()


def _cancel_symbols(symbols):
    """v79.5.2：只撤指定标的的未完成委托（买单过期时用），返回撤单笔数；-1=接口异常。"""
    try:
        from gm.api import get_unfinished_orders_mm, order_cancel
        syms = set(symbols or [])
        if not syms:
            return 0
        rows, seen = [], set()
        for fn in (lambda: get_unfinished_orders_mm(account_id=ACCOUNT_ID) or [],
                   lambda: get_unfinished_orders() or []):
            try:
                got = fn()
            except Exception:
                continue
            for r in got or []:
                cid = str(r.get('cl_ord_id') or '')
                if not cid or cid in seen:
                    continue
                if str(r.get('account_id') or ACCOUNT_ID) != ACCOUNT_ID:
                    continue
                if str(r.get('symbol') or '') not in syms:
                    continue
                seen.add(cid)
                rows.append(r)
        if not rows:
            return 0
        order_cancel([{'cl_ord_id': r.get('cl_ord_id'), 'account_id': ACCOUNT_ID} for r in rows])
        time.sleep(1.0)
        return len(rows)
    except Exception as exc:
        _log('按标的撤单失败：{}'.format(exc))
        return -1


def _cancel_all_orders():
    """逐笔撤销账户未完成委托。

    gm 的 order_cancel_all() 走的是 context.accounts，实盘验证里对 09:46/09:56
    的 002338/002331 挂单没有生效；这里两条查询接口都问一遍（做市接口 + 普通接口），
    按 cl_ord_id 去重后逐笔撤，撤完再查一次，确保不会把“挂着”当成“买了”。
    """
    try:
        from gm.api import get_unfinished_orders_mm, order_cancel
        rows = []
        seen = set()
        for fn in (lambda: get_unfinished_orders_mm(account_id=ACCOUNT_ID) or [],
                   lambda: get_unfinished_orders() or []):
            try:
                got = fn()
            except Exception:
                continue
            for r in got:
                try:
                    cid = str(r.get('cl_ord_id') or '')
                    if cid and cid in seen:
                        continue
                    if str(r.get('account_id') or ACCOUNT_ID) != ACCOUNT_ID:
                        continue
                    if cid:
                        seen.add(cid)
                    rows.append(r)
                except Exception:
                    continue
        if not rows:
            return 0
        order_cancel([{'cl_ord_id': r.get('cl_ord_id'), 'account_id': ACCOUNT_ID}
                      for r in rows if r.get('cl_ord_id')])
        time.sleep(1.5)
        left = []
        for fn in (lambda: get_unfinished_orders_mm(account_id=ACCOUNT_ID) or [],
                   lambda: get_unfinished_orders() or []):
            try:
                left.extend(fn())
            except Exception:
                continue
        _log('撤单：提交 {} 笔，剩余 {} 笔'.format(len(rows), len(left)))
        return len(left)
    except Exception as exc:
        _log('逐笔撤单失败：{}'.format(exc))
        return -1


def _sync_state(state, pos=None):
    """把本地 state 和柜台持仓对齐，消灭“委托=成交”的假状态。

    - 新持仓：用柜台 vwap / created_at 建档；
    - 已有持仓：把 entry 更新为实际成交均价（603169 的 6.66 只是限价）；
    - 不在持仓里的旧 entry：超过 10 分钟仍没有持仓就删掉；
    - 交易记录：只由 _poll_fills 按成交回报写入，持仓消失不再直接记账。
    """
    pos = pos if pos is not None else _positions()
    if not pos:
        if _API_POS_FAIL:
            _log('柜台持仓查询失败，跳过状态对齐，避免误删本地持仓')
            return
        if _POS_EMPTY['n'] < 2:
            return
        if _POS_EMPTY['n'] >= 3 and time.time() - float(_POS_EMPTY.get('log_ts') or 0) > 300:
            # v79.5：账户真的空仓时这行会每 10 秒刷一次（12-16 下午刷了 1975 条，
            # 半天日志 1116 行全是它）。改成 5 分钟一条，只报异常不刷屏。
            _POS_EMPTY['log_ts'] = time.time()
            try:
                cash = get_cash(account_id=ACCOUNT_ID) or {}
                avail = cash.get('available')
            except Exception:
                avail = None
            _log('柜台连续 {} 次返回空持仓，不做清仓外推（净值 {:.0f} 可用 {}）'.format(
                _POS_EMPTY['n'], _nav(), avail))
        # v79.5.1 热修（12-18）：原来 n>=3 时这里直接 return —— 唯一持仓卖出成交、
        # 柜台真的空仓时，下面的清理分支永远走不到：本地 positions 卡在 603160、
        # _buy 被「柜台连续 N 次返回空持仓，暂停新开仓」永久拦截，
        # 12-18 09:36 卖出后到收盘全天空转（963 次拦截，0 笔新开仓）。
        # 现在不 return，继续往下：有已提交卖单的按卖单限价补记交易并清本地记录
        # （_sync_state 原有逻辑）；没有卖单的仍走 3 天保留的抖动保护，不会误删。
    entries = state.setdefault('positions', {})
    pending = state.setdefault('pending', {})
    pending_sell = state.setdefault('pending_sell', {})
    now = time.time()

    for sym, p in pos.items():
        vwap = float(p.get('vwap') or 0)
        if sym in entries:
            if vwap > 0:
                entries[sym]['entry'] = vwap
            entries[sym].setdefault('date', _created_date(p))
        else:
            meta = (state.get('pending_meta') or {}).pop(sym, {}) or {}
            entries[sym] = {
                'entry': vwap or float(p.get('price') or 0),
                'date': _created_date(p),
                'module': str(meta.get('module') or 'A'),
                'stop': float(meta.get('stop') if meta.get('stop') is not None else STOP_LOSS),
                'take': float(meta.get('take') if meta.get('take') is not None else 0.0),
                'ts': time.time(),
                'reason': str(meta.get('reason') or '柜台持仓同步'),
                'sector': str(meta.get('sector') or ''),
            }
        pending.pop(sym, None)
        (state.get('pending_meta') or {}).pop(sym, None)

    for sym in list(entries):
        if sym in pos:
            continue
        entry = entries.get(sym) or {}
        mark = pending_sell.get(sym) or {}
        ptime = float(pending.get(sym) or 0)
        if ptime and now - ptime < 600:
            continue
        # 刚建立的 entry 至少保留 10 分钟：一次空仓查询（token/柜台抖动）
        # 不能把仍在柜台里的持仓记录直接抹掉。
        if now - float(entry.get('ts') or 0) < 600:
            continue
        if not mark.get('submitted'):
            # 没有卖单，持仓却不见了：12-10 两次全仓“消失”，都是接口抖动。
            # 保留记录，满 3 个交易日仍未出现才清掉，标签不能丢。
            age_days = (now - float(entry.get('ts') or now)) / 86400.0
            if age_days > 3:
                entries.pop(sym, None)
                (state.get('pending_meta') or {}).pop(sym, None)
                _log('{} 连续 3 天未在柜台出现，清掉本地记录'.format(sym))
            elif now - float(entry.get('stale_at') or 0) > 600:
                entry['stale_at'] = now
                _log('{} 柜台未返回但今日无卖单，保留本地持仓（疑似查询抖动）'.format(sym))
            continue
        # 有卖单、持仓消失：先等成交回报；20 秒仍无回报，按卖单限价记一笔估算成交，
        # 否则 trades 永远是 0，模块胜率、学习闭环全部失灵。
        if now - float(mark.get('ts') or 0) < 20:
            continue
        px = float(mark.get('px') or 0)
        if px > 0:
            _record_trade(state, sym, entry, px,
                          '{}（无回报·按限价估算）'.format(mark.get('reason') or '卖出'))
            _log('{} 持仓消失且无成交回报，按卖单限价 {:.3f} 记入交易'.format(sym, px))
        pending.pop(sym, None)
        pending_sell.pop(sym, None)
        entries.pop(sym, None)
        (state.get('pending_meta') or {}).pop(sym, None)
        _log('{} 持仓消失且今日有卖单，清掉本地记录'.format(sym))

    # 卖单超过 90 秒仍未成交：清掉 pending_sell，允许风控重试，
    # 避免一次废单把一只票永久锁在“已挂卖”状态。
    for sym, mark in list(pending_sell.items()):
        if sym in pos and now - float(mark.get('ts') or 0) > 90:
            pending_sell.pop(sym, None)
            _log('{} 卖单 90 秒未成交，清掉 pending_sell 以便重试'.format(sym))

    # v79.5.2（12-18）：600 秒仍未成交的挂单，先撤掉柜台上的那笔未完成委托，再清 pending。
    # 原来只清本地不撤单 —— 柜台那笔还挂着继续冻资金，策略 10 分钟后以为“没挂单”又下同一只
    # （10:23 对 002045 重复挂单，3 笔未完成委托冻结 476,381 元 = 51% 净值，敞口闸把后续全拦）；
    # 撤单接口异常时保留 pending，让敞口模型与柜台冻结保持一致。
    expired = [s for s in list(pending)
               if s not in pos and now - float(pending.get(s) or 0) > 600]
    if expired:
        n_cancel = _cancel_symbols(expired)
        for sym in expired:
            if n_cancel < 0:
                continue
            pending.pop(sym, None)
            (state.get('pending_meta') or {}).pop(sym, None)
        _log('挂单超过 600 秒未成交，撤单 {}：{}'.format(
            (str(n_cancel) + ' 笔') if n_cancel >= 0 else '接口失败，保留 pending 下轮再撤',
            ' '.join(expired)))
    # pending_meta 只应存在于“挂单中”；成交/撤单/卖出后一律清掉。
    for sym in list(state.get('pending_meta') or {}):
        if sym not in pending and sym not in pos and sym not in entries:
            (state.get('pending_meta') or {}).pop(sym, None)

    _save(positions=entries, pending=pending, pending_sell=pending_sell,
          pending_meta=state.get('pending_meta', {}))


def _module_scale(state, module):
    """v74：模块级滚动edge。连续亏损的模块自动降仓/停用，不靠主观判断。"""
    if not MODULE_EDGE_ENABLE or state is None:
        return 1.0
    try:
        tr = [t for t in (state.get('trades') or []) if str(t.get('module') or '') == module]
        if len(tr) < MODULE_EDGE_MIN_N:
            return 1.0
        last = tr[-MODULE_EDGE_N:]
        avg = sum(float(t.get('ret') or 0.0) for t in last) / float(len(last))
        if avg <= -0.005:
            return 0.0
        if avg <= 0.0:
            return 0.5
        return 1.0
    except Exception:
        return 1.0


def _buy(symbol, weight, limit_price, state=None, module='A', entry_px=None, stop=None, reason=''):
    try:
        scale = _module_scale(state, module) if module in ('S3', 'S4', 'S5') else 1.0
        if scale <= 0:
            _log('模块 {} 近{}笔滚动edge为负，暂停新开 {}'.format(module, MODULE_EDGE_N, symbol))
            return False
        if scale < 0.999:
            _log('模块 {} 滚动edge偏弱，仓位乘 {:.0%}：{}'.format(module, scale, symbol))
            weight = float(weight) * scale
        pos_now = _positions()
        if _API_POS_FAIL:
            _log('柜台持仓查询失败，拒绝新开仓 {}'.format(symbol))
            return False
        # 接口成功返回空列表时，pos_now 也是空的，order_target_percent 会按“从零开始”
        # 再买一次 10%——12-10 的 603040 被买了三次就是这么来的。
        if state is not None and _POS_EMPTY['n'] >= 2 and state.get('positions'):
            _log('柜台连续 {} 次返回空持仓，暂停新开仓 {}'.format(_POS_EMPTY['n'], symbol))
            return False
        if state is not None and (len(pos_now) + len(state.get('pending', {}))) >= MAX_TOTAL:
            _log('总持仓/挂单已达上限 {}，跳过 {}'.format(MAX_TOTAL, symbol))
            return False
        nav = _nav()
        if nav <= 0:
            _log('净值查询失败，拒绝新开仓 {}'.format(symbol))
            return False
        # v79.5.4（12-18）：旧单挂满 600 秒后的「先撤再重挂」从下单前挪到现金校验之前 ——
        # 原来撤单发生在 get_cash 之后：若旧单还冻着资金，avail 是撤单前的旧值，
        # 会误判「可用资金不足」缩量/跳过；且撤单接口失败(-1)时仍照旧下单会叠出第二笔。
        # 现在：先撤旧单（撤完 sleep 1s 冻结已释放）→ 再读现金；撤单接口失败直接放弃本轮重挂。
        if state is not None:
            _pt = float((state.get('pending') or {}).get(symbol) or 0)
            if _pt and time.time() - _pt >= 600:
                _n_old = _cancel_symbols([symbol])
                _log('{} 旧买单挂满 600 秒，先撤 {} 笔再重挂'.format(
                    symbol, _n_old if _n_old >= 0 else '失败'))
                if _n_old < 0:
                    _log('{} 旧买单撤单接口失败，本轮不重挂（保留 pending 下轮再撤）'.format(symbol))
                    return False
        # v79.2：柜台"可用资金/冻结"硬闸。12-14 上午 01 每 10 分钟挂一笔买单，
        # 10:02 起 6 笔全是废单，拒因 "委托冻结 172556 > 可用资金 82052"。
        # 根因是 pending_meta 600 秒过期后被清掉，敞口模型看不见仍冻结在柜台的买单，
        # 按 18% 净值继续下单。这里直接用柜台的 available / order_frozen 兜底。
        avail = None
        frozen = 0.0
        try:
            cash = get_cash(account_id=ACCOUNT_ID) or {}
            avail = float(cash.get('available') or 0)
            frozen = float(cash.get('order_frozen') or 0)
        except Exception:
            avail = None
        if nav > 0:
            mv = 0.0
            try:
                mv = sum(float(p.get('market_value') or 0) for p in pos_now.values())
            except Exception:
                mv = 0.0
            pending_w = 0.0
            try:
                pending_w = sum(float(m.get('weight') or 0)
                                for m in (state.get('pending_meta') or {}).values())
            except Exception:
                pending_w = 0.0
            frozen_w = frozen / nav
            used_w = max(pending_w, frozen_w)
            if mv / nav + used_w + float(weight) > MAX_TOTAL_EXPOSURE + 1e-6:
                _log('总仓位 {:.0%}+挂单/冻结{:.0%}+本笔{:.0%} 超过 {:.0%}，跳过 {}'.format(
                    mv / nav, used_w, float(weight), MAX_TOTAL_EXPOSURE, symbol))
                return False
        pct = _cap_weight(weight)
        if avail is not None:
            cur_mv = 0.0
            try:
                cur_mv = float((pos_now.get(symbol) or {}).get('market_value') or 0)
            except Exception:
                cur_mv = 0.0
            need = max(0.0, pct * nav - cur_mv)
            if need > avail * 0.98:
                afford = (cur_mv + avail * 0.98) / nav if nav > 0 else 0.0
                if afford < 0.02:
                    _log('可用资金 {:.0f} 不足（本笔需 {:.0f}），跳过 {}'.format(avail, need, symbol))
                    return False
                _log('可用资金 {:.0f} 只够 {:.1%}（原目标 {:.1%}），缩量买入 {}'.format(
                    avail, afford, pct, symbol))
                pct = _cap_weight(afford)
        order_target_percent(symbol=symbol, percent=pct,
                             order_type=OrderType_Limit,
                             position_side=PositionSide_Long, price=round(limit_price, 2),
                             account=ACCOUNT_ID)
        _log('买入 {} {} 目标 {:.0%} 限价 {:.2f}（{}）'.format(
            module, symbol, pct, limit_price, reason))
        if state is not None:
            # 只记 pending，不写 positions。成交后由 _sync_state 建档，
            # 杜绝“报单=持仓”导致当天新仓被策略自己卖掉。
            state.setdefault('pending', {})[symbol] = time.time()
            state.setdefault('pending_meta', {})[symbol] = {
                'module': module, 'stop': float(stop if stop is not None else STOP_LOSS),
                'take': 0.0, 'reason': reason, 'weight': float(weight),
            }
            _save(pending=state['pending'], pending_meta=state['pending_meta'])
        return True
    except Exception as exc:
        _log('买入 {} 失败: {}'.format(symbol, exc))
        return False


def _regime_score(temp):
    """0-100 的短线情绪分：涨停数、封板率、连板、炸板、晋级数。"""
    zt = float(temp.get('zt') or 0)
    seal = float(temp.get('seal_rate') or 0)
    streak = float(temp.get('max_streak') or 0)
    open_board = float(temp.get('open_board') or 0)
    lianban = float(temp.get('lianban') or 0)
    score = (40.0 * min(zt / 150.0, 1.0)
             + 25.0 * min(max(seal, 0.0), 1.0)
             + 15.0 * min(streak / 8.0, 1.0)
             + 10.0 * (1.0 - min(open_board / 80.0, 1.0))
             + 10.0 * min(lianban / 20.0, 1.0))
    if streak >= 9 or open_board >= 60:
        score -= 10.0   # 高度/炸板同时极端，往往是派发段
    return max(0.0, min(100.0, score))


def _preopen_overlay():
    """读取妙想研究生成的盘前状态条；只对 trade_date 当天生效，缺失则忽略。"""
    try:
        with open(PREOPEN_FILE, 'r', encoding='utf-8') as fh:
            data = json.load(fh)
        if str(data.get('trade_date') or '') != _today():
            return {}
        if str(data.get('mode') or '').lower() not in ('caution', 'risk_off'):
            return {}
        return data
    except Exception:
        return {}


def _adaptive():
    """读取 evolution.py 的次日自适应参数；样本不足/未到期时返回空。"""
    global ADAPT_CACHE
    if ADAPT_CACHE is None:
        try:
            ADAPT_CACHE = evolution.load('01') if evolution is not None else {}
        except Exception:
            ADAPT_CACHE = {}
    return ADAPT_CACHE


def _apply_adaptive(budget):
    """把学习层参数叠加到情绪预算上；只收紧，不在盘中临时放宽。"""
    a = _adaptive()
    if not a or not budget.get('active'):
        return budget
    out = dict(budget)
    try:
        scale = float(a.get('risk_scalar') or 1.0)
        module_scale = float((a.get('module_scale') or {}).get('A') or 1.0)
        cap_pos = int(a.get('max_pos') or out.get('max_pos') or 0)
        cap_w = float(a.get('max_w') or out.get('weight') or 0.0)
        if cap_pos > 0:
            out['max_pos'] = min(int(out.get('max_pos') or cap_pos), cap_pos)
            out['max_total'] = min(int(out.get('max_total') or 0) or cap_pos + 2,
                                  out['max_pos'] + 2)
        if cap_w > 0:
            out['weight'] = min(float(out.get('weight') or 0.0) * module_scale, cap_w)
        if str(a.get('mode') or '') == 'defensive':
            out['b'] = False
            out['b_w'] = 0.0
        if scale < 0.999 or module_scale < 0.999:
            out['label'] = '{}+学习{:.0%}/模块{:.0%}'.format(
                out.get('label', ''), scale, module_scale)
        out['adaptive'] = a
    except Exception:
        return budget
    return out


def _intraday_guard(temp):
    """盘中情绪拐点：涨停峰值回落 + 封板率走弱 + 炸板放大 -> 停新开。"""
    zt = float(temp.get('zt') or 0)
    seal = float(temp.get('seal_rate') or 0)
    zb = float(temp.get('zb') or 0)
    streak = float(temp.get('max_streak') or 0)
    if zt > _INTRADAY['peak_zt']:
        _INTRADAY['peak_zt'] = zt
    if seal > _INTRADAY['peak_seal']:
        _INTRADAY['peak_seal'] = seal
    if streak > _INTRADAY['peak_streak']:
        _INTRADAY['peak_streak'] = streak
    if _hm() < 10 * 60 + 30:
        _INTRADAY['phase'] = '早盘'
        return {'ok': True, 'scale': 1.0, 'label': '早盘'}
    peak = _INTRADAY['peak_zt']
    if peak >= 70 and zt < peak * 0.60 and seal < 0.60:
        _INTRADAY['phase'] = '退潮'
        return {'ok': False, 'scale': 0.0,
                'label': '涨停从{}降到{}、封板{:.0%}'.format(int(peak), int(zt), seal)}
    if peak >= 60 and zb >= max(40.0, peak * 0.50) and seal < 0.55:
        _INTRADAY['phase'] = '炸板潮'
        return {'ok': False, 'scale': 0.0,
                'label': '炸板{}、封板{:.0%}'.format(int(zb), seal)}
    if _INTRADAY['peak_streak'] >= 8 and zt < peak * 0.80 and seal < 0.62:
        _INTRADAY['phase'] = '高度退潮'
        return {'ok': False, 'scale': 0.0,
                'label': '最高{}板后涨停收缩'.format(int(_INTRADAY['peak_streak']))}
    _INTRADAY['phase'] = '延续' if zt >= peak * 0.80 else '分化'
    return {'ok': True, 'scale': 1.0 if zt >= peak * 0.80 else 0.85,
            'label': _INTRADAY['phase']}


def _wide_board(symbol):
    s = str(symbol or '')
    return s.startswith(('SZSE.300', 'SHSE.688', 'BJSE.'))


def _budget_core(temp):
    """把情绪分翻译成仓位预算；不是每天都必须满仓。"""
    score = _regime_score(temp)
    zt = float(temp.get('zt') or 0)
    seal = float(temp.get('seal_rate') or 0)
    if INDEX_GATE:
        idx_ok, idx_detail = _index_gate()
        if not idx_ok:
            return {'active': False, 'score': score, 'max_pos': 0, 'max_total': 0,
                    'weight': 0.0, 'b': False, 'b_w': 0.0,
                    'label': '指数闸关', 'index_detail': idx_detail}
    if zt < 25 or seal < 0.55:
        return {'active': False, 'score': score, 'max_pos': 0, 'max_total': 0,
                'weight': 0.0, 'b': False, 'b_w': 0.0, 'label': '冰点'}
    overlay = _preopen_overlay()
    if overlay:
        return {'active': True, 'score': score,
                'max_pos': int(overlay.get('max_pos') or 3),
                'max_total': int(overlay.get('max_total') or 5),
                'weight': float(overlay.get('weight') or 0.16),
                'b': False, 'b_w': 0.0,
                'label': str(overlay.get('label') or '修复次日')}
    # 宽度修复型普涨：涨停很多、但连板/高度没起来，次日容易分化。
    # 只给 3 只 16%，保留首板主线补位，不按 Height 扩散满仓。
    lianban = float(temp.get('lianban') or 0)
    streak = float(temp.get('max_streak') or 0)
    width_only = (zt >= 90 and lianban > 0 and lianban / max(zt, 1.0) <= 0.16
                  and streak <= 4 and seal >= 0.75)
    if width_only and score >= REGIME_WARM:
        edge = lianban / max(zt, 1.0)
        if edge <= 0.12:
            return {'active': True, 'score': score, 'max_pos': 3, 'max_total': 4,
                    'weight': 0.15, 'b': False, 'b_w': 0.0, 'label': '极窄高度'}
        return {'active': True, 'score': score, 'max_pos': 3, 'max_total': 5,
                'weight': 0.16, 'b': False, 'b_w': 0.0, 'label': '宽度修复'}
    if score >= REGIME_HOT:
        return {'active': True, 'score': score, 'max_pos': 4, 'max_total': 6,
                'weight': 0.18, 'b': bool(B_ENABLE), 'b_w': 0.08, 'label': '进攻'}
    if score >= REGIME_WARM:
        return {'active': True, 'score': score, 'max_pos': 3, 'max_total': 5,
                'weight': 0.18, 'b': bool(B_ENABLE), 'b_w': 0.08, 'label': '偏暖'}
    if score >= REGIME_COOL:
        return {'active': True, 'score': score, 'max_pos': 2, 'max_total': 3,
                'weight': 0.15, 'b': False, 'b_w': 0.0, 'label': '偏冷'}
    return {'active': False, 'score': score, 'max_pos': 0, 'max_total': 0,
            'weight': 0.0, 'b': False, 'b_w': 0.0, 'label': '空仓'}


MIN_LBC = 2
MAINLINE_FIRST_MIN = 3


def _budget(temp):
    return _apply_adaptive(_budget_core(temp))


def _candidates(temp):
    zt = temp.get('zt_df')
    if zt is None or not len(zt):
        return []
    df = zt.copy()
    df = df[~df['name'].astype(str).str.contains('ST|退', regex=True, na=False)]
    sec_cnt = zt.groupby('hybk').size().to_dict()
    df['sec_cnt'] = df['hybk'].map(sec_cnt).fillna(0)
    # S1 首板封板不追：A 引擎只做 2-3 板主线确认；首板改由 S3 回调模块做。
    df = df[(df['lbc'] >= MIN_LBC) & (df['lbc'] <= 3)]
    df = df[df['fund'].fillna(0) >= MIN_FUND]
    df = df[df['amount'].fillna(0) >= MIN_AMOUNT]
    df = df[(df['ltsz'].fillna(0) >= MIN_LTSZ) & (df['ltsz'].fillna(0) <= MAX_LTSZ)]
    df = df[(df['price'] >= 3) & (df['price'] <= 60)]
    df = df[df['fbt'].fillna(999999) <= MAX_FBT]
    df = df[(df['zbc'].fillna(0) == 0) | ((df['lbc'] >= 2) & (df['zbc'].fillna(0) <= 1))]
    if not len(df):
        return []
    sec_fund = zt.groupby('hybk')['fund'].sum().to_dict()
    df['sec_fund'] = df['hybk'].map(sec_fund).fillna(0)
    df['seal'] = df['fund'] / df['amount'].clip(lower=1)
    df['sec_score'] = (0.6 * (df['sec_cnt'].clip(upper=10) / 10.0)
                       + 0.4 * (df['sec_fund'].clip(upper=1e9) / 1e9))
    df['score'] = (0.35 * df['seal'].clip(upper=2.0)
                   + 0.20 * df['lbc']
                   + 0.15 * (df['fbt'] <= 100000).astype(float)
                   + 0.10 * (df['ltsz'] <= 1e10).astype(float)
                   + 0.20 * df['sec_score'])
    rows = []
    for _, r in df.sort_values('score', ascending=False).iterrows():
        # 20cm/30cm 首板炸板率显著高于 10cm 主板；首板只做主板主线。
        if _wide_board(r['symbol']) and int(r['lbc']) == 1:
            continue
        seat = hot_money.score(r['symbol']) if hot_money is not None else {
            'adj': 0.0, 'veto': False, 'label': '无席位模块'}
        if seat.get('veto'):
            continue
        adj = float(seat.get('adj') or 0.0)
        rows.append({
            'symbol': r['symbol'], 'name': r['name'], 'price': float(r['price']),
            'lbc': int(r['lbc']), 'fund': float(r['fund']), 'amount': float(r['amount']),
            'score': max(0.0, float(r['score']) + adj),
            'base_score': float(r['score']),
            'fbt': int(r['fbt']), 'zbc': int(r['zbc']),
            'sector': str(r['hybk']), 'sec_cnt': int(r['sec_cnt']),
            'wide': _wide_board(r['symbol']),
            'seat': seat.get('label', ''), 'seat_adj': adj,
        })
    return rows


def _candidates_b(temp):
    """炸板龙头低吸候选：主线板块 + 开过板 + 成交够大 + 价格不过高。"""
    zb = temp.get('zb_df')
    if zb is None or not len(zb):
        return []
    zt = temp.get('zt_df')
    sec_cnt = {}
    if zt is not None and len(zt):
        sec_cnt = zt.groupby('hybk').size().to_dict()
    top_sec = set(sorted(sec_cnt, key=sec_cnt.get, reverse=True)[:5])
    df = zb.copy()
    df = df[~df['name'].astype(str).str.contains('ST|退', regex=True, na=False)]
    df = df[df['amount'].fillna(0) >= 1e8]
    df = df[(df['ltsz'].fillna(0) >= MIN_LTSZ) & (df['ltsz'].fillna(0) <= MAX_LTSZ)]
    df = df[(df['price'] >= 3) & (df['price'] <= 60)]
    df = df[(df['zdp'].fillna(0) >= -4) & (df['zdp'].fillna(0) <= 3)]
    df = df[df['zbc'].fillna(0) >= 1]
    if top_sec:
        df = df[df['hybk'].isin(top_sec)]
    if not len(df):
        return []
    df['sec_cnt'] = df['hybk'].map(sec_cnt).fillna(0)
    df['score'] = (0.50 * df['sec_cnt'].clip(upper=12)
                   + 0.30 * df['zbc'].clip(upper=3)
                   + 0.20 * (df['amount'] / 1e8).clip(upper=10))
    rows = []
    for _, r in df.sort_values('score', ascending=False).iterrows():
        rows.append({
            'symbol': r['symbol'], 'name': r['name'], 'price': float(r['price']),
            'hybk': str(r['hybk']), 'amount': float(r['amount']),
            'zbc': int(r['zbc']), 'zdp': float(r['zdp']), 'score': float(r['score']),
        })
    return rows


def _record_trade(state, symbol, entry, exit_px, reason):
    try:
        cost = float(entry.get('entry') or 0)
        if cost <= 0 or not exit_px:
            return
        trades = state.setdefault('trades', [])
        trades.append({
            'date': _today(), 'symbol': symbol, 'module': entry.get('module', 'A'),
            'entry': cost, 'exit': float(exit_px), 'ret': float(exit_px) / cost - 1.0,
            'reason': reason, 'name': entry.get('name', ''),
        })
        del trades[:-500]
        _save(trades=trades)
    except Exception as exc:
        _log('记录交易失败 {}'.format(exc))


def _poll_fills(state):
    """成交回报：按标的聚合当天全部卖出成交，持仓确实消失后只记一笔。

    旧版逐条回报记一笔：50,200 股拆成 28,000 + 22,200 两次成交，
    被记成两笔各 +0.39%，合计 +0.78%，是真实收益的两倍。同标的的分笔
    成交必须加权平均成一笔，且要等持仓真正清零才落账。
    """
    try:
        rows = get_execution_reports() or []
    except Exception as exc:
        _log('成交回报查询失败：{}'.format(exc))
        return
    today = _today()
    agg = {}
    for r in rows:
        try:
            if str(r.get('account_id') or '') != ACCOUNT_ID:
                continue
            et = r.get('exec_type')
            if et not in (ExecType_Trade, 'Trade', 'ExecType_Trade', 15):
                continue
            if int(r.get('side') or 0) != OrderSide_Sell:
                continue
            vol = float(r.get('volume') or 0)
            px = float(r.get('price') or 0)
            if vol <= 0 or px <= 0:
                continue
            raw_date = str(r.get('created_at') or '')[:10]
            if raw_date and raw_date != today:
                continue
            sym = str(r.get('symbol') or '')
            a = agg.setdefault(sym, {'vol': 0.0, 'amt': 0.0})
            a['vol'] += vol
            a['amt'] += vol * px
        except Exception as exc:
            _log('成交回报解析失败：{}'.format(exc))
    if not agg:
        return
    pos = _positions()
    if _API_POS_FAIL:
        return
    # v79.1：原守卫是"整个账户连续两次读空"，等于账户里只要还有别的票，
    # 任何一笔卖出成交都永远记不上账（12-11 SZSE.002339 就是这么丢的）。
    # 改成逐标的确认：同一标的连续两次读不到，才认为它真的清仓了。
    for _s in agg:
        if _s in pos:
            _MISS[_s] = 0
        else:
            _MISS[_s] = _MISS.get(_s, 0) + 1
    entries = state.get('positions') or {}
    changed = False
    for sym, a in agg.items():
        if sym in pos:
            continue          # 还没卖完，等下一轮把剩余成交并进来
        if _MISS.get(sym, 0) < 2:
            continue          # 单次空读不作数，同一标的要连续两次读不到
        entry = entries.get(sym) or {}
        cost = float(entry.get('entry') or 0)
        if cost <= 0:
            continue
        px = a['amt'] / a['vol']
        mark = (state.get('pending_sell') or {}).get(sym) or {}
        reason = str(mark.get('reason') or '成交回报')
        _record_trade(state, sym, entry, px, reason)
        entries.pop(sym, None)
        state.setdefault('pending_sell', {}).pop(sym, None)
        _MISS.pop(sym, None)
        _log('成交回报 卖出 {} {:.0f} 张@{:.3f}（{}），按一笔记入交易'.format(
            sym, a['vol'], px, reason))
        changed = True
    if changed:
        _save(positions=entries, pending_sell=state.get('pending_sell') or {})


def _trim_overweight(state, quotes=None):
    """存量超限压缩：只处理隔日 A 仓，把单票压回 MAX_W。

    v69 留下的 603169/002456 都远超 v74 的 14% 单票上限。v74 不会主动
    压缩存量，明天总暴露 76% 再加一笔新仓就超过 80%，A 引擎会被直接
    锁死。这里把超出上限的部分按买一价卖出，今日新仓受 T+1 约束不碰。
    """
    import live_feed
    quotes = quotes or {}
    pos = _positions()
    if _API_POS_FAIL or not pos:
        return
    nav = _nav()
    if nav <= 0:
        return
    hm = _hm()
    if hm < TRIM_START_HM or hm > TRIM_END_HM:
        return
    entries = state.get('positions', {})
    mark = state.setdefault('trim', {'date': _today(), 'done': {}})
    if str(mark.get('date') or '') != _today():
        mark = {'date': _today(), 'done': {}}
        state['trim'] = mark
    done = mark.setdefault('done', {})
    for sym, p in list(pos.items()):
        entry = entries.get(sym, {})
        if str(entry.get('module') or 'A') != 'A':
            continue
        if (entry.get('date') or _created_date(p)) == _today():
            continue
        if float(p.get('available') or 0) <= 0:
            continue
        if sym in (state.get('pending_sell') or {}):
            continue
        prev = done.get(sym)
        if isinstance(prev, dict):
            # 报单成功不等于成交：5 分钟内不重复报，超过 5 分钟仍超限则重试，最多 3 次。
            if time.time() - float(prev.get('at') or 0) < 300:
                continue
            if int(prev.get('tx') or 0) >= 3:
                continue
        elif prev == _today():
            continue
        mv = float(p.get('market_value') or 0)
        if mv <= 0:
            continue
        excess = mv - nav * MAX_W
        if excess <= nav * 0.005:
            continue
        q = quotes.get(sym) or {}
        age = live_feed.quote_age(q)
        if age is not None and age > STALE_QUOTE_SEC:
            continue
        px = float(q.get('price') or 0) or _px(sym, p)
        if not px:
            continue
        avail = int(float(p.get('available') or 0) / 100) * 100
        sell_qty = int((excess / px) / 100) * 100
        sell_qty = min(sell_qty, avail)
        if sell_qty < 100:
            continue
        volume = int(float(p.get('volume') or 0) / 100) * 100
        target = max(0, volume - sell_qty)
        price = round(float(_best_bid(sym, p) or px), 2)
        if price <= 0:
            continue
        try:
            order_target_volume(symbol=sym, volume=target,
                                position_side=PositionSide_Long,
                                order_type=OrderType_Limit, price=price,
                                account=ACCOUNT_ID)
            state.setdefault('pending_sell', {})[sym] = {
                'reason': '存量超限压缩', 'px': price, 'ts': time.time(),
                'qty': sell_qty, 'submitted': True,
            }
            done[sym] = {'at': time.time(),
                         'tx': int((prev or {}).get('tx') or 0) + 1 if isinstance(prev, dict) else 1,
                         'target': target, 'qty': sell_qty}
            _log('存量超限 {} 市值{:.0f} 占{:.1%}>{:.0%}，卖出{}股，目标持仓{}股（买一{:.2f}）'.format(
                sym, mv, mv / nav, MAX_W, sell_qty, target, price))
            _save(pending_sell=state['pending_sell'], trim=mark)
        except Exception as exc:
            _log('存量超限 {} 卖出失败: {}'.format(sym, exc))
    state['trim'] = mark
    _save(trim=mark)


def _exit_prev(state, quotes=None):
    import live_feed
    quotes = quotes or {}
    pos = _positions()
    if _API_POS_FAIL:
        _log('柜台持仓查询失败，跳过隔日兑现')
        return
    entries = state.get('positions', {})
    nav = _nav()
    for sym, p in list(pos.items()):
        entry = entries.get(sym, {})
        entry_date = entry.get('date') or _created_date(p)
        if entry_date == _today():
            continue
        if float(p.get('available') or 0) <= 0:
            continue
        q = quotes.get(sym) or {}
        age = live_feed.quote_age(q)
        if age is not None and age > STALE_QUOTE_SEC:
            continue
        px = float(q.get('price') or 0) or _px(sym, p)
        cost = float(entry.get('entry') or p.get('vwap') or 0)
        pnl = px / cost - 1.0 if px and cost else 0.0
        # v22.2 迁移：存在 flags\cutover_01.force_exit 时不看浮盈、不看超限，直接清旧仓
        if os.path.exists(FORCE_EXIT_FLAG):
            if _sell(sym, p, '迁移清仓', px=px, state=state):
                _log('{} 迁移清仓委托已提交，等待成交回报'.format(sym))
            continue
        # 存量超限且仍有浮盈的旧仓，不按隔日兑现一刀切；交给
        # _trim_overweight 压回 14%，既释放总暴露，也不把盈利仓卖飞。
        # 亏损仓（603169）不走这条，仍按隔日兑现/止损处理。
        try:
            mv = float(p.get('market_value') or 0)
            if nav > 0 and pnl >= 0 and mv / nav > MAX_W + 0.005:
                _log('{} 隔日浮盈 {:+.2%} 但占{:.1%}>{:.0%}，不整笔兑现，交给存量压缩'.format(
                    sym, pnl, mv / nav, MAX_W))
                continue
        except Exception:
            pass
        prev_peak = max(float(entry.get('peak') or cost or px), px)
        entry['peak'] = prev_peak
        if pnl >= PREV_STRONG_HOLD:
            if not entry.get('trail'):
                entry['trail'] = True
                _log('{} 隔日浮盈 {:+.2%}，不盲卖，转移动止盈（回撤{:.1%}）'.format(sym, pnl, A_TRAIL_DIST))
                _save(positions=entries)
            continue
        if _sell(sym, p, '隔日兑现', px=px, state=state):
            _log('{} 隔日兑现委托已提交，等待成交回报'.format(sym))
    state['positions'] = entries
    _save(positions=entries)


def _stop_loss(state, quotes=None):
    import live_feed
    quotes = quotes or {}
    pos = _positions()
    if _API_POS_FAIL:
        _log('柜台持仓查询失败，跳过止损检查')
        return
    entries = state.get('positions', {})
    for sym, p in list(pos.items()):
        entry = entries.get(sym, {})
        # A 股 T+1：今天刚买的票今天不能卖，止损只能等次日。
        entry_date = entry.get('date') or _created_date(p)
        if entry_date == _today():
            continue
        if float(p.get('available') or 0) <= 0:
            continue
        q = quotes.get(sym) or {}
        age = live_feed.quote_age(q)
        if age is not None and age > STALE_QUOTE_SEC:
            continue
        px = float(q.get('price') or 0) or _px(sym, p)
        cost = float(entry.get('entry') or p.get('vwap') or 0)
        stop = float(entry.get('stop', STOP_LOSS))
        peak = max(float(entry.get('peak') or cost or px), px)
        entry['peak'] = peak
        pnl = px / cost - 1.0 if px and cost else 0.0
        if px and cost and px <= cost * (1 + stop):
            if _sell(sym, p, '盘中止损', px=px, state=state):
                _log('{} 盘中止损委托已提交，等待成交回报'.format(sym))
            continue
        if pnl >= PREV_STRONG_HOLD:
            entry['trail'] = True
        if entry.get('trail') and peak > 0 and px <= peak * (1 - A_TRAIL_DIST):
            if _sell(sym, p, '移动止盈 峰值{:+.2%} 当前{:+.2%}'.format(peak / cost - 1.0, pnl), px=px, state=state):
                _log('{} 移动止盈委托已提交'.format(sym))
    state['positions'] = entries
    _save(positions=entries)


def _risk(state):
    nav = _nav()
    start = float(state.get('day_start_nav') or 0)
    if start > 0 and nav > 0 and nav < start * (1 - DAY_LOSS_LIMIT):
        _log('账户当日回撤 {:.1%}，触发停手线'.format(nav / start - 1))
        for sym, p in list(_positions().items()):
            entry = (state.get('positions') or {}).get(sym, {})
            # 今日新开仓受 T+1 约束，不能卖；日亏熔断只负责停止新开。
            if (entry.get('date') or _created_date(p)) == _today():
                continue
            if float(p.get('available') or 0) > 0:
                _sell(sym, p, '日亏熔断', state=state)
        # v68 的缺陷：只 _save 不更新内存 state，下一次 _risk 仍读到 halt=False。
        state['halt'] = True
        state['halt_reason'] = 'day_loss'
        _save(halt=True, halt_reason='day_loss')
        return True
    return bool(state.get('halt'))


_NOTE_AT = {}


def _log_once(key, msg, every=300.0):
    """同一句话每 every 秒最多打一次。

    12-14 实测：情绪冰点从 09:35 一直挂到 14:30，每 20 秒打一行完全相同的
    "情绪冰点/45.7分：涨停45 封板率49%，今日不新开"，一天 7000 行日志里
    九成是它，真正有用的成交/风控行被淹掉。
    """
    now = time.time()
    if now - float(_NOTE_AT.get(key) or 0.0) < every:
        return
    _NOTE_AT[key] = now
    _log(msg)


# v79.3（2026-12-14 收盘后）：只改可观测性，不改交易逻辑。
#   情绪冰点从 09:35 挂到 14:30 时，每 20 秒打一行完全相同的
#   "今日不新开"，一天 7000 行日志里九成是它，成交/风控行被淹。
#   现在这三类闸门口令按内容节流（每 5 分钟最多一次），其余不动。
def _entry_cycle(temp, state):
    if _hm() >= BUY_CUTOFF_HM:
        return
    pos = _positions()
    if _API_POS_FAIL:
        _log('柜台持仓查询失败，暂停新开仓')
        return
    entries = state.get('positions', {})
    a_count = sum(1 for s in pos if entries.get(s, {}).get('module', 'A') == 'A')
    if a_count >= MAX_POS:
        return
    budget = _budget(temp)
    if not budget['active']:
        if budget.get('label') == '指数闸关':
            _log_once('idx_gate', '指数闸关：{}，今日不新开；已有仓位只做卖出/止损'.format(
                budget.get('index_detail', '')))
            _save(index_ok=False, index_detail=budget.get('index_detail', ''))
        else:
            _log_once('sent_gate', '情绪{}/{}分：涨停{} 封板率{:.0%}，今日不新开'.format(
                budget['label'], budget['score'], temp.get('zt', 0), temp.get('seal_rate', 0.0)))
        return
    guard = _intraday_guard(temp)
    if not guard['ok']:
        _log_once('guard', '盘中情绪拐点：{}，只卖不买'.format(guard['label']))
        return
    _save(index_ok=True, index_detail=_index_gate()[1])
    max_pos = min(int(budget['max_pos']), MAX_POS)
    weight = min(float(budget['weight']) * float(guard.get('scale') or 1.0), MAX_W)
    if a_count >= max_pos:
        return
    _log('风险预算{}/{}分：打板最多{}只 每只{:.0%} 拐点{}'.format(
        budget['label'], budget['score'], max_pos, weight, guard['label']))

    cand = _candidates(temp)
    if not cand:
        _log('无合格封板标的')
        return
    pending = state.get('pending', {})
    now_ts = time.time()
    active = [s for s, t in pending.items() if now_ts - float(t) < 600 and s not in pos]
    if a_count + len(active) >= max_pos:
        return
    sector_cnt = {}
    for s in pos:
        sec = str(entries.get(s, {}).get('sector') or '')
        if sec and entries.get(s, {}).get('module', 'A') != 'B':
            sector_cnt[sec] = sector_cnt.get(sec, 0) + 1
    bought = 0
    for row in cand:
        if a_count + len(active) + bought >= max_pos or bought >= 2:
            break
        sym = row['symbol']
        sec = str(row.get('sector') or '')
        if sec and sector_cnt.get(sec, 0) >= MAX_PER_SECTOR:
            continue
        if sym in pos:
            continue
        if sym in entries:
            # 已有持仓/已提交过买入；不能因为 pending 过期就重复下单。
            continue
        if pending.get(sym) and now_ts - float(pending[sym]) < 600:
            continue
        px = _fresh_px(sym)
        if not px:
            continue
        if px < row['price'] * 0.995:
            continue
        if _buy(sym, weight, row['price'], state, 'A', row['price'], STOP_LOSS, '打板'):
            if sec:
                (state.get('pending_meta') or {}).setdefault(sym, {})['sector'] = sec
                sector_cnt[sec] = sector_cnt.get(sec, 0) + 1
                _save(pending_meta=state.get('pending_meta', {}))
            pending[sym] = now_ts
            bought += 1
            time.sleep(1.2)
    state['pending'] = pending
    _save(pending=pending)


def _entry_b(temp, state):
    """炸板龙头低吸：只做主线板块里、回踩 VWAP 上方、从低点抬头的票。"""
    if not B_ENABLE or _hm() >= BUY_CUTOFF_HM:
        return
    budget = _budget(temp)
    if not budget['active'] or not budget['b']:
        return
    guard = _intraday_guard(temp)
    if not guard['ok']:
        return
    max_total = budget['max_total']
    b_w = float(budget['b_w']) * float(guard.get('scale') or 1.0)
    pos = _positions()
    if _API_POS_FAIL:
        return
    if len(pos) >= max_total:
        return
    entries = state.get('positions', {})
    bcnt = sum(1 for e in entries.values()
               if e.get('module') == 'B' and e.get('date') == _today())
    if bcnt >= B_MAX_POS:
        return
    cand = _candidates_b(temp)
    if not cand:
        return
    pending = state.get('pending', {})
    now_ts = time.time()
    active = [s for s, t in pending.items() if now_ts - float(t) < 600 and s not in pos]
    if len(pos) + len(active) >= max_total:
        return
    bought = 0
    for row in cand:
        if (len(pos) + len(active) + bought >= max_total
                or bcnt + bought >= B_MAX_POS or bought >= 2):
            break
        sym = row['symbol']
        if sym in pos or sym in entries:
            continue
        if pending.get(sym) and now_ts - float(pending[sym]) < 600:
            continue
        tick = _tick(sym)
        px = float(tick.get('price') or 0)
        if not px:
            continue
        high = float(tick.get('high') or px)
        low = float(tick.get('low') or px)
        cum_amount = float(tick.get('cum_amount') or 0)
        cum_volume = float(tick.get('cum_volume') or 0)
        vwap = cum_amount / cum_volume if cum_volume > 0 else px
        if px < vwap * 1.001 or px < low * 1.02:
            continue
        if high > low and px > high * 0.995:
            continue
        if _buy(sym, b_w, px * 1.005, state, 'B', px, B_STOP, '炸板低吸'):
            pending[sym] = now_ts
            bought += 1
            _log('低吸候选 {} {} 板块{} 现价{:.2f} VWAP{:.2f} 低点{:.2f}'.format(
                sym, row['name'], row['hybk'], px, vwap, low))
            time.sleep(1.2)
    state['pending'] = pending
    _save(pending=pending)


_PREV_POOL_CACHE = {}


def _prev_pool(kind):
    """前一交易日的涨停/炸板池；带进程内缓存，避免 15 秒循环重复请求。"""
    import live_feed
    try:
        import trading_calendar
        prev = trading_calendar.prev_trading_day()
    except Exception:
        from datetime import date, timedelta
        prev = date.today() - timedelta(days=1)
    key = (kind, str(prev))
    if key in _PREV_POOL_CACHE:
        return _PREV_POOL_CACHE[key]
    try:
        df = live_feed.zt_pool(prev) if kind == 'zt' else live_feed.zb_pool(prev)
    except Exception as exc:
        _log('读前一交易日{}池失败：{}'.format('涨停' if kind == 'zt' else '炸板', exc))
        df = None
    if df is None or not len(df):
        return None
    _PREV_POOL_CACHE[key] = df
    return df


def _entry_s3(state):
    """S3 首板回调：前一交易日首板、今日 -3%~+3% 缩量回踩不破前低。

    91% 的样本只持 1 天，所以只在 14:25-14:50 建仓，次日 09:35-09:55 兑现。
    这是 v74 的核心模块，不依赖当天涨停数量，弱市也能跑。
    """
    if not S3_ENABLE or not (S3_START_HM <= _hm() <= S3_END_HM):
        return
    if state.get('halt'):
        return
    pos = _positions()
    if _API_POS_FAIL:
        return
    entries = state.get('positions', {})
    meta = state.get('pending_meta', {})
    c_cnt = sum(1 for e in entries.values()
                if e.get('module') == 'S3' and e.get('date') == _today())
    c_pending = sum(1 for m in meta.values() if m.get('module') == 'S3')
    if c_cnt + c_pending >= S3_MAX_POS:
        return
    prev = _prev_pool('zt')
    if prev is None:
        return
    sec_cnt = prev.groupby('hybk').size().to_dict()
    cand = []
    rp_skip = 0
    for _, r in prev.iterrows():
        try:
            if int(r.get('lbc') or 0) != 1 or int(r.get('zbc') or 0) > 0:
                continue
            if 'ST' in str(r.get('name') or '') or '退' in str(r.get('name') or ''):
                continue
            prev_close = float(r.get('price') or 0)
            if prev_close <= 0:
                continue
            ltsz = float(r.get('ltsz') or 0)
            if not (MIN_LTSZ <= ltsz <= MAX_LTSZ):
                continue
            sym = str(r.get('symbol') or '')
            if not sym or sym in pos or sym in entries or sym in meta:
                continue
            tick = _tick(sym)
            px = float((tick or {}).get('price') or 0)
            if px <= 0:
                continue
            age = __import__('live_feed').quote_age(tick)
            if age is not None and age > STALE_QUOTE_SEC:
                continue
            pct = px / prev_close - 1.0
            if not (-0.03 <= pct <= 0.03):
                continue
            if px > prev_close * 1.03 or px < prev_close * 0.97:
                continue
            low = float((tick or {}).get('low') or px)
            if low < prev_close * 0.97:
                continue
            cum_amount = float((tick or {}).get('cum_amount') or 0)
            if cum_amount < 5e7:
                continue
            # v76 低位闸：60 日相对位置 >0.5（上半区）不做，取不到位置放行
            rp = _range_pos(sym, px)
            if rp is not None and rp > S3_RP_MAX:
                rp_skip += 1
                continue
            # v74 封板质量：首板封单/成交额比，比“板块里涨停多”更接近真封板
            amt = float(r.get('amount') or 0)
            fund = float(r.get('fund') or 0)
            seal = fund / amt if amt > 0 and math.isfinite(amt) and math.isfinite(fund) else 0.0
            seal = max(0.0, min(1.0, seal))
            score = (float(sec_cnt.get(r.get('hybk'), 0))
                     + min(cum_amount / 1e8, 10.0)
                     + min(max(seal, 0.0), 1.0) * 4.0)
            cand.append((score, sym, px, pct, str(r.get('hybk') or ''), str(r.get('name') or ''), seal))
        except Exception:
            continue
    cand.sort(key=lambda x: -x[0])
    crowded = len(cand) >= S3_CROWD_N
    if crowded:
        cand = cand[:S3_CROWD_KEEP]
    if cand:
        _log('S3 首板回调候选{}：'.format('（群体修复，只取前2）' if crowded else '') + ' | '.join(
            '{} {} pct{:.2%} s{:.1f} seal{:.2f}'.format(
                c[1], c[5], c[3], c[0], c[6]) for c in cand[:5])
            + ('｜位置闸剔除{}'.format(rp_skip) if rp_skip else ''))
    for score, sym, px, pct, sec, name, seal in cand:
        if c_cnt + c_pending >= S3_MAX_POS:
            break
        if state.get('halt'):
            break
        w = S3_W * (0.75 + 0.25 * min(max(seal, 0.0) / 0.30, 1.0))
        w = max(S3_W_MIN, min(S3_W, w))
        if _buy(sym, w, px * 1.005, state, 'S3', px, S3_STOP, '首板回调'):
            (state.get('pending_meta') or {}).setdefault(sym, {})['sector'] = sec
            c_pending += 1
            _log('S3 买入 {} {} 昨收{:.2f} 现价{:.2f} 回调{:.2%} 封单比{:.2f} 目标{:.0%}'.format(
                sym, name, px / (1.0 + pct), px, pct, seal, w))
            time.sleep(1.2)
    _save(pending_meta=state.get('pending_meta', {}))


def _entry_s4(state):
    """S4 弱转强：前一日炸板，今日翻红、站上昨收、量能承接，10:30 前小仓。"""
    if not S4_ENABLE or not (S4_START_HM <= _hm() <= S4_END_HM):
        return
    if state.get('halt'):
        return
    try:
        idx_ok, idx_detail = _index_gate()
    except Exception:
        idx_ok = True
    if not idx_ok:
        _log('S4 指数闸关，跳过弱转强：{}'.format(idx_detail))
        return
    pos = _positions()
    if _API_POS_FAIL:
        return
    entries = state.get('positions', {})
    meta = state.get('pending_meta', {})
    d_cnt = sum(1 for e in entries.values()
                if e.get('module') == 'S4' and e.get('date') == _today())
    d_pending = sum(1 for m in meta.values() if m.get('module') == 'S4')
    if d_cnt + d_pending >= S4_MAX_POS:
        return
    prev = _prev_pool('zb')
    if prev is None:
        return
    cand = []
    for _, r in prev.iterrows():
        try:
            if 'ST' in str(r.get('name') or '') or '退' in str(r.get('name') or ''):
                continue
            prev_close = float(r.get('price') or 0)
            if prev_close <= 0:
                continue
            ltsz = float(r.get('ltsz') or 0)
            if not (MIN_LTSZ <= ltsz <= MAX_LTSZ):
                continue
            sym = str(r.get('symbol') or '')
            if not sym or sym in pos or sym in entries or sym in meta:
                continue
            tick = _tick(sym)
            px = float((tick or {}).get('price') or 0)
            if px <= 0:
                continue
            age = __import__('live_feed').quote_age(tick)
            if age is not None and age > STALE_QUOTE_SEC:
                continue
            pct = px / prev_close - 1.0
            if not (0.005 <= pct <= 0.04):
                continue
            low = float((tick or {}).get('low') or px)
            if low < prev_close * 0.98:
                continue
            cum_amount = float((tick or {}).get('cum_amount') or 0)
            if cum_amount < 5e7:
                continue
            zbc = int(r.get('zbc') or 0)
            score = min(cum_amount / 1e8, 10.0) + min(zbc, 3)
            cand.append((score, sym, px, pct, str(r.get('hybk') or ''), str(r.get('name') or ''), zbc))
        except Exception:
            continue
    cand.sort(key=lambda x: -x[0])
    if cand:
        _log('S4 弱转强候选：' + ' | '.join(
            '{} {} pct{:.2%} s{:.1f}'.format(c[1], c[5], c[3], c[0]) for c in cand[:5]))
    for score, sym, px, pct, sec, name, zbc in cand:
        if d_cnt + d_pending >= S4_MAX_POS:
            break
        if state.get('halt'):
            break
        if _buy(sym, S4_W, px * 1.005, state, 'S4', px, S4_STOP, '弱转强'):
            (state.get('pending_meta') or {}).setdefault(sym, {})['sector'] = sec
            d_pending += 1
            _log('S4 买入 {} {} 昨炸板{}次 今日{:+.2%}'.format(sym, name, zbc, pct))
            time.sleep(1.2)
    _save(pending_meta=state.get('pending_meta', {}))


def _entry_s5(state):
    """S5 龙头首阴：前一日 3 板及以上，今日 -5%~0 的首阴，只做一只小仓。"""
    if not S5_ENABLE or not (S5_START_HM <= _hm() <= S5_END_HM):
        return
    if state.get('halt'):
        return
    try:
        idx_ok, idx_detail = _index_gate()
    except Exception:
        idx_ok = True
    if not idx_ok:
        _log('S5 指数闸关，跳过龙头首阴：{}'.format(idx_detail))
        return
    pos = _positions()
    if _API_POS_FAIL:
        return
    entries = state.get('positions', {})
    meta = state.get('pending_meta', {})
    e_cnt = sum(1 for e in entries.values()
                if e.get('module') == 'S5' and e.get('date') == _today())
    e_pending = sum(1 for m in meta.values() if m.get('module') == 'S5')
    if e_cnt + e_pending >= S5_MAX_POS:
        return
    prev = _prev_pool('zt')
    if prev is None:
        return
    cand = []
    for _, r in prev.iterrows():
        try:
            if int(r.get('lbc') or 0) < 3:
                continue
            if 'ST' in str(r.get('name') or '') or '退' in str(r.get('name') or ''):
                continue
            prev_close = float(r.get('price') or 0)
            if prev_close <= 0:
                continue
            sym = str(r.get('symbol') or '')
            if not sym or sym in pos or sym in entries or sym in meta:
                continue
            tick = _tick(sym)
            px = float((tick or {}).get('price') or 0)
            if px <= 0:
                continue
            age = __import__('live_feed').quote_age(tick)
            if age is not None and age > STALE_QUOTE_SEC:
                continue
            pct = px / prev_close - 1.0
            if not (-0.05 <= pct <= 0.0):
                continue
            low = float((tick or {}).get('low') or px)
            if low < prev_close * 0.94:
                continue
            cum_amount = float((tick or {}).get('cum_amount') or 0)
            if cum_amount < 5e7:
                continue
            score = float(r.get('lbc') or 0) + min(cum_amount / 1e8, 10.0)
            cand.append((score, sym, px, pct, str(r.get('hybk') or ''), str(r.get('name') or ''), int(r.get('lbc') or 0)))
        except Exception:
            continue
    cand.sort(key=lambda x: -x[0])
    if cand:
        _log('S5 龙头首阴候选：' + ' | '.join(
            '{} {} {}板 pct{:.2%}'.format(c[1], c[5], c[6], c[3]) for c in cand[:5]))
    for score, sym, px, pct, sec, name, lbc in cand:
        if e_cnt + e_pending >= S5_MAX_POS:
            break
        if state.get('halt'):
            break
        if _buy(sym, S5_W, px * 1.005, state, 'S5', px, S5_STOP, '龙头首阴'):
            (state.get('pending_meta') or {}).setdefault(sym, {})['sector'] = sec
            e_pending += 1
            _log('S5 买入 {} {} {}板首阴 {:+.2%}'.format(sym, name, lbc, pct))
            time.sleep(1.2)
    _save(pending_meta=state.get('pending_meta', {}))


def init(context):
    global CAP_MODE, ADAPT_CACHE
    _fast_beat()
    if not _trading_day():
        _log('非交易日，退出')
        stop()
        return
    mode = (os.environ.get('BF_MODE') or 'algo').strip().lower()
    state = _load()
    if mode == 'algo':
        # 一个账户只允许一个策略进程。12-10 14:09 有一个 v72 旧进程和 v74 同时在
        # 同一账户上跑，重复下单、59 次状态文件写锁冲突，都源于没有这道闸。
        handle = _mutex('gm_single_' + ACCOUNT_ID.replace('-', ''), 0)
        if not handle:
            _log('同一账户已有策略进程在跑（单实例互斥体被占用），本次启动退出')
            stop()
            return
        globals()['_INSTANCE_HANDLE'] = handle
    if mode == 'risk':
        _risk(state)
        _save(risk=True)
        stop()
        return
    if not _in_session():
        _log('非交易时段启动 {}'.format(datetime.now().strftime('%H:%M')))
        stop()
        return
    CAP_MODE = not _wait_reset()
    ADAPT_CACHE = None
    for key in _INTRADAY:
        _INTRADAY[key] = 0 if key != 'phase' else '早盘'

    today = _today()
    if state.get('date') != today:
        # 跨日不能把在手持仓一起清掉：12-10 收盘的 5 只隔夜仓一旦丢了 module/entry/stop，
        # 次日只能按“柜台持仓同步”重新认领，S3/S4/S5 的归因和 -3% 止损全部退化成 A 模块。
        live = _positions()
        keep = {k: v for k, v in (state.get('positions') or {}).items() if k in live}
        state = {'date': today, 'positions': keep, 'pending': {}, 'pending_sell': {},
                 'pending_meta': {}, 'halt': False,
                 'day_start_nav': _nav(), 'trades': state.get('trades', [])[-500:]}
        _save(**state)
        # v79.4：_save 是"读旧文件再 update"，昨天落的 algo/risk=True
        # 会原样留到今天 -> runner 的 due_task 认为今天已跑完，13:05 / 14:45 全跳过。
        _save(algo=False, risk=False, algo_at='')
        if keep:
            _log('跨日保留隔夜持仓 {} 只：{}'.format(
                len(keep), ' '.join('{}({})'.format(k.split('.')[-1], v.get('module', 'A'))
                                    for k, v in keep.items())))
    # 重启时先撤销遗留委托（尤其是未成交的买单），再拿柜台持仓对齐本地 state；
    # 否则 pending 会反复触发买入、卖出也会把“已报”误当“已成”。
    _cancel_all_orders()
    state['pending'] = {}
    state['pending_sell'] = {}
    state['pending_meta'] = {}
    _save(pending={}, pending_sell={}, pending_meta={})
    _sync_state(state)
    _poll_fills(state)
    idx_ok, idx_detail = _index_gate(True)
    _log('{} 多情景启动 净值 {:.0f} 持仓 {} 指数闸 {} {}'.format(
        TAG, _nav(), len(_positions()), '开' if idx_ok else '关', idx_detail))
    a = _adaptive()
    if a:
        _log('学习层：模式{} 风险{:.2f} 最大{}只/每只{:.0%} 模块{}'.format(
            a.get('mode'), float(a.get('risk_scalar') or 1.0), a.get('max_pos'),
            float(a.get('max_w') or 0.0), a.get('module_scale')))
    else:
        _log('学习层：今日无到期自适应参数，按 v69 基础参数运行')
    _log('B炸板低吸：{}（BF_B=1 可打开）'.format('开启' if B_ENABLE else '默认关闭，只留候选日志'))
    _exit_prev(state)
    last_temp = 0.0
    last_entry = 0.0
    last_risk = 0.0
    last_stats = time.time()
    scan_count = 0
    temp = {}
    pos_quotes = {}
    while _hm() < HARD_STOP_HM:
        _fast_beat()
        now = datetime.now()
        if not _in_session(now):
            time.sleep(FAST_SECONDS)
            continue
        loop_start = time.time()
        import live_feed
        pos = _positions()
        _poll_fills(state)
        _sync_state(state, pos)
        if pos:
            pos_quotes = live_feed.stock_snapshot(list(pos.keys()))
        if time.time() - last_temp >= TEMP_SECONDS:
            try:
                temp = live_feed.market_temperature()
                _log('温度 涨停{} 炸板{} 封板率{:.0%} 最高{}板 连板{} 封单{:.0f}亿'.format(
                    temp['zt'], temp['zb'], temp['seal_rate'], temp['max_streak'],
                    temp['lianban'], temp['fund'] / 1e8))
            except Exception as exc:
                _log('温度获取失败 {}'.format(exc))
                temp = {}
            last_temp = time.time()
        risk = False
        if time.time() - last_risk >= RISK_SECONDS:
            risk = _risk(state)
            last_risk = time.time()
        if not risk:
            if _hm() <= SELL_PREV_TO_HM:
                _exit_prev(state, pos_quotes)
            # 止损不依赖温度接口：温度抓取失败时也必须先跑风控。
            _stop_loss(state, pos_quotes)
            # 存量超限压缩放在止损之后：603169 先走止损，002456 再把
            # 32% 的仓位压回 14%，否则 80% 总暴露会把新仓全部锁死。
            _trim_overweight(state, pos_quotes)
            if temp:
                if time.time() - last_entry >= ENTRY_SECONDS:
                    _entry_cycle(temp, state)
                    _entry_b(temp, state)
                    last_entry = time.time()
                _entry_s3(state)
                _entry_s4(state)
                _entry_s5(state)
            else:
                # 温度接口失败时，S3/S4/S5 的池子如果还能读，也允许它们独立跑。
                if time.time() - last_entry >= ENTRY_SECONDS:
                    _entry_s3(state)
                    _entry_s4(state)
                    _entry_s5(state)
                    last_entry = time.time()
            if temp:
                scan_count += 1
        if time.time() - last_stats >= 60:
            _log('fast scan {}次/分 持仓{} 涨停{} 封板率{:.0%}'.format(
                scan_count, len(pos), temp.get('zt', 0), temp.get('seal_rate', 0.0)))
            last_stats = time.time()
            scan_count = 0
        remain = FAST_SECONDS - (time.time() - loop_start)
        time.sleep(remain if remain > 0 else 1.0)
    _save(algo=True, risk=True, algo_at=datetime.now().strftime('%H:%M'))
    _log('{} 收盘，退出'.format(TAG))
    stop()


def on_order_status(context, order):
    _log('委托 {} 状态{} 数量{} 价格{}'.format(
        order.get('symbol'), order.get('status'), order.get('volume'), order.get('price')))




