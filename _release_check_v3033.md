# v3.0.33 发布同步校验单

**日期**：2026-10-02　**发布版本**：GUI **v3.0.33**　**引擎**：识别 v2.10.2 ／ 堆栈 v1.19.2

本次发布把此前只改了 `project_lib_qt.py` 的三轮修复（v3.0.31 / v3.0.32 / v3.0.33）
正式同步为发布版本 —— **窗口标题此前仍停在 v3.0.30**。

---

## 一、同步清单

| # | 文件 | 位置 | 改动 |
|---|---|---|---|
| 1 | `project_lib_qt.py` | `__version__`（:302） | 3.0.32 → **3.0.33**（修订记录已含三轮） |
| 2 | `astro_filter_gui_qt.py` | `__version__`（:385） | 3.0.30 → **3.0.33**；补 v3.0.31/32/33 三条修订记录 |
| 3 | `stack_page_qt.py` | `__version__`（:281） | 3.0.30 → **3.0.33**；补 v3.0.31/32/33 三条修订记录 |
| 4 | `启动_GUI.bat` | 7 处版本字面量 | 全部 → **v3.0.33**（字节级等长替换） |
| 5 | `AGENTS.md` | 当前版本行 / 更新日期 / 4 个文件的「行数·版本」列 / 项目库文件描述 | → v3.0.33 + 三轮摘要 |
| 6 | `CHANGELOG.md` | 覆盖范围行 + 正文 | 覆盖范围 → v3.0.33；新增 v3.0.31/32/33 三个完整条目 |
| 7 | `README.md` | CHANGELOG 索引行 + 版本总述段 | → v3.0.33 + 三轮摘要 |

`GOTCHAS.md` / `ARCHITECTURE.md` / `DEV_GUIDE.md` / `HANDOFF_PROMPT.md` / `PRD.md` 不含版本号，无需改动。

### 文件行数（同步后实测）

| 文件 | 行数 | 字节 |
|---|---|---|
| `astro_filter_gui_qt.py` | 3310 | 164 522 |
| `stack_page_qt.py` | 2413 | 117 111 |
| `project_lib_qt.py` | 2642 | 137 539 |
| `ui_metrics.py` | 158 | 9 884 |
| `启动_GUI.bat` | 124 | **3 996**（未变） |

---

## 二、验收结果

### 1. 窗口标题（本次同步的核心目的）

实测取值（`MainWindow().windowTitle()`，非构造字符串）：

```
gui.__version__ = 3.0.33
实际窗口标题    = AstroImageFilter v3.0.33 —— 天文摄影照片识别 / 对齐堆栈
```

### 2. 启动脚本（GBK + 纯 CRLF）

```
替换前: 字节 3996  3.0.30 出现 7 次  CRLF 124  裸LF 0
替换后: 字节 3996  3.0.33 出现 7 次  CRLF 124  裸LF 0
OK  字节数不变、CRLF 未被破坏
```

7 处分别为：`title` 行 ／ 启动横幅 ／ 依赖失败警告 ／ 步骤 4 注释 ／ `[4/4]` 提示 ／
启动失败警告 ／ 启动成功提示。

### 3. 版本护栏

```
[INFO] gui=3.0.33  stack=3.0.33  project_lib=3.0.33
OK   gui.__version__(3.0.33) == stack_page_qt.__version__(3.0.33)
OK   窗口标题含 gui 版本 v3.0.33
VERSION_GUARD PASS
```

### 4. 全量自检（15 套全绿）

| 脚本 | 结果 |
|---|---|
| `_selftest_3010_switch.py` | PASS 15 / FAIL 0（含「窗口标题含当前版本号 v3.0.33」） |
| `_selftest_3014_project.py` | PASS 22 / FAIL 0 |
| `_selftest_3015_project.py` | 58 / 58 |
| `_selftest_3016_project.py` | 8 / 8 |
| `_selftest_3017_coverflow.py` | 11 / 11 |
| `_selftest_3022_pipeline.py` | 44 / 44 |
| `_selftest_3023_kappa.py` | 18 / 18 PASS |
| `_selftest_3026_detail.py` | 30 / 30 |
| `_selftest_3027_layout.py` | 34 / 34 |
| `_selftest_3029_grid.py` | 46 / 46 |
| `_selftest_3030_overview.py` | 49 / 49 |
| `_selftest_3031_fixes.py` | 14 / 14 |
| `_selftest_3032_fixes.py` | 10 / 10 |
| `_selftest_3033_fixes.py` | 10 / 10 |
| `_selftest_version.py` | VERSION_GUARD PASS |

---

## 三、v3.0.31 ～ v3.0.33 修复摘要

| 版本 | 用户反馈 | 改动 |
|---|---|---|
| v3.0.31 | 删除/返回卡顿、新建项目三要素没传下去、红框处开关参差 | 新建项目改按 `id` 在排序+过滤后列表定位（旧版取降序末位＝最旧项目）；卡顿三处拆解（重复 `refresh` + 封面缓存 + 平铺视图惰性建）；删除后停原位；开关改右对齐 |
| v3.0.32 | 开关里有 On/Off 文字、校准段未与上方对齐 | `text`/`onText`/`offText` 三套属性全清；`FormGrid.param()` 直接铺进主栅格（旧实现子栅格导致整行右移 56px） |
| v3.0.33 | 胶囊右边被切掉 | 开关宽度 40 → **44**（`ui_metrics.SW_W`）；内部 Indicator 硬编码 42×22 + 左边距 2，40 会裁掉右端 4px |

---

## 四、复现命令

```bash
cd /h/astro_image_filter

# 版本护栏
QT_QPA_PLATFORM=offscreen python _selftest_version.py

# 本次修复的行为护栏
QT_QPA_PLATFORM=offscreen python _selftest_3031_fixes.py
QT_QPA_PLATFORM=offscreen python _selftest_3032_fixes.py
QT_QPA_PLATFORM=offscreen python _selftest_3033_fixes.py

# 开关几何像素级复测（需先出图）
QT_QPA_PLATFORM=windows python _probe_switch_geom.py 1522 900 _shot.png
python _probe_knob_cmp.py _shot.png _shot.png
```
