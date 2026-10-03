# FILE_LAYOUT.md — 目录分区约定（v3.0.56 起生效）

> 目的：根目录只允许放「长期资产」。一次性产物（截图、探针脚本）一律进子目录，
> 否则每开一次对话就多一批 `_shot_*.png` / `_probe_*.py`，根目录很快不可读
> （2026-10-03 整理前根目录 **204** 项，其中 **143** 项是这类产物）。

## 1 分区表

| 位置 | 放什么 | 生命周期 | 入仓 |
|---|---|---|---|
| 根目录 `*.py` | **生产源码**：`astro_filter_gui_qt.py` `project_lib_qt.py` `project_model.py` `stack_page_qt.py` `pipeline_runner.py` `catalog.py` `gear_presets.py` `qt_ui_kit.py` `ui_metrics.py` … | 长期 | ✅ |
| 根目录 `*.md` | **协作入口 + 主文档**：`AGENTS.md` `HANDOFF_LIVE.md` `HANDOFF_PROMPT.md` `CHANGELOG.md` `PRD.md` `README.md` `GOTCHAS.md` `ARCHITECTURE.md` `DEV_GUIDE.md` | 长期 | ✅ |
| 根目录 `_selftest_<版本>_<主题>.py` | **版本护栏自检**（如 `_selftest_3056_clickfocus.py`） | 长期，随版本累积 | ✅ |
| 根目录其它 | 启动脚本 `启动_GUI.bat` / `启动_GUI.command` / `启动_命令行识别.bat`、`build_mac.sh`、`requirements.txt` | 长期 | ✅ |
| **`_shots/`** | **截图产物**：`_shot_*.png` `_probe_*.png` `v3.0.*_*.png` 等取证图 | 可随时清 | ❌（`.gitignore` 已忽略） |
| **`_dev/`** | **一次性脚本**：`_probe_*.py`（探针）、`_shot_*.py`（截图脚本）、`_bench_*.py`（性能测量） | 跑完即废 | ✅（脚本本身保留，便于复现） |
| `_archive/` | 历史备份、源码包快照、验证产物 | 不清 | ❌（已在 `.gitignore`） |
| `__pycache__/` | Python 字节码缓存 | 自动生成 | ❌ |

## 2 三条硬规则

1. **禁止在根目录新建** `_probe_*` / `_shot_*` / 裸 `*.png`。
   要取证 → `_dev/_probe_<主题>.py`；产出的图 → `_shots/_shot_<主题>.png`。
2. **已写的 `_selftest_*` 护栏不许删、不许移**。
   它们靠 `sys.path.insert(0, <脚本所在目录>)` 找项目模块，一旦移进子目录就会
   `ModuleNotFoundError`；而且并行对话可能正在跑其中一个。
3. **`_dev/` 里新建脚本必须照抄这两行**（放在 `coding` 声明与模块 docstring 之后）：

   ```python
   import os as _os, sys as _sys
   _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
   ```

   否则 `import project_lib_qt` 会失败——脚本在子目录，父目录不在 `sys.path` 上。

## 3 决策流程（新建文件前问一句）

```
这是长期资产吗？
├─ 是 → 根目录
│        ├─ 生产源码？      → 根目录 <模块名>.py
│        ├─ 版本护栏自检？  → 根目录 _selftest_<版本>_<主题>.py
│        └─ 文档？          → 根目录 *.md
└─ 否 → 子目录
         ├─ 截图 / 取证图？  → _shots/
         └─ 一次性脚本？     → _dev/（记得加 sys.path 补丁）
```

## 4 维护

- 本文件由 AI 对话共同维护；改动分区规则时同步更新 `AGENTS.md` §9-C10。
- 根目录每多出 10 个非约定前缀的文件，就该回头做一次归拢
  （用 `git mv`，不要用 `rm`——可回溯）。

## 5 已知遗留（暂不动，勿改）

- `astro_filter_gui.py` / `stack_page.py`：**v3.0 之前的非 Qt 旧版**，仅作历史参考，
  不在运行链路上。
- `_release_check_v3033.md`：v3.0.33 发布检查记录，一次性文档。
- `_archive/`：875 MB 历史归档，已在 `.gitignore`，不入仓。
