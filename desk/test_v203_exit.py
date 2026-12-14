# coding=utf-8
"""v20.3/v20.4：出场时点与止损宽度的回归测试

这两条是 A 段收益的两根支柱，且都极容易被"优化"回去：
  1) 出场 09:31 → 10:00：单笔 +59.7bp → +110.7bp（98 日 441 笔）
  2) 止损必须保持灾难级（-6%）：任何 -0.4%~-1.5% 的"合理止损"都会让收益回到 09:31 以下
     （-0.4% 只有 +0.428%/日，比不加时段的 09:31 还低）
"""
from __future__ import print_function


def load():
    import test_v184_mm as base
    return base.load()


def main():
    mod = load()
    ok = fail = 0

    def check(name, cond, detail=''):
        nonlocal ok, fail
        if cond:
            ok += 1
            print('  ok   %s' % name)
        else:
            fail += 1
            print('  FAIL %s  %s' % (name, detail))

    print('【1】时点')
    check('EXIT_HM = 10:30（v20.4 饱和点）', mod.EXIT_HM == 10 * 60 + 30, mod.EXIT_HM)
    check('早于 DONE_HM(11:29)', mod.EXIT_HM < mod.DONE_HM, (mod.EXIT_HM, mod.DONE_HM))
    check('晚于撤单线 09:30:30', mod.CANCEL_AT < mod.EXIT_HM * 60, (mod.CANCEL_AT, mod.EXIT_HM))
    # v20.4 起 A 段持仓覆盖 09:33-10:30，与做市/网格并行。这是刻意设计：
    # 做市只用自己 2% 的额度、只卖自己的持仓；网格在 10:30 前会因现金不足不触发，
    # 代价可接受（网格是少数深跌日才用的网），换来 A 段单笔从 +59.7bp 到 +134.7bp。
    check('跨过做市起点 09:33（并行）', mod.EXIT_HM > mod.MM_START, (mod.EXIT_HM, mod.MM_START))
    check('跨过网格起点 09:35（并行）', mod.EXIT_HM > mod.GRID_START, (mod.EXIT_HM, mod.GRID_START))

    print('\n【2】出场判定')
    d = mod._exit_deadline({'X': {'entry': 100.0, 'stop': -0.06}}, {})
    check('恒返回 EXIT_HM（无条件出场）', d == mod.EXIT_HM, d)
    d2 = mod._exit_deadline({}, {})
    check('空持仓也不炸', d2 == mod.EXIT_HM, d2)

    print('\n【3】止损必须是灾难级')
    check('STOP_LOSS <= -5%', mod.STOP_LOSS <= -0.05, mod.STOP_LOSS)
    check('不是 -0.4%~-1.5% 的噪声线',
          mod.STOP_LOSS <= -0.05,
          '若收窄到 -0.4%%/-0.6%%/-0.8%%/-1.0%%/-1.5%%，日收益会掉到 '
          '+0.43/+0.51/+0.53/+0.58/+0.69%%，全部低于 09:31 的 +0.52%% 或无止损的 +0.97%%')

    print('\n【4】日亏熔断仍在（组合级保护，不是单票止损）')
    check('DAY_LOSS_LIMIT = 2.5%', abs(mod.DAY_LOSS_LIMIT - 0.025) < 1e-12, mod.DAY_LOSS_LIMIT)
    check('熔断线宽于 10:00 长持的历史最差日(-1.46%)',
          mod.DAY_LOSS_LIMIT > 0.0146, mod.DAY_LOSS_LIMIT)

    print('\n通过 %d，失败 %d' % (ok, fail))
    raise SystemExit(1 if fail else 0)


if __name__ == '__main__':
    main()