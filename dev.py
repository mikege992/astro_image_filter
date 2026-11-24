#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dev.py —— 项目统一开发入口（唯一命令入口）

背景
----
本项目历史上有两套零散的验证脚本：`_selftests/` 下 24 个 `_selftest_*.py`，以及 `_dev/` 下
数十个 `_check_*` / `_verify_*`，靠人工挑或用 `_dev/_run_all_selftests.py` 全量串行跑
（每个用例 180s 超时，最坏 80+ 分钟）。直接后果是「改一行代码也要等很久」。

本文件把验证收敛成**一个入口、三个档位**，并补上历史脚本缺的三样东西：
硬超时、超时后杀**进程树**（防 `pythonw.exe` 假死堆积）、并行执行。

用法
----
    python dev.py verify            # 默认：快速集（目标 < 90 秒）
    python dev.py verify --all      # 全量（换版本 / 大改时用）
    python dev.py verify --tier full
    python dev.py verify --only cover --only layout   # 只跑名字含关键字的
    python dev.py verify --exclude probe
    python dev.py verify --list     # 列出全部用例、档位与最近耗时
    python dev.py compile           # 生产源码一次 py_compile
    python dev.py smoke             # 离屏启动冒烟（主程序 + 画布模块）
    python dev.py lint              # 静态检查（ruff，需先 `python dev.py setup`）
    python dev.py setup             # 一次性：在隔离 venv 内安装 lint 工具
    python dev.py check             # compile + lint + verify（提交流程一把梭）

约定
----
- 解释器默认用「真机解释器」（带 PySide6 / numpy / cv2 / astropy）；
  未找到时回退当前解释器，并打印一行提示。
- 每个用例都在**离屏 + 隔离配置目录**下运行，不弹窗、不污染真实配置。
- 超时（默认 120s）会杀掉整棵进程树，绝不留下僵尸进程。
- 耗时缓存到 `.devcache/timings.json`，用于 `--list` 与快速集排序。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CACHE_DIR = ROOT / ".devcache"
TIMING_FILE = CACHE_DIR / "timings.json"

# ---------------------------------------------------------------------------
# 解释器
# ---------------------------------------------------------------------------

REAL_PYTHON = Path(r"C:\Users\Administrator\AppData\Local\Python\bin\python.exe")


def pick_python(override: str | None = None) -> str:
    """选解释器：命令行 > 真机解释器 > 当前解释器。"""
    if override:
        return override
    if REAL_PYTHON.exists():
        return str(REAL_PYTHON)
    return sys.executable


# ---------------------------------------------------------------------------
# 用例发现
# ---------------------------------------------------------------------------

VERIFY_GLOBS = [
    ("_selftests/_selftest_*.py", "_selftests"),
    ("_dev/_check_*.py", "_dev"),
    ("_dev/_verify_*.py", "_dev"),
]
# 明确排除：一次性探针 / 截图脚本（跑完即废，不进验证集）
VERIFY_EXCLUDE = ("_probe_", "_shot_", "_bench_", "_scan_", "_run_all_selftests")


def discover_tests() -> list[Path]:
    found: list[Path] = []
    for pattern, _ in VERIFY_GLOBS:
        for p in sorted(ROOT.glob(pattern)):
            if any(x in p.name for x in VERIFY_EXCLUDE):
                continue
            found.append(p)
    return found


# 快速集：覆盖「改动最容易碰到」的核心不变量，且单跑都要足够快。
# 名字为脚本基名。可用 `python dev.py verify --list` 查看实测耗时后调整。
FAST_SET = {
    "_selftest_version.py",
    "_selftest_3067_consistency.py",
    "_check_canvas_star.py",
    "_check_canvas_snap.py",
    "_check_canvas_p1to6.py",
    "_check_canvas_io.py",
}


def tier_of(path: Path) -> str:
    return "fast" if path.name in FAST_SET else "full"


# ---------------------------------------------------------------------------
# 运行单个用例
# ---------------------------------------------------------------------------

def _extract_score(text: str) -> str:
    """从输出里抓 `n/m` 形式的通过计数；抓不到就给末个非空行摘要。"""
    import re

    pairs = re.findall(r"(\d+)\s*/\s*(\d+)", text)
    if pairs:
        a, b = pairs[-1]
        return f"{a}/{b}"
    for line in reversed(text.strip().splitlines()):
        s = line.strip()
        if s:
            return s[:70]
    return ""


def _kill_tree(proc: subprocess.Popen) -> None:
    """杀掉整棵进程树（Windows 用 taskkill /T，POSIX 用 killpg）。"""
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
            )
        else:
            import signal

            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except Exception:
        pass
    try:
        proc.kill()
    except Exception:
        pass


def run_one(path: Path, python: str, timeout: int) -> dict:
    """跑一个用例，返回 {name, verdict, secs, score, tail}。"""
    cfg_dir = tempfile.mkdtemp(prefix="astr_dev_cfg_")
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["ASTRO_FILTER_CONFIG_DIR"] = cfg_dir
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONIOENCODING"] = "utf-8"

    kwargs: dict = {}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP

    t0 = time.time()
    try:
        proc = subprocess.Popen(
            [python, "-u", str(path)],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            **kwargs,
        )
    except Exception as exc:  # 解释器都起不来
        shutil.rmtree(cfg_dir, ignore_errors=True)
        return {"name": path.name, "verdict": "ERR", "secs": 0.0,
                "score": str(exc)[:70]}

    try:
        out, _ = proc.communicate(timeout=timeout)
        secs = time.time() - t0
        text = out or ""
        rc = proc.returncode
        bad = ("Traceback" in text) or ("FAIL" in text and "PASS" not in text)
        verdict = "PASS" if (rc == 0 and not bad) else "FAIL"
        res = {"name": path.name, "verdict": verdict, "secs": secs,
               "score": _extract_score(text)}
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        res = {"name": path.name, "verdict": "TIMEOUT", "secs": float(timeout),
               "score": f"超过 {timeout}s 已终止"}
    finally:
        shutil.rmtree(cfg_dir, ignore_errors=True)

    return res


# ---------------------------------------------------------------------------
# 耗时缓存
# ---------------------------------------------------------------------------


def load_timings() -> dict:
    try:
        return json.loads(TIMING_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_timings(timings: dict) -> None:
    try:
        CACHE_DIR.mkdir(exist_ok=True)
        TIMING_FILE.write_text(
            json.dumps(timings, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 子命令：verify
# ---------------------------------------------------------------------------

_COLOR = {
    "PASS": "\033[32m",
    "FAIL": "\033[31m",
    "TIMEOUT": "\033[33m",
    "ERR": "\033[31m",
}
_RESET = "\033[0m"


def _paint(verdict: str) -> str:
    if not sys.stdout.isatty():
        return verdict
    return f"{_COLOR.get(verdict, '')}{verdict}{_RESET}"


def cmd_verify(args) -> int:
    python = pick_python(args.py)
    tests = discover_tests()

    if args.only:
        tests = [t for t in tests if any(k.lower() in t.name.lower() for k in args.only)]
    if args.exclude:
        tests = [t for t in tests if not any(k.lower() in t.name.lower() for k in args.exclude)]

    timings = load_timings()

    if args.list:
        print(f"{'档位':<6}{'最近耗时':>10}  用例")
        print("-" * 64)
        for t in sorted(tests, key=lambda p: (tier_of(p) != "fast", timings.get(p.name, 0))):
            secs = timings.get(t.name)
            s = f"{secs:.1f}s" if isinstance(secs, (int, float)) else "—"
            print(f"{tier_of(t):<6}{s:>10}  {t.name}")
        print("-" * 64)
        print(f"共 {len(tests)} 个用例（verify 默认只跑 fast 档；--all 跑全部）")
        return 0

    if args.tier == "fast":
        tests = [t for t in tests if tier_of(t) == "fast"]
    elif args.tier == "full":
        tests = [t for t in tests if tier_of(t) == "full"]

    if not tests:
        print("没有匹配的用例。")
        return 0

    print(f"解释器：{python}")
    print(f"档位：{args.tier}　用例数：{len(tests)}　并行：{args.jobs}　超时：{args.timeout}s")
    print("-" * 64)

    t0 = time.time()
    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        futures = [pool.submit(run_one, t, python, args.timeout) for t in tests]
        for fut in futures:
            r = fut.result()
            results.append(r)
            print(f"[{_paint(r['verdict']):<14}] {r['secs']:6.1f}s  "
                  f"{r['name']:<38} {r['score']}")

    total = time.time() - t0

    # 更新耗时缓存
    for r in results:
        if r["verdict"] in ("PASS", "FAIL"):
            timings[r["name"]] = round(r["secs"], 2)
    save_timings(timings)

    ok = sum(1 for r in results if r["verdict"] == "PASS")
    bad = [r for r in results if r["verdict"] != "PASS"]
    print("-" * 64)
    print(f"合计 {len(results)} 个用例：通过 {ok}，异常 {len(bad)}，用时 {total:.1f}s")
    for r in sorted(bad, key=lambda x: x["name"]):
        print(f"  ! {r['verdict']:<8} {r['name']}  {r['score']}")
    return 0 if not bad else 1


# ---------------------------------------------------------------------------
# 子命令：compile / smoke / lint / setup
# ---------------------------------------------------------------------------

# 生产源码（不含测试脚本、不含旧版归档）
PRODUCTION_SOURCES = [
    "astro_filter_gui_qt.py",
    "pipeline_runner.py",
    "settings_page_qt.py",
    "applog.py",
    "qt_ui_kit.py",
    "ui_metrics.py",
    "catalog.py",
    "gear_presets.py",
    "run_ledger.py",
    "astro_image_filter.py",
    "astro_stack.py",
    "dev.py",
]
CANVAS_SOURCES = sorted(str(p.relative_to(ROOT)) for p in (ROOT / "canvas_module").rglob("*.py"))

# 由巨型单文件拆分出来的**包**：这里写目录名，编译时展开为包内全部 .py。
# （原 `project_model.py` 3670 行 → `project_model/`；
#   原 `project_lib_qt.py` 5768 行 → `project_lib_qt/`；
#   原 `astro_filter_gui_qt.py` 4434 行 → `astro_gui/` + 同名薄壳入口；
#   原 `stack_page_qt.py` 2595 行 → `stack_page_qt/`。
#   对外接口与命令行用法均不变。）
PRODUCTION_PACKAGES = ["project_model", "project_lib_qt", "astro_gui", "stack_page_qt"]
PRODUCTION_PACKAGE_SOURCES = sorted(
    str(p.relative_to(ROOT))
    for _pkg in PRODUCTION_PACKAGES
    for p in (ROOT / _pkg).rglob("*.py")
)

# 冻结引擎（项目铁律 R3 / 协作约定 C4）：禁止修改，也不纳入静态检查。
FROZEN_ENGINES = {"astro_image_filter.py", "astro_stack.py"}


def cmd_compile(args) -> int:
    python = pick_python(args.py)
    files = [str(ROOT / f) for f in PRODUCTION_SOURCES + PRODUCTION_PACKAGE_SOURCES + CANVAS_SOURCES]
    missing = [f for f in files if not Path(f).exists()]
    files = [f for f in files if Path(f).exists()]
    cmd = [python, "-m", "py_compile", *files]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", cwd=str(ROOT))
    if p.returncode == 0:
        print(f"py_compile OK —— {len(files)} 个文件"
              + (f"（跳过不存在：{missing}）" if missing else ""))
        return 0
    print("py_compile 失败：")
    print(p.stdout or "")
    print(p.stderr or "")
    return 1


_VENV_DIR = ROOT / ".devcache" / "lintvenv"


def _venv_python() -> Path:
    if os.name == "nt":
        return _VENV_DIR / "Scripts" / "python.exe"
    return _VENV_DIR / "bin" / "python"


def cmd_setup(args) -> int:
    """一次性：建隔离 venv 并装 ruff（不污染全局环境）。"""
    vp = _venv_python()
    if vp.exists():
        print(f"lint 环境已存在：{vp}")
        return 0
    base = pick_python(args.py)
    print(f"创建隔离 venv：{_VENV_DIR}")
    p = subprocess.run([base, "-m", "venv", str(_VENV_DIR)], cwd=str(ROOT))
    if p.returncode != 0:
        print("venv 创建失败")
        return 1
    p = subprocess.run(
        [str(vp), "-m", "pip", "install", "--quiet", "ruff"],
        cwd=str(ROOT),
    )
    if p.returncode != 0:
        print("ruff 安装失败")
        return 1
    print("lint 环境就绪。")
    return 0


def cmd_lint(args) -> int:
    vp = _venv_python()
    if not vp.exists():
        print("lint 环境未就绪 —— 先跑：python dev.py setup")
        return 0  # 不让 lint 缺环境阻塞流程
    # 冻结引擎（铁律 R3）不纳入检查；理由见 ruff.toml
    targets = ([f for f in PRODUCTION_SOURCES if f not in FROZEN_ENGINES]
               + PRODUCTION_PACKAGES + ["canvas_module"])
    p = subprocess.run(
        [str(vp), "-m", "ruff", "check", *targets],
        cwd=str(ROOT), text=True, encoding="utf-8", errors="replace",
    )
    return p.returncode


SMOKE_SNIPPET = r"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, r"{root}")
# 主程序模块（导入即触发模块级代码）
import astro_filter_gui_qt      # noqa
import project_lib_qt           # noqa
import stack_page_qt            # noqa
import settings_page_qt         # noqa
import pipeline_runner          # noqa
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
from canvas_module.main import CanvasPage
page = CanvasPage()
assert page is not None
print("SMOKE OK")
"""


def cmd_smoke(args) -> int:
    python = pick_python(args.py)
    tmp = tempfile.mkdtemp(prefix="astr_smoke_cfg_")
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["ASTRO_FILTER_CONFIG_DIR"] = tmp
    env["PYTHONIOENCODING"] = "utf-8"

    print("[1/2] 主程序自检入口（离屏）…")
    out_dir = Path(tempfile.mkdtemp(prefix="astr_smoke_shots_"))
    p = subprocess.run(
        [python, "-u", "astro_filter_gui_qt.py", "--selftest", "shots",
         "--png-only", "--out-dir", str(out_dir)],
        cwd=str(ROOT), env=env, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=180,
    )
    ok1 = p.returncode == 0 and "Traceback" not in (p.stdout + p.stderr)
    print(f"      -> {'OK' if ok1 else 'FAIL'}（rc={p.returncode}）")
    if not ok1:
        print((p.stdout or "")[-2000:])
        print((p.stderr or "")[-2000:])

    print("[2/2] 画布模块导入 + 构建 CanvasPage（离屏）…")
    snippet = SMOKE_SNIPPET.format(root=str(ROOT))
    p2 = subprocess.run(
        [python, "-u", "-c", snippet],
        cwd=str(ROOT), env=env, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=180,
    )
    ok2 = p2.returncode == 0 and "SMOKE OK" in (p2.stdout or "")
    print(f"      -> {'OK' if ok2 else 'FAIL'}（rc={p2.returncode}）")
    if not ok2:
        print((p2.stdout or "")[-2000:])
        print((p2.stderr or "")[-2000:])

    shutil.rmtree(tmp, ignore_errors=True)
    shutil.rmtree(out_dir, ignore_errors=True)
    return 0 if (ok1 and ok2) else 1


def cmd_check(args) -> int:
    """提交流程一把梭：compile → lint → verify（快速集）。"""
    rc = cmd_compile(args)
    if rc != 0:
        return rc
    cmd_lint(args)  # lint 结果不阻塞（仅提示）
    vargs = argparse.Namespace(**vars(args))
    vargs.tier = "fast"
    vargs.list = False
    return cmd_verify(vargs)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="dev.py", description="项目统一开发入口（验证 / 编译 / 冒烟 / 检查）")
    ap.add_argument("--py", help="指定解释器路径（默认用真机解释器）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    ap_v = sub.add_parser("verify", help="跑验证用例")
    ap_v.add_argument("--tier", choices=["fast", "full"], default="fast",
                      help="fast=快速集（默认）；full=其余；--all 等价于不筛")
    ap_v.add_argument("--all", action="store_true", help="跑全部用例（忽略档位）")
    ap_v.add_argument("--only", action="append", default=[],
                      help="只跑名字含该关键字的用例（可重复）")
    ap_v.add_argument("--exclude", action="append", default=[],
                      help="排除名字含该关键字的用例（可重复）")
    ap_v.add_argument("--list", action="store_true", help="只列清单")
    ap_v.add_argument("--jobs", "-j", type=int, default=4, help="并行进程数（默认 4）")
    ap_v.add_argument("--timeout", type=int, default=120, help="单用例超时秒数（默认 120）")
    ap_v.set_defaults(func=cmd_verify)

    ap_c = sub.add_parser("compile", help="生产源码 py_compile")
    ap_c.set_defaults(func=cmd_compile)

    ap_s = sub.add_parser("smoke", help="离屏启动冒烟")
    ap_s.set_defaults(func=cmd_smoke)

    ap_l = sub.add_parser("lint", help="静态检查（ruff）")
    ap_l.set_defaults(func=cmd_lint)

    ap_set = sub.add_parser("setup", help="一次性安装 lint 工具（隔离 venv）")
    ap_set.set_defaults(func=cmd_setup)

    ap_k = sub.add_parser("check", help="compile + lint + verify(fast)")
    ap_k.set_defaults(func=cmd_check)

    args = ap.parse_args(argv)
    if getattr(args, "cmd", None) == "verify" and getattr(args, "all", False):
        args.tier = "all"
    # tier=all 时不做档位过滤
    if getattr(args, "tier", None) == "all":
        args.tier = "all"
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
