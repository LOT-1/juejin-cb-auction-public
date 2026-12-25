# coding=utf-8
r"""外部掘金终端路径配置。

公开仓的 39 个集成测试依赖本机掘金终端安装目录（原硬编码为 C:\Users\user\掘金
与 C:\Users\user\.emgm3）。设置 GM_HOME / EMGM3_HOME 即可指向任意安装位置；
未设置时保留历史默认值，不破坏原有本机行为。
"""
import os

GM_HOME = os.environ.get("GM_HOME") or r"C:\Users\user\掘金"
EMGM3_HOME = os.environ.get("EMGM3_HOME") or r"C:\Users\user\.emgm3"


def external_deps_available():
    """外部终端是否可用。用于 runner 区分 SKIP 与真实 FAIL。"""
    return os.path.isdir(GM_HOME) or os.path.isdir(EMGM3_HOME)
