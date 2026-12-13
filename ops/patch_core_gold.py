# -*- coding: utf-8 -*-
"""把 ***ST 的核心腿从"红利70/国债30"换成"红利60/国债25/黄金15"。
逐处替换并断言，改错就停，不留半成品。"""
import io
import sys

P4 = r'C:\Users\user\.emgm3\projects\00000003-0000-4000-8000-000000000003\main.py'

REPL = [
    # ---- 卫星池去掉黄金（黄金已进核心，避免同一资产两头下注）----
    ("UNIVERSE = ['SHSE.510300', 'SHSE.510500', 'SZSE.159915', 'SHSE.588000',\n"
     "            'SHSE.512100', 'SHSE.518880', 'SHSE.513100', 'SHSE.512880',\n"
     "            'SHSE.512480', 'SHSE.515030', 'SHSE.510880', 'SHSE.513050',\n"
     "            'SZSE.159920', 'SHSE.512690', 'SHSE.512010']\n",
     "UNIVERSE = ['SHSE.510300', 'SHSE.510500', 'SZSE.159915', 'SHSE.588000',\n"
     "            'SHSE.512100', 'SHSE.513100', 'SHSE.512880',\n"
     "            'SHSE.512480', 'SHSE.515030', 'SHSE.510880', 'SHSE.513050',\n"
     "            'SZSE.159920', 'SHSE.512690', 'SHSE.512010']\n"
     "            # 黄金 518880 归核心，不再参与卫星轮动：否则同一资产被两条腿\n"
     "            # 同时下注，止损和风控都没法按时清干净。\n"),
    # ---- 文档里的旧口径 ----
    ("的再平衡被动拉回 42/18，等于每周做一次恒定比例再平衡。\n",
     "的再平衡被动拉回 36/15/9，等于每周做一次恒定比例再平衡。\n"),

    # ---- 常量 ----
    ("CORE_W = 0.60            # 核心仓位占比\n"
     "CORE_DIV = 0.70          # 核心内部：红利低波 70% / 国债 30%\n"
     "SAT_W = 1.0 - CORE_W\n"
     "\n"
     "RISK_ASSET = 'SHSE.512890'   # 红利低波 ETF（核心的风险腿）\n"
     "BOND = 'SHSE.511260'         # 十年国债 ETF（核心的防守腿，也是卫星的避风港）\n",
     "CORE_W = 0.60            # 核心仓位占比\n"
     "CORE_PARTS = (0.60, 0.25, 0.15)   # 核心内部：红利 / 国债 / 黄金\n"
     "SAT_W = 1.0 - CORE_W\n"
     "\n"
     "RISK_ASSET = 'SHSE.512890'   # 红利低波 ETF（核心的风险腿）\n"
     "BOND = 'SHSE.511260'         # 十年国债 ETF（核心的防守腿，也是卫星的避风港）\n"
     "GOLD = 'SHSE.518880'         # 黄金 ETF（核心的抗通胀腿，与红利不同源）\n"
     "CORE_SYMS = (RISK_ASSET, BOND, GOLD)\n"),

    # ---- 启动打印 ----
    ("    print('{} 核心+卫星 v4 启动：核心 {:.0%}（红利{:.0%}/国债{:.0%}）+ 卫星 {:.0%}（{}标的·相关性<{:.2f}·{}日线止损）{}'.format(\n"
     "        TAG, CORE_W, CORE_DIV, 1 - CORE_DIV, SAT_W, HOLD_NUM, MAX_CORR, STOP_MA,\n"
     "        ' · 演练模式' if DRY else ''))\n",
     "    print('{} 核心+卫星 v5 启动：核心 {:.0%}（红利{:.0%}/国债{:.0%}/黄金{:.0%}）+ 卫星 {:.0%}'\n"
     "          '（{}标的·相关性<{:.2f}·{}日线止损）{}'.format(\n"
     "              TAG, CORE_W, CORE_PARTS[0], CORE_PARTS[1], CORE_PARTS[2], SAT_W,\n"
     "              HOLD_NUM, MAX_CORR, STOP_MA, ' · 演练模式' if DRY else ''))\n"),

    # ---- 目标权重 ----
    ("    \"\"\"核心 42% 红利 + 18% 国债，卫星 40% 按 v11 口径配。\"\"\"\n"
     "    core_risk = CORE_W * CORE_DIV\n"
     "    core_bond = CORE_W * (1.0 - CORE_DIV)\n"
     "    out = {RISK_ASSET: core_risk, BOND: core_bond}\n",
     "    \"\"\"核心 60%：红利 36% / 国债 15% / 黄金 9%，卫星 40% 按 v11 口径配。\"\"\"\n"
     "    out = {RISK_ASSET: CORE_W * CORE_PARTS[0],\n"
     "           BOND: CORE_W * CORE_PARTS[1],\n"
     "           GOLD: CORE_W * CORE_PARTS[2]}\n"
     "    core_bond = out[BOND]\n"),

    # ---- 14:45 巡检的两处"核心"判定 ----
    ("    satellite = [s for s, w in held.items()\n"
     "                 if s not in (RISK_ASSET, BOND) and w > STOP_MIN_W]\n"
     "    stops = []\n",
     "    satellite = [s for s, w in held.items()\n"
     "                 if s not in CORE_SYMS and w > STOP_MIN_W]\n"
     "    stops = []\n"),

    ("    satellite = [s for s, w in held.items()\n"
     "                 if s not in (RISK_ASSET, BOND) and w > STOP_MIN_W]\n"
     "    if e > 1e-6 or not satellite:\n",
     "    satellite = [s for s, w in held.items()\n"
     "                 if s not in CORE_SYMS and w > STOP_MIN_W]\n"
     "    if e > 1e-6 or not satellite:\n"),

    # ---- 止损/撤出后的国债上限 ----
    ("            _place(BOND, cur, min(CORE_W * (1 - CORE_DIV) + SAT_W, cur + freed), tag=' 止损转国债')\n",
     "            _place(BOND, cur, min(CORE_W * CORE_PARTS[1] + SAT_W, cur + freed), tag=' 止损转国债')\n"),
    ("        _place(BOND, cur, min(CORE_W * (1 - CORE_DIV) + SAT_W, cur + freed), tag=' 转国债')\n",
     "        _place(BOND, cur, min(CORE_W * CORE_PARTS[1] + SAT_W, cur + freed), tag=' 转国债')\n"),
]


def main():
    with io.open(P4, encoding='utf-8') as f:
        text = f.read()
    for old, new in REPL:
        if old not in text:
            print('未找到片段，停止：\n' + old[:120])
            sys.exit(1)
        if text.count(old) != 1:
            print('片段出现 %d 次，停止：\n%s' % (text.count(old), old[:120]))
            sys.exit(1)
        text = text.replace(old, new)
    if 'CORE_DIV' in text:
        print('仍有 CORE_DIV 残留，停止')
        sys.exit(1)
    with io.open(P4, 'w', encoding='utf-8') as f:
        f.write(text)
    print('已改 %d 处，CORE_DIV 已清空' % len(REPL))


if __name__ == '__main__':
    main()
