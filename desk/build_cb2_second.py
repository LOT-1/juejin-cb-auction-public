# -*- coding: utf-8 -*-
"""从 02 主策略生成第二个可转债仿真账户策略（命名空间隔离）。

用途：把闲置的 **ST 账户改跑已验证的 02 转债竞价主引擎，资金从结构性
亏损的 01 进攻盘撤出。生成的 main.py 与 02 唯一区别只有四处：
  1. ACCOUNT_ID → 目标账户
  2. TAG → 版本闸
  3. 状态/日志/审计/心跳文件名按 CB2_NS 命名空间隔离，绝不覆盖 02 的状态
  4. 日线缓存与热加载参数共享（只读或同策略共用），避免重复预热

用法：
  python build_cb2_second.py --src <02 main.py> --dst-dir <新工程目录>
      --account-id <目标账户ID> --tag **ST-v21.5 --ns b
"""
from __future__ import print_function

import argparse
import io
import os


OLD_BLOCK = """ACCOUNT_ID = '00000011-0000-4000-8000-000000000011'
TAG = '***ST-v20.8'
LOG_DIR = os.environ.get('CB2_LOG_DIR') or os.path.join(BASE, 'logs')   # 环境变量仅供测试隔离
STATE_PATH = os.path.join(LOG_DIR, 'cb2_v14_state.json')
CACHE_PATH = os.path.join(LOG_DIR, 'cb2_daily_v9.json')
LOG_PATH = os.path.join(LOG_DIR, 'cb2_v14.log')
FAST_BEAT = os.path.join(LOG_DIR, 'fast_beat_02.txt')
AUDIT_PATH = os.path.join(LOG_DIR, 'cb_auction_audit.jsonl')
KILL_PATH = os.path.join(LOG_DIR, 'cb_auction.off')
"""

NEW_BLOCK = """ACCOUNT_ID = '__ACCOUNT_ID__'
TAG = '__TAG__'
LOG_DIR = os.environ.get('CB2_LOG_DIR') or os.path.join(BASE, 'logs')   # 环境变量仅供测试隔离
CB2_NS = os.environ.get('CB2_NS') or '__NS__'
_NSFIX = ('_' + CB2_NS) if CB2_NS else ''
STATE_PATH = os.path.join(LOG_DIR, 'cb2{}_v14_state.json'.format(CB2_NS))
CACHE_PATH = os.path.join(LOG_DIR, 'cb2_daily_v9.json')          # 与 02 共享盘前预热结果
LOG_PATH = os.path.join(LOG_DIR, 'cb2{}_v14.log'.format(CB2_NS))
FAST_BEAT = os.path.join(LOG_DIR, 'fast_beat_02{}.txt'.format(CB2_NS))
AUDIT_PATH = os.path.join(LOG_DIR, 'cb_auction_audit{}.jsonl'.format(_NSFIX))
KILL_PATH = os.path.join(LOG_DIR, 'cb_auction.off')              # 总停手开关，两账户共用
"""

# 其余会写入 LOG_DIR 的模块文件，同样按命名空间隔离，避免两账户互相覆盖。
OLD_MM_PARAMS = "MM_PARAMS = os.path.join(LOG_DIR, 'cb2_params.json')"
OLD_MM_BOOK = "MM_BOOK = os.path.join(LOG_DIR, 'mm_rounds.jsonl')"
OLD_SR_BOOK = "SR_BOOK = os.path.join(LOG_DIR, 'sr_signals.jsonl')"


def build(src, dst_dir, account_id, tag, ns):
    with io.open(src, 'r', encoding='utf-8') as fh:
        text = fh.read()
    if OLD_BLOCK not in text:
        raise SystemExit('源文件常量块不匹配，拒绝生成')
    if text.count(OLD_BLOCK) != 1:
        raise SystemExit('源文件常量块出现多次，拒绝生成')
    new_block = (NEW_BLOCK.replace('__ACCOUNT_ID__', account_id)
                 .replace('__TAG__', tag).replace('__NS__', ns))
    text = text.replace(OLD_BLOCK, new_block, 1)
    if OLD_MM_BOOK not in text or OLD_SR_BOOK not in text:
        raise SystemExit('源文件 MM_BOOK / SR_BOOK 常量块不匹配，拒绝生成')
    text = text.replace(OLD_MM_BOOK,
                        "MM_BOOK = os.path.join(LOG_DIR, 'mm_rounds{}.jsonl'.format(_NSFIX))", 1)
    text = text.replace(OLD_SR_BOOK,
                        "SR_BOOK = os.path.join(LOG_DIR, 'sr_signals{}.jsonl'.format(_NSFIX))", 1)
    # 学习层参数按账户 key 取：02 读 '02'，01 克隆机读自己独立的 '01'
    old_adapt = "ADAPT_CACHE = evolution.load('02') if evolution is not None else {}"
    new_adapt = "ADAPT_CACHE = evolution.load('01') if evolution is not None else {}"
    if old_adapt not in text:
        raise SystemExit('源文件学习层参数读取行不匹配，拒绝生成')
    text = text.replace(old_adapt, new_adapt, 1)
    # v22.6：01 作为执行 A/B 实验组，限价 = min(昨收, 开盘×1.002)，02 仍锚昨收。
    if 'AUC_LIM_ANCHOR_OPEN' not in text:
        old_lim_const = 'AUC_LIM_PREM = 0.000'
        if old_lim_const not in text:
            raise SystemExit('源文件 AUC_LIM_PREM 锚点不匹配，无法注入限价 A/B')
        text = text.replace(old_lim_const, old_lim_const + '\n'
                            'AUC_LIM_ANCHOR_OPEN = True            # v22.6 01 A/B：限价=min(昨收, 开盘×1.002)\n'
                            'AUC_LIM_OPEN_PREM = 0.002', 1)
        old_lim_line = ('            lim = _pre * (1.0 + AUC_LIM_PREM) if _pre > 0 else 0.0')
        new_lim_line = ('            if _pre > 0 and opens.get(sym, 0.0) > 0:\n'
                        '                lim = min(_pre * (1.0 + AUC_LIM_PREM), opens[sym] * (1.0 + AUC_LIM_OPEN_PREM))\n'
                        '            else:\n'
                        '                lim = _pre * (1.0 + AUC_LIM_PREM) if _pre > 0 else 0.0')
        if old_lim_line not in text:
            raise SystemExit('源文件 _plan 限价行不匹配，无法注入限价 A/B')
        text = text.replace(old_lim_line, new_lim_line, 1)
    # 头部标注：一眼能看出这是克隆机，不和责任 02 混。
    marker = '"""02 可转债 v21.5'
    if marker in text:
        text = text.replace(
            marker,
            '"""01 转债二号（由 02 v21.5 克隆；命名空间 {}）· 09:25 定盘后选券，限价=min(昨收,开盘×1.002)，10:30 卖出\n\n'
            '克隆说明：仅 ACCOUNT_ID/TAG/状态文件名/限价锚不同（v22.6 A/B）；日线缓存与参数共享 02；\n'
            '所有信号、门槛、仓位、出场与 02 v21.5 保持一致。\n\n原文档：02 可转债 v21.5'.format(ns),
            1)
    os.makedirs(dst_dir, exist_ok=True)
    dst = os.path.join(dst_dir, 'main.py')
    # 原子替换，防止生成过程被打断留下半个文件
    tmp = dst + '.tmp'
    with io.open(tmp, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(text)
    os.replace(tmp, dst)
    return dst


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True)
    ap.add_argument('--dst-dir', required=True)
    ap.add_argument('--account-id', required=True)
    ap.add_argument('--tag', default='**ST-v21.5')
    ap.add_argument('--ns', default='b')
    a = ap.parse_args()
    dst = build(a.src, a.dst_dir, a.account_id, a.tag, a.ns)
    print('OK', dst, os.path.getsize(dst))


if __name__ == '__main__':
    main()