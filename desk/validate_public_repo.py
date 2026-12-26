# coding=utf-8
"""公开策略仓库质量门禁：结构、文档链接、Python/JSON、疑似敏感残留。

用法：python desk\\validate_public_repo.py
退出码 0 表示全部通过；非 0 时逐条打印问题。
"""
from __future__ import print_function

import io
import json
import os
import py_compile
import re
import sys
from urllib.parse import unquote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

REQUIRED = [
    'README.md', 'README_EN.md',
    'desk/shadow_v16_collect.py',
    'desk/shadow_v16_analyze.py',
    'docs/OPERATIONS.md', 'docs/CHANGELOG.md', 'docs/README.md',
    'docs/17v23.2.1黄金闸口径修正与整理_20261224.md',
    'docs/18仓库整理与经验沉淀_20261224.md',
    'docs/19理论_v2.9执行边界与策略治理_20261224.md',
    'docs/20理论_v3.0风险预算与v38宽基ETF_20261224.md',
    'docs/21理论_v3.1注意力溢价与T+1执行边界_20261224.md',
    'docs/22理论_v3.1.1可见的价格与可取的收益_20261224.md',
    'docs/23理论_v3.2情绪的地形与v40状态证据_20261224.md',
    'docs/24理论_v3.3封板的形状与成交选择_20261224.md',
    'docs/25理论_v3.4封板的强度与v42证据_20261224.md',
    'docs/26理论_v3.5流派理论与战法_20261224.md',
    'docs/27理论_v3.6净优势的边界_20261224.md',
    'docs/28工具评估_zzshare数据源接入与边界_20261224.md',
    'docs/29回测证据报告与执行时点审计_20261224.md',
    'docs/32理论_v3.7涨停前路径与回踩容忍_20261225.md',
    'docs/33机构级最小能力栈_组合风险执行容量与研究治理_20261227.md',
    'desk/institutional_risk.py',
    'desk/institutional_capacity.py',
    'desk/institutional_monitor.py',
    'desk/institutional_gate.py',
    'desk/lab_v68_institutional.py',
    'desk/research_v68_institutional.json',
    'desk/test_v235_institutional.py',
    'desk/zzshare_source.py',
    'desk/test_zzshare_source.py',
    'desk/backtest_evidence.py',
    'desk/test_v234_evidence.py',
    'desk/lab_v65_01_execution_price.py',
    'desk/research_v52.py',
    'desk/research_v52_evidence.json',
    'desk/research_v65.json',
    'desk/backtest_v10.py',
    'strategy/02_cb_v20.8_main.py',
    'strategy/01_cb2_second_v21.5_main.py',
    'strategy/01_stock_v79.5_main.py',
    'ops/live_accounts.py', 'ops/runner.py', 'ops/worker.py', 'ops/preflight.py',
    'ops/gm_atexit_guard.py',
    'desk/audit_all.py', 'desk/_runtests.py', 'desk/test_v222_cutover.py',
    'desk/test_v223_ops.py', 'desk/test_v224_exitcode.py',
    'desk/test_v227_safety.py', 'desk/test_v233_gold_lag.py',
    'desk/README.md',
    'ops/sim_report.py',
    'desk/validate_public_repo.py',
]

FORBIDDEN = [
    'README_zh.md',
    'desk/audit_self_cmds.py',
    'ops/说明.md',
]

TEXT_EXT = {'.md', '.txt', '.json', '.jsonl', '.py', '.cff', '.yml', '.yaml',
            '.tex', '.dat', '.gitignore', '.cmd', '.bat', '.html'}

SENSITIVE = [
    (re.compile(r'C:[\\/]+Users[\\/]+(?!(?:user(?![A-Za-z0-9_])|<用户名>))[^\\/\s"\'）]+'), 'non-placeholder user path'),
    (re.compile('Work' + 'Buddy'), 'internal workspace name'),
    (re.compile('2026' + '-11-12-16-01-24'), 'internal workspace timestamp'),
    (re.compile('Dou' + 'bao'), 'local client directory'),
    (re.compile(r'\.doubao[\\/]', re.I), 'local client path'),
    (re.compile(r'doubao\.link', re.I), 'personal cloud report link'),
    (re.compile(r'lcn' + r'xxyqxap03|app_' + r'17khm63ehpx'), 'private report id'),
    (re.compile(r'[A-Za-z0-9._%+-]+@qq\.com', re.I), 'personal QQ email'),
    (re.compile('2793' + '980289'), 'personal account identifier'),
    (re.compile('app_' + '17m2'), 'local project id'),
    (re.compile('client:' + '582478'), 'client id'),
    (re.compile('384' + '58298707572226'), 'session id'),
    (re.compile(r'm_0[A-Za-z0-9]{8,}'), 'agent session id'),
    (re.compile(r'gh[pousr]_[A-Za-z0-9]{20,}'), 'GitHub token'),
    (re.compile(r'github_pat_[A-Za-z0-9_]{20,}'), 'GitHub token'),
    (re.compile(r'em_[A-Za-z0-9]{20,}'), 'API key'),
    (re.compile(r'sk-[A-Za-z0-9]{20,}'), 'API key'),
    # 真实账户/持仓脱敏（2026-12-25 审计新增）
    (re.compile(r'\*{2,}6468|6468\s*账户'), 'real broker account suffix'),
    (re.compile(r'中信建投'), 'real broker name'),
    (re.compile(r'49174(?:\.22)?|49,174'), 'real account principal'),
    (re.compile(r'55508(?:\.07)?|55,508'), 'real mirror initial NAV'),
    (re.compile(r'复制\s*\*{2,}.*真实持仓|真实持仓'), 'real holdings mirror'),
    (re.compile(r'"name"\s*:\s*"芯联集成"|"name"\s*:\s*"埃泰克"'), 'real holding position'),
    (re.compile(r'SHSE\.688469|SHSE\.603293|SHSE\.118070|SZSE\.123286|SHSE\.601238'), 'real holding security code'),
    (re.compile(r'芯联集成|埃泰克|南芯转债|国科转债|广汽集团'), 'real holding name'),
    (re.compile(r'50231\.46|50379\.39|56018\.94|4841'), 'real account snapshot value'),
]

UUID_RE = re.compile(r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}')
PLACEHOLDER_RE = re.compile(r'^000000[0-9a-f]{2}-0000-4000-8000-0000000000[0-9a-f]{2}$')
ALLOWED_UUIDS = {
    # 公开见报/期刊文章的 URL 路径，非个人标识
    'd1220409-a3ed-4d4c-bcfa-8c84e813e2c6',
    '44c2c628-9dee-45e0-b8ab-0f112001e2d9',
}


def walk_files():
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in ('.git', '__pycache__')]
        for f in files:
            yield os.path.relpath(os.path.join(base, f), ROOT).replace(os.sep, '/')


def check_required(errors):
    for rel in REQUIRED:
        if not os.path.isfile(os.path.join(ROOT, rel)):
            errors.append('missing required file: ' + rel)
    for rel in FORBIDDEN:
        if os.path.exists(os.path.join(ROOT, rel)):
            errors.append('forbidden public residue: ' + rel)


def check_readme(errors):
    zh = io.open(os.path.join(ROOT, 'README.md'), encoding='utf-8').read()
    en = io.open(os.path.join(ROOT, 'README_EN.md'), encoding='utf-8').read()
    for token in ('掘金仿真双账户', 'v22.8', 'v21.6', 'v22.2', 'v22.4', '0.5520%',
                  'v23.2.1', '25.34%', '23.24%', '43/43', '23.41%', '01_etf_core_sat_v23.2_main.py',
                  '29回测证据报告与执行时点审计_20261224.md',
                  '18仓库整理与经验沉淀_20261224.md', '19理论_v2.9执行边界与策略治理_20261224.md', '20理论_v3.0风险预算与v38宽基ETF_20261224.md', '21理论_v3.1注意力溢价与T+1执行边界_20261224.md', '22理论_v3.1.1可见的价格与可取的收益_20261224.md', '23理论_v3.2情绪的地形与v40状态证据_20261224.md', '24理论_v3.3封板的形状与成交选择_20261224.md', '25理论_v3.4封板的强度与v42证据_20261224.md', '26理论_v3.5流派理论与战法_20261224.md', '27理论_v3.6净优势的边界_20261224.md', '32理论_v3.7涨停前路径与回踩容忍_20261225.md', '33机构级最小能力栈_组合风险执行容量与研究治理_20261227.md', 'research_v68_institutional.json', 'v2.9', 'v3.0', 'v3.1', 'v3.1.1', 'v3.2', 'v3.3', 'v3.4', 'v3.5', 'v3.6', 'v3.7'):
        if token not in zh:
            errors.append('README.md missing key token: ' + token)
    for token in ('Juejin Dual Paper-Trading System', 'v22.8', 'v21.6', 'v22.2', 'v22.4', '0.5520%',
                  'v23.2.1', '25.34%', '23.24%', '43/43', '23.41%', '01_etf_core_sat_v23.2_main.py',
                  '29回测证据报告与执行时点审计_20261224.md',
                  '18仓库整理与经验沉淀_20261224.md', '19理论_v2.9执行边界与策略治理_20261224.md', '20理论_v3.0风险预算与v38宽基ETF_20261224.md', '21理论_v3.1注意力溢价与T+1执行边界_20261224.md', '22理论_v3.1.1可见的价格与可取的收益_20261224.md', '23理论_v3.2情绪的地形与v40状态证据_20261224.md', '24理论_v3.3封板的形状与成交选择_20261224.md', '25理论_v3.4封板的强度与v42证据_20261224.md', '26理论_v3.5流派理论与战法_20261224.md', '27理论_v3.6净优势的边界_20261224.md', '32理论_v3.7涨停前路径与回踩容忍_20261225.md', '33机构级最小能力栈_组合风险执行容量与研究治理_20261227.md', 'research_v68_institutional.json', 'v2.9', 'v3.0', 'v3.1', 'v3.1.1', 'v3.2', 'v3.3', 'v3.4', 'v3.5', 'v3.6', 'v3.7'):
        if token not in en:
            errors.append('README_EN.md missing key token: ' + token)
    if 'README_zh.md' in zh or 'README_zh.md' in en:
        errors.append('README still references removed README_zh.md')


def check_docs_index(errors):
    """docs/README.md 必须索引 docs 目录内全部专题文档，防止新增文档漏登记。"""
    d = os.path.join(ROOT, 'docs')
    idx_path = os.path.join(d, 'README.md')
    if not os.path.isfile(idx_path):
        return
    idx = io.open(idx_path, encoding='utf-8').read()
    for f in sorted(os.listdir(d)):
        if f.endswith('.md') and f != 'README.md' and f not in idx:
            errors.append('unindexed doc in docs/README.md: ' + f)


def check_markdown(rel, text, errors):
    if text.count('```') % 2:
        errors.append('unbalanced code fence in ' + rel)
    in_fence = False
    fence = None
    display_markers = 0
    for lineno, line in enumerate(text.splitlines(), 1):
        s = line.lstrip()
        if not in_fence and (s.startswith('```') or s.startswith('~~~')):
            in_fence = True
            fence = s[:3]
            continue
        if in_fence:
            if s.startswith(fence):
                in_fence = False
                fence = None
            continue
        if line.strip() == '$$':
            display_markers += 1
            continue
        clean = re.sub(r'`[^`]*`', '', line)
        if '\\(' in clean or '\\)' in clean or '\\[' in clean or '\\]' in clean:
            errors.append('GitHub-incompatible LaTeX delimiter in %s:%d' % (rel, lineno))
        if '$$' in clean:
            errors.append('display math $$ must be on its own line in %s:%d' % (rel, lineno))
        if clean.count('$') % 2:
            errors.append('odd inline $ count in %s:%d' % (rel, lineno))
    if display_markers % 2:
        errors.append('unbalanced display math $$ in ' + rel)
    for macro in ('\\operatorname', '\\DeclareMathOperator'):
        if macro in text:
            errors.append('GitHub-disallowed macro %s in %s' % (macro, rel))
    for m in re.finditer(r'\]\(([^)]+)\)', text):
        target = m.group(1).strip()
        if target.startswith(('http://', 'https://', 'mailto:', '#')):
            continue
        target = unquote(target.split('#')[0])
        if not target:
            continue
        p = os.path.normpath(os.path.join(os.path.dirname(os.path.join(ROOT, rel)), target))
        if not os.path.exists(p):
            errors.append('broken relative link %s in %s' % (target, rel))


def check_sensitive(rel, text, errors):
    for pat, label in SENSITIVE:
        m = pat.search(text)
        if m:
            errors.append('%s residue (%s) in %s' % (label, m.group(0)[:40], rel))
    for m in UUID_RE.finditer(text):
        val = m.group(0)
        if PLACEHOLDER_RE.match(val) or val.lower() in ALLOWED_UUIDS:
            continue
        errors.append('non-placeholder UUID %s in %s' % (val, rel))


def check_research_guards(errors):
    """检查研究层关键修复没有被旧快照覆盖：两条闸都必须滞后 1 日，样本截止日必须存在。"""
    p = os.path.join(ROOT, 'desk', 'strategy_v51.py')
    if os.path.isfile(p):
        t = io.open(p, encoding='utf-8', errors='ignore').read()
        if '.shift(1).fillna(0)' not in t:
            errors.append('desk/strategy_v51.py lost the one-day gold-gate lag')
        if 'g = (panel[GOLD] > panel[GOLD].rolling(gold_ma).mean()).astype(float)\n' in t:
            errors.append('desk/strategy_v51.py still has same-close gold gate')
        if 'on = (panel[RISK] > panel[RISK].rolling(risk_ma).mean()).astype(float)\n' in t:
            errors.append('desk/strategy_v51.py still has same-close risk gate')
        if 'on = (panel[RISK] > panel[RISK].rolling(risk_ma).mean()).astype(float).shift(1).fillna(0)' not in t:
            errors.append('desk/strategy_v51.py lost the one-day risk-gate lag')
        if 'RESEARCH_END' not in t:
            errors.append('desk/strategy_v51.py lost RESEARCH_END')


def main():
    errors = []
    check_required(errors)
    check_readme(errors)
    check_docs_index(errors)
    check_research_guards(errors)
    files = sorted(walk_files())
    checked = 0
    for rel in files:
        path = os.path.join(ROOT, rel.replace('/', os.sep))
        ext = os.path.splitext(rel)[1].lower()
        if ext not in TEXT_EXT and os.path.basename(rel) != '.gitignore':
            continue
        try:
            text = io.open(path, encoding='utf-8').read()
        except UnicodeDecodeError:
            # 旧 Windows 批处理可能为 GBK 编码；按兼容编码读取后仍做残留扫描。
            try:
                text = io.open(path, encoding='gb18030').read()
            except UnicodeDecodeError:
                errors.append('unreadable text file: ' + rel)
                continue
        checked += 1
        if rel != 'desk/validate_public_repo.py':  # 校验规则自身含脱敏词样，不参与扫描
            check_sensitive(rel, text, errors)
        if ext == '.md':
            check_markdown(rel, text, errors)
        elif ext == '.py':
            try:
                py_compile.compile(path, doraise=True)
            except Exception as exc:
                errors.append('python syntax error in %s: %s' % (rel, str(exc)[:160]))
        elif ext == '.json':
            try:
                obj = json.loads(text)
                if not isinstance(obj, (dict, list)):
                    errors.append('JSON root is not object/array: ' + rel)
            except Exception as exc:
                errors.append('invalid JSON %s: %s' % (rel, exc))
        elif ext == '.jsonl':
            for i, ln in enumerate(text.splitlines(), 1):
                if ln.strip():
                    try:
                        json.loads(ln)
                    except Exception as exc:
                        errors.append('invalid JSONL %s:%d: %s' % (rel, i, exc))
    if errors:
        print('PUBLIC VALIDATION FAILED (%d)' % len(errors))
        for e in errors:
            print(' -', e)
        return 1
    print('PUBLIC VALIDATION OK: %d text files, %d required files' % (checked, len(REQUIRED)))
    return 0


if __name__ == '__main__':
    sys.exit(main())