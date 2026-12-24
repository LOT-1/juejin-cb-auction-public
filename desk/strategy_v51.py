# coding=utf-8
"""第五十二版策略的唯一定义（2026-12-06 定稿；文件名保留 v51，避免各处 import 改一遍）。

两个掘金盘、纸面盘、镜像盘都从这里取参数，main.py 里的常量必须与这里一致，
由 audit_accounts.py 每次开盘前核对。历史研究脚本仍读 backtest_v37，不动它。

这一版相对 v5 改了三处，每一处都有回测证据（research_v43~v52）：

1. 卫星池从 14 只收成 12 只，剔掉沪深300与红利。
   沪深300 是风控基准，拿它当交易标的等于做多 beta；红利与核心的红利低波
   同源，两条腿同时押一个因子，分散是假的。
2. 入场多一条"近 4 周为正"。只在顺势里挑最强，不买刚拐头的。
   （research_v51 全开口径：加入这条，01 盘 23.0%→24.1%，回撤 −16.4%→−13.9%）
3. 02 稳健盘的核心换成"红利 85 / 黄金 15"，两条腿各带一条自己的趋势闸
   （红利 200 日线、黄金 60 日线），闸关时那份并进国债。
   （research_v52 全开口径：同收益下回撤 −7.7%→−6.8%，卡玛 2.42→2.78）

评估口径提醒：v44~v50 用的 backtest_v26.LIVE 里没有过热兑现、入场确认、5% 死区，
算出来的 19.3% 是"三个模块全关"的数字，与账户实际行为不符。凡是绝对水平，
一律以 research_v51/v52 的全开口径为准。

**12-08 更正（重要）**：上面的核心闸用的是"当天收盘 > 当天均线就当天换仓"的口径，
等于在收盘前就知道当天收盘价，白拿一天信息。改成滞后 1 天（今天开盘前只知道
昨天收盘）后重算：
- 01 盘 红利 200 日闸：21.20%（无闸） vs 19.72%（有闸滞后 1 天）
- 02 盘 红利 200 日闸：17.22%（无闸） vs 13.33%（有闸滞后 1 天）
也就是说 12-07 加的"免费的闸"并不免费，它的收益来自前视。
故 risk_ma 全部回退为 0（黄金 60 日闸保留：滞后口径下仍小幅为正）。
诚实口径的现役数字：01 21.20%/−9.44%/卡玛 2.25，02 17.22%/−10.93%/卡玛 1.58
（OOS 2023 起：01 18.21%/−7.17%、02 15.96%/−7.63%）。详见 research_gate_lag.py。
（上两行是 12-06 核心 30%/三腿 60-15-25 配置的旧读数，v23.2 现役 01 的核心 20%/三腿
60-25-15 读数见下段；请勿混用。）

2026-12-24 补正：core_ret 的黄金 60 日闸此前漏了 shift(1)，与当天收益同口径，
属于日线回测的收盘前视。补滞后 1 日后重跑，v23.2 现役 01 档（10 只池、核心 20%）
为 25.34%/−10.51%/1.63，2023+ 子样本 18.78%/−8.02%/1.40；现役参数与 TAG 不变。
详见 docs/17v23.2.1黄金闸口径修正与整理_20261224.md。

2026-12-24 再补正：risk_ma 闸与黄金闸同样改为只使用前一交易日收盘。01 现役
risk_ma=0，主基线不受影响；research_v52 中使用 risk_ma=200 的 B、D 组此前仍带
同日收盘前视，已按滞后口径重算。研究样本统一锁到 RESEARCH_END，避免日线缓存
向前滚动后旧读数无法复核，详见 docs/29回测证据报告与执行时点审计_20261224.md。
"""
import pandas as pd

RISK = "SHSE.512890"     # 红利低波 ETF：核心的收租腿
BOND = "SHSE.511260"     # 十年国债 ETF：所有闸的归宿
GOLD = "SHSE.518880"     # 黄金 ETF：与红利不同源的通胀腿
BENCH = "SHSE.510300"    # 沪深300：只做风控基准，不做交易标的

# 卫星池 10 只。剔掉 510300（基准）、510880（与核心同源的红利）、
# 513100（跨时区 QDII：隔夜跳空与"收盘信号+次日执行"打架，且长期持有贡献为负，
# 见 research_v55/v56；换成另一只纳指 ETF 159941 更差，说明不是单只基金的问题）。
# 12-07 剔掉 512100 中证1000：池体检里它的"跟随度" −1.37%、入选后 4 周胜率只有 21%，
# 是池里唯一"选中就落后"的品种；删掉后全期 22.00→22.10、OOS 19.51→19.61，
# 两个盘、两段样本同时小幅变好。删科创50 反而更差，所以只删这一只。
UNIVERSE = ["SHSE.510500", "SZSE.159915", "SHSE.588000",
            "SHSE.512880", "SHSE.512480", "SHSE.515030",
            "SHSE.513050", "SZSE.159920", "SHSE.512690", "SHSE.512010"]

HOLD_NUM = 2
MAX_CORR = 0.80
STOP_MA = 40
ENTRY_UP = 4             # 入场要求近 4 周（20 日）为正
HEAT_LOOK, HEAT_THR, HEAT_CUT = 20, 0.25, 0.50
REGIME_WEEKS, CRASH_DD, GRADED_BAND = 52, 0.10, 0.02
DRIFT_TOL, CORE_TOL = 0.05, 0.03
GOLD_GATE_MA = 60
RESEARCH_END = "2026-12-18"   # 01 研究样本锁定截止日；与 research_v52.json 的 1,919 日一致

PROFILES = {
    # 历史研究占位字段，不供 v23.2 现役 01 使用：现役 01 为 core_w=0.20、
    # parts=(0.60,0.25,0.15)，research_v52 等脚本均显式传入；02 现役为可转债，
    # 这里保留旧值只为兼容早期 research/sweep 脚本，修改前先查引用。
    "01进攻": dict(core_w=0.30, parts=(0.60, 0.15, 0.25), risk_ma=0, vol=0.30),
    "02稳健": dict(core_w=0.60, parts=(0.80, 0.00, 0.20), risk_ma=0, vol=0.28),
}

COST = 0.0012


def core_ret(panel, parts=(0.85, 0.00, 0.15), risk_ma=200, gold_ma=GOLD_GATE_MA):
    """核心腿收益。每条腿各带自己的趋势闸，闸关就把那份并给国债。"""
    r_risk = panel[RISK].pct_change()
    r_bond = panel[BOND].pct_change()
    r_gold = panel[GOLD].pct_change()

    on = None
    if risk_ma:
        # 与黄金闸同口径：今天开盘前只能知道昨天收盘，不能拿当天收盘价决定当天收益。
        on = (panel[RISK] > panel[RISK].rolling(risk_ma).mean()).astype(float).shift(1).fillna(0)
        r_risk = r_risk.where(on > 0.5, r_bond)

    g = None
    if parts[2] > 0:
        # 12-24：原先当天收盘与均线比较、当天就吃当天收益，属于同日收盘前视。
        # 统一滞后 1 日：今天开盘前只能知道昨天收盘。v23.2 现役 01 配置下，
        # 全期年化由 25.84% 修正为 25.34%，回撤不变；不改生产参数与 TAG。
        g = (panel[GOLD] > panel[GOLD].rolling(gold_ma).mean()).astype(float).shift(1).fillna(0)
        r_gold = r_gold.where(g > 0.5, r_bond)

    ret = parts[0] * r_risk + parts[1] * r_bond + parts[2] * r_gold
    ret = ret.dropna()
    # 三条腿都有可计算的日收益后才开始计收益，避免 risk_ma 打开时把缺数据的
    # 早期日期算成纯债；中间个别停牌日保留原日历，由 pct_change 的缺省填充处理。
    have = panel[[RISK, BOND, GOLD]].pct_change().notna().all(axis=1)
    if bool(have.any()):
        start = have[have].index[0]
        ret = ret.loc[ret.index >= start]
    # 闸门切换成本记在切换当日。旧写法把全样本总成本摊到每一天，
    # 截断样本或扰动未来价格会改变历史成本，证据抽检无法通过。
    cost = pd.Series(0.0, index=ret.index)
    if on is not None:
        cost += (on.diff().abs() > 0.5).reindex(ret.index).fillna(False).astype(float) * parts[0] * COST
    if g is not None:
        cost += (g.diff().abs() > 0.5).reindex(ret.index).fillna(False).astype(float) * parts[2] * COST
    return ret - cost


def sat_params(profile_name):
    return dict(regime="none", graded_band=GRADED_BAND, regime_weeks=REGIME_WEEKS,
                cap=0.85, stop_ma=STOP_MA, max_corr=MAX_CORR,
                target_vol=PROFILES[profile_name]["vol"],
                heat_look=HEAT_LOOK, heat_thr=HEAT_THR, heat_cut=HEAT_CUT,
                entry_up=ENTRY_UP, deadband=DRIFT_TOL)


def sat_params_for_run2(profile_name):
    """backtest_v10.run2 的口径（graded_band 走连续仓位，regime 必须是 none）。"""
    return sat_params(profile_name)

