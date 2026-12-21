# coding=utf-8
"""现役仿真账户的唯一清单。

改账户只改这一个文件：守护进程、账链接、体检、日报四处都从它取。
每加一个账户，先建号、再注册策略（/v3/strategies），把 strategy_id 填进来，
然后跑 gen_two_accounts.py 的同类脚本生成本地策略目录。
"""
import os

BASE = os.path.dirname(os.path.abspath(__file__))
PROJECTS = r'C:\Users\user\.emgm3\projects'
LOGS = os.path.join(BASE, 'logs')

ACCOUNTS = [
    dict(
        name='**ST', key='01', init=1000000.0, role='进攻',
        id='00000008-0000-4000-8000-000000000008',
        sid='00000002-0000-4000-8000-000000000002',
        core_w=0.0, vol=0.0,
        strategy='进攻盘 v69（多引擎：打板主仓只做2-3板，首板仅留同板块≥3只涨停的10cm主板主线补位，20cm/30cm首板不接；最多4只18%；同行业最多2只；沪深300 MA20 指数闸·跌破1%才关；B炸板低吸默认关闭；0-100情绪分决定2/3/4只；宽度修复日压到3只16%，极窄高度3只15%；盘中涨停峰值回落/炸板潮自动停新开；龙虎榜知名席位净卖≥3000万一票否决；隔日09:35兑现·日亏5%停手；evolution.py 次日自适应风险缩放）',
        cycle='每交易日 09:35—14:55 盘中连续扫描，10秒一轮；14:55 停止新开'),
    dict(
        name='***ST', key='02', init=1000000.0, role='稳健',
        id='00000005-0000-4000-8000-000000000005',
        sid='00000001-0000-4000-8000-000000000001',
        core_w=0.0, vol=0.0,
        strategy='稳健盘 v8（可转债高频T+0：120只流动性池·突破/回踩·最多10只各8.5%·总仓位硬上限85%·09:35-10:00≤50%/10:00-10:30≤65%/10:30-14:00≤80%/14:00后≤85%·按个券20日波动自适应止损1.0%-2.5%·+2.5%止盈/+1.5%后移动止盈·价格上限按盘前研究条160/150/140动态调整·150元以上仅2只各6%·20日内有赎回公告不新开·盘口价差>0.6%不做·盘口失衡/成交额流速/加速度过滤·转债宽度峰值回落30%停新开·止损后15分钟冷却·14:55全平·evolution.py 次日自适应风险缩放）',
        cycle='每交易日 09:35—14:55 盘中连续扫描，持仓10秒/全市场20秒；14:55 全平'),
]

for a in ACCOUNTS:
    a['project'] = os.path.join(PROJECTS, a['sid'])
    # runner 判断“今天是否已完成”必须和策略实际写的状态文件一致
    a['state'] = os.path.join(LOGS, {'01': 'dp_state_01.json', '02': 'cb2_state.json'}[a['key']])
    a['heartbeat'] = os.path.join(LOGS, 'heartbeat_{}.txt'.format(a['key']))
    # 日报/体检直接读策略自己的日志，不再按显示名拼文件名（* 在 Windows 下非法）
    a['log'] = os.path.join(LOGS, {'01': 'dp_01.log', '02': 'cb2.log'}[a['key']])

BY_NAME = {a['name']: a for a in ACCOUNTS}


def ids():
    return {a['name']: a['id'] for a in ACCOUNTS}




