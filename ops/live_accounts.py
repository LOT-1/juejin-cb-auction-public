# coding=utf-8
"""现役仿真账户的唯一清单。

改账户只改这一个文件：守护进程、账链接、体检、日报四处都从它取。
每加一个账户，先建号、再注册策略（/v3/strategies），把 strategy_id 填进来，
然后跑 gen_two_accounts.py 的同类脚本生成本地策略目录。

tag 是版本闸：worker 启动前会读工程目录 main.py 的 TAG，和这里不一致就拒绝启动。
12-10 14:09 有一个 v72 旧进程和 v74 同时在同一账户上跑，重复下单、状态文件
互相覆盖，这道闸就是为那种情况加的。
timetable 是该账户自己的时刻表；不填就用 runner 的默认表。
"""
import os

BASE = os.path.dirname(os.path.abspath(__file__))
PROJECTS = r'C:\Users\user\.emgm3\projects'
LOGS = os.path.join(BASE, 'logs')

ACCOUNTS = [
    dict(
        name='**ST', key='01', init=1000000.0, role='高频转债二号', engine='cb2',
        id='00000012-0000-4000-8000-000000000012',
        sid='00000002-0000-4000-8000-000000000002',
        project=r'C:\Users\user\.emgm3\projects\cb2_second_20261219',
        ns='b', core_w=0.0, vol=0.0, tag='**ST-v21.5',
        strategy='高频转债二号（02 v21.5 克隆机，独立状态/日志；日线缓存与参数配置共享 02）。'
                 '09:24:56 抓竞价基准 → 09:25:01 起等定盘 open 落地 → gap=open/昨收−1 落在 '
                 '−6.0%~−0.2% → 复合分 + RRST 风险中性化残差选前 5 只 → 限价=min(昨收,开盘×1.002) → '
                 '09:30:30 撤未成交 → 10:30 全部卖出；单票≤45%、总敞口≤90%；'
                 '读取本账户学习层参数（收紧不放宽）。v22.6 起 01 为执行 A/B 实验组：限价从昨收改为'
                 'min(昨收,开盘×1.002)（跨开盘点差、不追高；02 保持昨收对照）。v22.2 迁移原因：01 旧进攻盘生产口径 S4 '
                 '在 8.6M 行面板上逐笔 −0.60%/笔、2019–2026 逐年全负，账实 4 笔 −0.73%/笔；'
                 '旧 A 引擎封板买不可成交、可成交口径也逐年负，故把 01 资金转入唯一通过干净'
                 '回测的转债竞价主引擎。v21.5 干净口径 99 日：日均 +0.552%、t=3.74、'
                 '胜率 64.6%、最大回撤 −3.61%（历史回测，非未来保证）。',
        cycle='09:22 拉起 → 09:24:56 抓竞价基准 → 09:25:01 起等定盘 open → 用 open 选券挂限价=min(昨收,开盘×1.002)买单 → 09:30:30 撤未成交 → 10:30 卖出（A 段）→ 09:35-14:40 触价网（B 段，与 A 段并行）→ 14:55 退出',
        timetable=[(9, 22, 'auction'), (9, 35, 'algo'), (10, 30, 'algo'),
                   (13, 0, 'algo'), (13, 10, 'algo'), (14, 56, 'risk')],
    ),
    dict(
        name='***ST', key='02', init=1000000.0, role='高频转债', engine='cb2',
        id='00000011-0000-4000-8000-000000000011',
        sid='00000001-0000-4000-8000-000000000001',
        core_w=0.0, vol=0.0, tag='***ST-v20.8',
        strategy='高频转债 v20.8（券商 0.1‰/边=1bp，09:22 一个进程管到 14:55）。A 段（唯一主引擎）：09:24:56 抓竞价基准 → 09:25:01 起等定盘 open 落地 → gap=open/昨收−1 落在 −6.0%~−0.2% 且昨日跌幅不低于 −5% → 复合分 0.4·z(−gap)+0.4·z(mom5)+0.2·z(amt20) 选前 5 只 → 限价=昨收 → 09:30:30 撤未成交 → 10:30 全部卖出；单票≤45%、总敞口≤90%；v20.8 起接入学习层（evolution 的 max_pos/max_w/module_scale 只收紧不放宽）。B 段：09:35–14:40 触价网，跌破昨收 −6.5% 接（开盘低开≤−0.4% 的券跳过），单笔 20%、持 10 分钟、最多 3 笔。C 段做市 v20.7 起关停（197 轮实测恒负）。',
        cycle='09:22 拉起 → 09:24:56 抓竞价基准 → 09:25:01 起等定盘 open → 用 open 选券挂限价=昨收买单 → 09:30:30 撤未成交 → 10:30 卖出（A 段）→ 09:35-14:40 触价网（B 段，与 A 段并行）→ 14:55 退出（C 段做市 v20.7 已关停）',
        timetable=[(9, 22, 'auction'), (9, 35, 'algo'), (10, 30, 'algo'),
                   (13, 0, 'algo'), (13, 10, 'algo'), (14, 56, 'risk')],
    ),
]

for a in ACCOUNTS:
    # v22.2：允许工程目录覆盖（同一引擎克隆到另一个账户时 project 不再等于 sid）
    a.setdefault('project', os.path.join(PROJECTS, a['sid']))
    if a.get('ns'):
        ns = a['ns']
        a.setdefault('state', os.path.join(LOGS, 'cb2{}_v14_state.json'.format(ns)))
        a.setdefault('log', os.path.join(LOGS, 'cb2{}_v14.log'.format(ns)))
    else:
        a.setdefault('state', os.path.join(
            LOGS, {'01': 'dp_state_01.json', '02': 'cb2_v14_state.json'}[a['key']]))
        a.setdefault('log', os.path.join(
            LOGS, {'01': 'dp_01.log', '02': 'cb2_v14.log'}[a['key']]))
    a['heartbeat'] = os.path.join(LOGS, 'heartbeat_{}.txt'.format(a['key']))
    # v22.2：快速心跳与策略 FAST_BEAT 同一路径。克隆机按命名空间写成
    # fast_beat_02<b>.txt，而普通心跳仍按账户 key 写 heartbeat_01.txt。
    if a.get('ns'):
        a.setdefault('fast_beat', os.path.join(
            LOGS, 'fast_beat_02{}.txt'.format(a['ns'])))
    else:
        a.setdefault('fast_beat', os.path.join(LOGS, 'fast_beat_{}.txt'.format(a['key'])))

BY_NAME = {a['name']: a for a in ACCOUNTS}


def ids():
    return {a['name']: a['id'] for a in ACCOUNTS}


