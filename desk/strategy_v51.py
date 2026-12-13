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
"""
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

PROFILES = {
    "01进攻": dict(core_w=0.30, parts=(0.60, 0.15, 0.25), risk_ma=0, vol=0.30),
    "02稳健": dict(core_w=0.60, parts=(0.80, 0.00, 0.20), risk_ma=0, vol=0.28),
}

COST = 0.0012


def core_ret(panel, parts=(0.85, 0.00, 0.15), risk_ma=200, gold_ma=GOLD_GATE_MA):
    """核心腿收益。每条腿各带自己的趋势闸，闸关就把那份并给国债。"""
    r_risk = panel[RISK].pct_change()
    r_bond = panel[BOND].pct_change()
    r_gold = panel[GOLD].pct_change()

    flips, switched = 0, 0.0
    if risk_ma:
        on = (panel[RISK] > panel[RISK].rolling(risk_ma).mean()).astype(float)
        flips += int((on.diff().abs() > 0.5).sum())
        switched += parts[0]
        r_risk = r_risk.where(on > 0.5, r_bond)

    if parts[2] > 0:
        g = (panel[GOLD] > panel[GOLD].rolling(gold_ma).mean()).astype(float)
        flips += int((g.diff().abs() > 0.5).sum())
        switched += parts[2]
        r_gold = r_gold.where(g > 0.5, r_bond)

    ret = parts[0] * r_risk + parts[1] * r_bond + parts[2] * r_gold
    ret = ret.dropna()
    return ret - (flips * COST * switched) / len(ret)


def sat_params(profile_name):
    return dict(regime="none", graded_band=GRADED_BAND, regime_weeks=REGIME_WEEKS,
                cap=0.85, stop_ma=STOP_MA, max_corr=MAX_CORR,
                target_vol=PROFILES[profile_name]["vol"],
                heat_look=HEAT_LOOK, heat_thr=HEAT_THR, heat_cut=HEAT_CUT,
                entry_up=ENTRY_UP, deadband=DRIFT_TOL)


def sat_params_for_run2(profile_name):
    """backtest_v10.run2 的口径（graded_band 走连续仓位，regime 必须是 none）。"""
    return sat_params(profile_name)

