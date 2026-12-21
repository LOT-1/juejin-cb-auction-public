# -*- coding: utf-8 -*-
"""修正安全闸：补 datetime/timedelta 导入，并让新鲜度校验在日历取不到时
退回"上一个工作日"，而不是直接放行（安全闸不能默认开门）。"""
import io
import re
import sys

FILES = [r'C:\Users\user\.emgm3\projects\00000003-0000-4000-8000-000000000003\main.py',
         r'C:\Users\user\.emgm3\projects\00000004-0000-4000-8000-000000000004\main.py']

NEW_FRESH = '''def _data_fresh():
    """行情新鲜度：最后一根日线至少要覆盖上一个交易日。
    断线时掘金会静默返回几周前的数据，不检查就会按旧价下单。"""
    today = datetime.now().date()
    try:
        if CAL_DIR not in sys.path:
            sys.path.insert(0, CAL_DIR)
        from trading_calendar import prev_trading_day
        want = prev_trading_day(today)
    except Exception as exc:
        print('交易日历不可用（{}），退回按工作日计算'.format(exc))
        want = today - timedelta(days=1)
        while want.weekday() >= 5:
            want -= timedelta(days=1)
    df = _close_df(BENCH, 60)
    if df is None or not len(df):
        return False, '基准 {} 取不到日线'.format(BENCH)
    last = pd.to_datetime(df['eob'].iloc[-1]).date()
    if last < want:
        return False, '行情停在 {}，应至少到 {}'.format(last, want)
    return True, '最后日线 {}'.format(last)
'''


def patch(path):
    with io.open(path, encoding='utf-8') as f:
        text = f.read()

    if 'from datetime import' not in text:
        text = text.replace('import time\n',
                            'import time\nfrom datetime import datetime, timedelta\n', 1)
    elif 'timedelta' not in text.split('\n')[0:30].__str__():
        text = re.sub(r'from datetime import datetime\\b(?!, timedelta)',
                      'from datetime import datetime, timedelta', text, count=1)

    start = text.index('def _data_fresh():')
    end = text.index('def _nav_guard():')
    text = text[:start] + NEW_FRESH + '\n\n' + text[end:]

    with io.open(path, 'w', encoding='utf-8') as f:
        f.write(text)
    print('已修正 %s' % path)


if __name__ == '__main__':
    for p in FILES:
        patch(p)
