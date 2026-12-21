# -*- coding: utf-8 -*-
"""v18.1 补丁二：把池子存进 state 供网格复用，并给网格加自建池子兜底。"""
import io

P = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'
src = io.open(P, encoding='utf-8').read()

OLD = """        _log('v16 竞价阶段 标的{}只（额>=2000万 价{:.0f}-{:.0f} 昨日振幅<={:.0%}）'.format(
            len(uni), PRICE_MIN, PRICE_MAX, RANGE_MAX))"""
NEW = """        _log('v16 竞价阶段 标的{}只（额>=2000万 价{:.0f}-{:.0f} 昨日振幅<={:.0%}）'.format(
            len(uni), PRICE_MIN, PRICE_MAX, RANGE_MAX))
        state['uni'] = uni          # v18.1：池子落盘，09:35 之后的触价网直接复用"""
assert src.count(OLD) == 1, '锚点 1 不唯一'
src = src.replace(OLD, NEW)

OLD2 = """    ents = g.get('pos') or {}
    uni = state.get('uni') or {}
    if not uni:
        return"""
NEW2 = """    ents = g.get('pos') or {}
    uni = state.get('uni') or {}
    if not uni:
        # 09:35 单独启动（09:22 进程已退出）时的兜底：自己重建池子
        try:
            uni = _universe(_daily_cache())
            state['uni'] = uni
            _save(state)
            _log('v18.1 网格自建池子 {} 只'.format(len(uni)))
        except Exception as exc:
            _log('v18.1 网格建池失败：{}'.format(exc))
            return"""
assert src.count(OLD2) == 1, '锚点 2 不唯一'
src = src.replace(OLD2, NEW2)

io.open(P, 'w', encoding='utf-8').write(src)
print('已写入 %d 字符' % len(src))
