# coding=utf-8
"""v22.3 运维自检：账户清单热更新、克隆心跳路径与看板冻结核对。"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
if BASE not in sys.path:
    sys.path.insert(0, BASE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import runner
import health

PASS = 0
FAIL = 0


def ck(cond, name, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('PASS %s %s' % (name, detail))
    else:
        FAIL += 1
        print('FAIL %s %s' % (name, detail))


# 1) 克隆/常规快速心跳路径
ck(os.path.basename(runner.fast_beat_path('**ST')) == 'fast_beat_02b.txt',
   '01 快速心跳路径', runner.fast_beat_path('**ST'))
ck(os.path.basename(runner.fast_beat_path('***ST')) == 'fast_beat_02.txt',
   '02 快速心跳路径', runner.fast_beat_path('***ST'))
ck(not runner.fast_beat_path_mismatches(), '路径规则自检', str(runner.fast_beat_path_mismatches()))

# 2) live_accounts.py 变更后热更新 TASKS，且不改动磁盘生产文件
orig_accounts = runner.LIVE_ACCOUNTS
orig_by = runner.LIVE_BY_NAME
orig_tasks = runner.TASKS
orig_file = runner.LIVE_FILE
orig_stamp = runner._LIVE_STAMP
orig_log_dir = runner.LOG_DIR
tmpdir = tempfile.mkdtemp(prefix='v223_')
try:
    tmp_live = os.path.join(tmpdir, 'live_accounts.py')
    shutil.copyfile(os.path.join(BASE, 'live_accounts.py'), tmp_live)
    txt = io.open(tmp_live, encoding='utf-8').read().replace("**ST-v21.5", "**ST-v21.6-test", 1)
    io.open(tmp_live, 'w', encoding='utf-8').write(txt)
    runner.LIVE_FILE = tmp_live
    runner.LOG_DIR = tmpdir
    runner._LIVE_STAMP = None
    changed = runner.reload_live_accounts_if_changed(force=True)
    ck(changed, '热更新返回 True', '')
    ck(len(runner.TASKS) == 2 and runner.TASKS[0]['tag'] == '**ST-v21.6-test',
       '热更新刷新 TASKS', str([t.get('tag') for t in runner.TASKS]))
    ck(runner.LIVE_BY_NAME['**ST']['tag'] == '**ST-v21.6-test',
       '热更新刷新 LIVE_BY_NAME', runner.LIVE_BY_NAME['**ST']['tag'])
    same = runner.reload_live_accounts_if_changed()
    ck(not same, '未变更不重复重载', '')
finally:
    runner.LIVE_ACCOUNTS = orig_accounts
    runner.LIVE_BY_NAME = orig_by
    runner.TASKS = orig_tasks
    runner.LIVE_FILE = orig_file
    runner._LIVE_STAMP = orig_stamp
    runner.LOG_DIR = orig_log_dir
    shutil.rmtree(tmpdir, ignore_errors=True)

# 3) 看板冻结参数直接读两个工程 main.py，实际一致
rows = health.frozen_status()
ck(len(rows) == 2 and all(r['ok'] for r in rows),
   '冻结参数 AST 核对', '; '.join('%s:%s' % (r['name'], r['detail']) for r in rows))
html = health._selfcheck_html()
ck('系统自检' in html and 'fast_beat_02b.txt' in html and 'heartbeat_01.txt' in html,
   '看板自检区块', '含 01 快速/普通心跳路径')
ck('冻结参数全部一致' in html, '看板冻结徽标', '全部一致')
src = io.open(os.path.join(HERE, 'health.py'), encoding='utf-8').read()
ck('class="rule" style="margin-bottom:10px" class=' not in src,
   '看板 HTML 无重复 class 属性', '')

# 4) 收盘后执行质量报告已接入 runner，且能同时扫描两个账户审计日志
ck(any(row[2] == 'exec_quality' for row in runner.DAILY_JOBS),
   '执行质量报告已接入收盘任务', str([r[:3] for r in runner.DAILY_JOBS if r[2] == 'exec_quality']))
tmp_out = os.path.join(tempfile.gettempdir(), 'v223_exec_quality.json')
try:
    p = subprocess.run([sys.executable, os.path.join(HERE, 'execution_quality_report.py'),
                        '--out', tmp_out], capture_output=True, text=True,
                       encoding='utf-8', errors='replace', timeout=30,
                       env=dict(os.environ, PYTHONIOENCODING='utf-8'))
    ck(p.returncode == 0 and os.path.isfile(tmp_out),
       '执行质量报告可运行', (p.stdout or p.stderr or '')[:120])
    if os.path.isfile(tmp_out):
        d = json.load(io.open(tmp_out, encoding='utf-8'))
        ck('audit_files' in d and 'summary_all' in d, '执行质量报告结构', str(d.get('audit_files')))
except Exception as exc:
    ck(False, '执行质量报告可运行', repr(exc))
finally:
    try:
        os.remove(tmp_out)
    except OSError:
        pass

print('\n通过 %d，失败 %d' % (PASS, FAIL))
sys.exit(0 if FAIL == 0 else 1)