# FILE_LAYOUT.md — 目录分区约定（v3.0.56 起生效）

> 目的：根目录只允许放「长期资产」。一次性产物（截图、探针脚本）一律进子目录，
> 否则每开一次对话就多一批 `_shot_*.png` / `_probe_*.py`，根目录很快不可读
> （2026-10-03 整理前根目录 **204** 项，其中 **143** 项是这类产物）。

## 1 分区表

| 位置 | 放什么 | 生命周期 | 入仓 |
|---|---|---|---|
| 根目录 `*.py` | **生产源码**：入口薄壳 `astro_filter_gui_qt.py`、`settings_page_qt.py`、`pipeline_runner.py`、`catalog.py`、`gear_presets.py`、`qt_ui_kit.py`、`ui_metrics.py`、`_srcio.py` … | 长期 | ✅ |
| 根目录 `<模块>/` | **拆分包**：`astro_gui/` `stack_page_qt/` `project_lib_qt/` `project_model/`。原巨型单文件已由同名包顶替（包自带 `__init__.py` 做全名再导出，对外接口不变） | 长期 | ✅ |
| 根目录 `dev.py` | **唯一开发入口**（验证 / 编译 / 冒烟 / 检查）。Agent 只需记这一条命令 | 长期 | ✅ |
| 根目录 `*.md` | **协作入口 + 主文档**：`PROJECT_MAP.md`（首读）`REFACTOR_LOG.md` `AGENTS.md` `CHANGELOG.md` `PRD.md` `README.md` `GOTCHAS.md` `ARCHITECTURE.md` `DEV_GUIDE.md` `FILE_LAYOUT.md` | 长期 | ✅ |
| `_selftests/_selftest_<版本>_<主题>.py` | **版本护栏自检**（如 `_selftest_3056_clickfocus.py`） | 长期，随版本累积 | ✅ |
| 根目录其它 | 启动脚本 `启动_GUI.bat` / `启动_GUI.command` / `启动_命令行识别.bat`、`build_mac.sh`、`requirements.txt`、`ruff.toml` | 长期 | ✅ |
| **`_shots/`** | **截图产物**：`_shot_*.png` `_probe_*.png` `v3.0.*_*.png` 等取证图 | 可随时清 | ❌（`.gitignore` 已忽略） |
| **`_dev/`** | **仍然在用的**回归自检：`_check_canvas_*.py`（画布模块） | 长期 | ✅ |
| **`.devcache/`** | `dev.py` 的本机缓存：耗时统计 `timings.json`、lint 用的隔离 venv | 本机，可随时删 | ❌（`.gitignore` 已忽略） |
| `_archive/` | 历史备份、源码包快照、验证产物；整改归档在 `_archive/refactor-<YYYYMMDD>/` | 不清 | ❌（已在 `.gitignore`） |
| `__pycache__/` | Python 字节码缓存 | 自动生成 | ❌ |

## 2 四条硬规则

1. **禁止在根目录新建** `_probe_*` / `_shot_*` / 裸 `*.png`。
   要取证 → `_dev/_probe_<主题>.py`；产出的图 → `_shots/_shot_<主题>.png`。
2. **`_selftest_*` 是版本护栏，默认保留、不删。** 仅在**确认已过期**时才**归档**
   （移到 `_archive/refactor-<日期>/selftests_obsolete/`，不是删除）：
   判据 = ① 断言的正是后续版本明确废弃的行为；② 依赖模态对话框交互、离屏环境必挂。
   归档后在 `dev.py verify --list` 里消失，但仍在 git 历史与 tar 备份里可回溯。
   （⚠️ 这些脚本靠 `sys.path.insert(0, <脚本所在目录>)` 找项目模块，手工重跑时
   设 `PYTHONPATH=<ROOT>` 即可，位置不影响。）
3. **`_dev/` 里新建脚本必须照抄这两行**（放在 `coding` 声明与模块 docstring 之后）：

   ```python
   import os as _os, sys as _sys
   _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
   ```

   否则 `import project_lib_qt` 会失败——脚本在子目录，父目录不在 `sys.path` 上。
4. **验证脚本的增删要同步 `dev.py`**：新写的回归自检若属「核心不变量」，
   加进 `dev.py` 的 `FAST_SET`；一次性脚本不进验证集（前缀 `_probe_`/`_shot_`/`_bench_`/`_scan_`
   会被自动排除）。

## 3 决策流程（新建文件前问一句）

```
这是长期资产吗？
├─ 是 → 根目录
│        ├─ 生产源码？      → 根目录 <模块名>.py（拆出来的包用 <模块名>/，见 §1）
│        ├─ 版本护栏自检？  → 根目录 _selftest_<版本>_<主题>.py
│        └─ 文档？          → 根目录 *.md
└─ 否 → 子目录
         ├─ 截图 / 取证图？  → _shots/
         └─ 一次性脚本？     → _dev/（记得加 sys.path 补丁）
```

## 4 维护

- 本文件与 `PROJECT_MAP.md` 由 AI 对话共同维护；**改动分区规则时以本文件为准**，
  并在 `PROJECT_MAP.md` §2 目录地图里同步一句。
- 根目录每多出 10 个非约定前缀的文件，就该回头做一次归拢
  （用 `git mv`，不要用 `rm`——可回溯）。

## 5 已知遗留（暂不动，勿改）

- `astro_filter_gui.py` / `stack_page.py`：**v3.0 之前的非 Qt 旧版**，仅作历史参考，
  **不在运行链路上**（只互相 import）。⚠️ 2026-10-11 整改时**评估过归档，但未做**：
  它们仍是 macOS 启动脚本（`启动_GUI.command` / `build_mac.sh`）的唯一落点，
  归档等同于砍掉 macOS 这一条路径，超出「不改功能」的范围。**保留现状。**
- `_archive/`：历史归档（含 2026-10-11 的 `refactor-20261011/`），已在 `.gitignore`，不入仓。
