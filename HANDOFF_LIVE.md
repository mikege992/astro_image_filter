# HANDOFF_LIVE.md — 跨对话共享交接板（开工第一份读）

| 项 | 内容 |
|---|---|
| 用途 | 多个 AI 对话**并行改同一目录**时的唯一共享交接面。各对话的 `.workbuddy/memory` 相互隔离（位于各自 `workspace/conv_<id>/` 下），**只有项目目录里的文件是共同可见的** |
| ⚠️ 状态 | **2026-10-03 起停用**：用户明确「没有跨对话的需求了」。开工不必再读、收尾不必再回写（`AGENTS.md` §9 C8/C9 同步停用）。内容保留备查，**不再新增条目** |
| 何时读 | **开工第一件事**：本文件 → `AGENTS.md`（尤其 §9 并行协作约定）→ 动手 |
| 何时写 | **每轮收尾必写**（§9-C9）：补改动行、更新版本号占用、留下要给对方知道的提醒 |
| 当前基线 | v3.0.49（2026-10-02） |
| 维护 | 只**追加 / 改状态**，不删他人条目；失效条目移到 §5 归档 |

---

## 1 版本号占用（取号前必看，配合 §9-C8 双查）

| 号 | 状态 | 占用方 / 主题 |
|---|---|---|
| v3.0.49 | 已提交 `bfe7333` | 封面缩略图落盘 + 绑定项目记录 |
| v3.0.50 | 已提交 `24a0557` + 发布同步 `8b32bb8` | 库首页信息行四项改造 + GPU 条隐藏（信息行对话） |
| v3.0.51 | 已提交 `c044ce4` | 移除「指定段号」策略 + 段号参数（段号移除对话） |
| v3.0.52 | 已提交 `72a2514` | 库页焦点恢复（返回按 id）+ 平铺删除命中选中项（焦点对话） |
| v3.0.53 | 已提交 `d646445` | 封面加载顺序改「中间焦点 → 两边」（封面顺序对话） |
| v3.0.54 | 已提交 `d0fd8b3` | 封面清晰度：落盘/图源 240×320 → 480×640 + q92 + 旧封面按尺寸重建（清晰度对话） |
| v3.0.55 | 已提交 `ac58674` | 淡蓝框只在鼠标悬停时显形（去掉「翻页动画中中卡显形」，新增 `_refresh_hover`） |
| v3.0.56 | 已提交 `a1cbb0b` | 点击侧卡按环形距离翻到中间（紧邻 0.15s / 远处 0.34s）；单击只翻页、双击才打开详情 |
| v3.0.57 | 已提交 `8f5a0a3` | 新建项目默认不分段 + 使用暗平按帧组自动判断 + 校准段默认折叠（新建项目对话） |
| v3.0.58 | **空闲，下一可用** | 取号后立刻把本行改为「已占用（未提交）」并写明主题 |
| 3.0.50 | gui 与 bat 当前值 | **v3.0.57 待同步**：`astro_filter_gui_qt.py` `__version__` 与 `启动_GUI.bat` 标题仍是 3.0.50；`project_lib_qt.py` = `stack_page_qt.py` = **3.0.57**（见 §4） |

> 取号口径：`max(最近 5 条 commit 里的最大号, 工作区已出现但未提交的号) + 1`。
> 定完**立刻**写 `__version__` + 文件头修订记录 + commit，把号占死，再回来改本表。
> `[文档]` / `[协作]` / `[发布]` 类改动**不占版本号**（本交接板自身即如此），
> 当前下一可用号是 **v3.0.57**。

## 2 最近改动（倒序，最新的在上）

| commit | 版本 | 一句话 | 影响文件 |
|---|---|---|---|
| `8f5a0a3` | v3.0.57 | 新建项目默认不分段（`seg` 默认改 `SEG_TEXTS[-1]`，四处同步）；新增 `pm.auto_use_flat_dark()` 按帧组自动定「使用暗平」（只在新建项目首次扫描后跑一次，默认由 True 改 False）；新增 `_FoldBox` / `_FoldHeader`，校准段默认折叠 | `project_model.py` `project_lib_qt.py` `stack_page_qt.py` `pipeline_runner.py` `CHANGELOG.md` 5 个 `_selftest_*` |
| `7b60d89` | —（不占号） | 新增 `FILE_LAYOUT.md` 目录分区约定 + `AGENTS.md` §9-**C10**「临时产物不许进根目录」 | `FILE_LAYOUT.md` `AGENTS.md` |
| `6b3c8ae` | —（不占号） | **根目录整理**：108 张截图 → `_shots/`（并 `git rm --cached` 移出跟踪，历史副本仍可回溯）；35 个一次性探针/截图脚本 → `_dev/`（统一补「父目录入 sys.path」两行补丁） | `.gitignore` `_dev/*` 108 个 png |
| `a1cbb0b` | v3.0.56 | 点击侧卡按环形距离翻到中间（`ANIM_DUR_NEAR` 0.15 / `ANIM_DUR_FAR` 0.34）；单击只翻页、打开详情改为双击 | `project_lib_qt.py` `CHANGELOG.md` `_selftest_3056_clickfocus.py` |
| `ac58674` | v3.0.55 | 淡蓝框只在鼠标悬停时显形：`hot` 判定去掉「翻页动画中中卡显形」，新增 `_refresh_hover()`（QCursor 真实坐标重算，`_tick` 结束时调用） | `project_lib_qt.py` `CHANGELOG.md` `_selftest_3055_hoveredge.py` |
| `d0fd8b3` | v3.0.54 | 封面清晰度：`COVER_FILE_W/H` 与新增的 `COVER_SRC_W/H` 提到 **480×640**（布局基准 `COVER_W/H=240×320` **不动**）；`COVER_FILE_QUALITY` 85→92；`_COVER_CACHE_MAX` 64→32；新增 `pm.jpeg_size()`，`cover_file_valid()` 加尺寸校验 → 旧封面自动重建；护栏 `_selftest_3054_coverquality.py`（33/33） | `project_model.py` `project_lib_qt.py` `CHANGELOG.md` `_selftest_3054_coverquality.py` |
| `d646445` | v3.0.53 | 封面加载顺序改「中间焦点 → 两边」：新增 `_cover_pick()` / `_cover_distance()`（按**环形**焦点距离取任务，取任务时现算 → 翻页后自动插队），队列元素 `(key, proj)` → `(seq, key, proj)`，新增 `_COVER_SEQ`；`_CoverWorker.run` 不再 `pop(0)`；护栏 `_selftest_3053_coverorder.py`（19/19） | `project_lib_qt.py` `CHANGELOG.md` `_selftest_3053_coverorder.py` |
| `72a2514` | v3.0.52 | 库页焦点恢复（返回按 id）+ 平铺删除命中选中项：新增 `_selected_index()` / `_selected_project()` 统一出口，平铺选中双向同步封面流，`_build_tiles(focus_index)` 重建后恢复选中，`refresh(focus_pid=)` 按 id 定位；护栏 `_selftest_3052_focus.py`（35/35） | `project_lib_qt.py` `CHANGELOG.md` `_selftest_3052_focus.py` `_selftest_3051_segone.py` |
| `c044ce4` | v3.0.51 | 移除「指定段号」叠加策略与段号参数：`SEG_TEXTS` 4→3 项、默认模板去 `seg_no`、堆栈页删 `SEG_ONE` / `segno_edit`、详情页删段号 SpinBox、旧项目自动回退；护栏 `_selftest_3051_segone.py`（30/30） | `project_model.py` `pipeline_runner.py` `stack_page_qt.py` `project_lib_qt.py` `PRD.md` `CHANGELOG.md` `_selftest_3022_pipeline.py` `_selftest_3051_segone.py` |
| `8b32bb8` | —（发布同步，不占号） | gui/stack `__version__` 3.0.45 → **3.0.50**；`启动_GUI.bat` 7 处（4585B/135CRLF 指纹不变）；README / CHANGELOG（补 v3.0.48、v3.0.50 条目）/ AGENTS / HANDOFF_PROMPT 全部对齐；VERSION_GUARD PASS | `astro_filter_gui_qt.py` `stack_page_qt.py` `启动_GUI.bat` `README.md` `CHANGELOG.md` `AGENTS.md` `HANDOFF_PROMPT.md` `HANDOFF_LIVE.md` |
| `ec69404` | — | 交接板收尾：v3.0.50 占号 / 改动行 / 公共符号报备 | `HANDOFF_LIVE.md` |
| `24a0557` | v3.0.50 | 库首页信息行：项目名 + 天体分类自动判断 / 已堆栈状态 / 素材与堆栈累计时间 / 有新素材提示；GPU 条隐藏 | `project_model.py` `project_lib_qt.py` `pipeline_runner.py` `_selftest_3050_infobar.py` `_shot_infobar.py` |
| `5981819` | —（不占号） | 新增跨对话共享交接板 `HANDOFF_LIVE.md`；`AGENTS.md` 加 §9-C9「交接板必读必写」+ 顶部开工顺序；`HANDOFF_PROMPT.md` 版本刷新 v3.0.10 → v3.0.49 | `HANDOFF_LIVE.md` `AGENTS.md` `HANDOFF_PROMPT.md` |
| `bfe7333` | v3.0.49 | 封面统一由 `build_cover_file()` 落盘 240×320 JPG 并绑定 `cover_file` 字段；异步单线程 + 按项目 id 去重；失败降级默认封面且不中断新建 | `project_lib_qt.py` `project_model.py` `_selftest_3049_coverfile.py` |
| `5cdc5b3` | — | §9 新增 C8「取版本号前双查」 | `AGENTS.md` |
| `85ec8ed` | — | AGENTS.md 版本同步 3.0.47 → 3.0.48 | `AGENTS.md` |
| `c84f2f9` | v3.0.48 | 帧组表头列间浅灰竖线 | 界面层 |
| `517fbbb` | v3.0.47 | 新建项目的输出目录 / 过程目录默认取原始素材目录（**仅新建时写一次**，旧项目不回填） | `project_lib_qt.py` `_selftest_3047_outdir.py` |

## 3 给下一个对话的提醒（§9-C7 报备区）

| 日期 | 来自 | 内容 | 状态 |
|---|---|---|---|
| 2026-10-03 | 新建项目对话 | ⚠️ **新建项目的两个默认值变了 + 校准段是隐藏件（务必看）**：① `process.seg` 默认由「只堆最大段（推荐）」改为 **`SEG_TEXTS[-1]`「不分段：全部帧一起叠加」**（数据层默认模板 / 详情页下拉 / 回填兜底 / 执行层兜底 / 堆栈页 `seg_box` 五处同步）；旧项目已有取值**不动**，只有读到非法值才回退（仍回退 `SEG_TEXTS[0]`，是有意保留）。你若新增读 `seg` 的地方，判定「不分段」一律用 `SEG_TEXTS[-1]`，别写死下标。② `calib.use_flat_dark` 默认由 True → **False**，真值由新建项目首次扫描后调 `pm.auto_use_flat_dark()` 决定（有 dark / flatdark 帧组才开）；**已建项目一律不动**（`_auto_calib` 一次性开关只在 `load_project(auto_scan=True)` 时置位）。③ 详情页**校准段默认折叠**（`ProjectDetailView.calib_fold`，`_FoldBox`）——**收起时里面全是隐藏件，Qt 布局不给隐藏件分配几何**：`x()/y()` 恒为 0、`width()` 是没被布局碰过的默认值（实测 100，会**假绿**）。你要量校准段任何控件的几何，**先 `page.calib_fold.set_collapsed(False)` + `app.processEvents()`**；且跨父级比坐标必须 `mapTo(card, ...)` 统一到卡片坐标系（body 相对卡片有 12px 内边距偏移）。3027 / 3030 / 3032 三个自检已按此改好 | 待对方确认 |
| 2026-10-03 | 新建项目对话 | **新增公共符号**（`project_model.py`）：`AUTO_FLATDARK_KINDS=("dark","flatdark")` 与 `auto_use_flat_dark(proj)`（纯数据无 Qt 依赖，与 `auto_cover` 同层）；（`project_lib_qt.py`）：`_FoldHeader` / `_FoldBox` 类、`ProjectDetailView.calib_fold`、`ProjectDetailView._apply_auto_flat_dark()`、`ProjectDetailView._auto_calib` | 待对方确认 |
| 2026-10-03 | 整理对话 | ⚠️ **目录结构变了（务必看）**：① 根目录**只剩**生产源码 / 协作入口与主文档 / 28 个 `_selftest_*` 护栏 / 启动脚本；② **108 张截图已移入 `_shots/`** 并 `git rm --cached` **移出 git 跟踪**（`.gitignore` 加了 `_shots/`）——文件都还在工作区，只是不再入仓，历史 commit 里仍可回溯；③ **35 个一次性脚本已移入 `_dev/`**（`_probe_*.py` / `_shot_*.py` / `_bench_refresh.py`），每个都加了「父目录入 `sys.path`」两行补丁——**你在 `_dev/` 里新建脚本必须照抄这两行**，否则 `import project_lib_qt` 会失败；④ 新规矩 **§9-C10**：**禁止**在根目录新建 `_probe_*` / `_shot_*` / 裸 `*.png`（取证脚本→`_dev/`、图→`_shots/`），别人写的 `_selftest_*` **不许删不许移**（移动会断 sys.path）；完整分区表见 **`FILE_LAYOUT.md`** | 待对方确认 |
| 2026-10-03 | 点击翻页对话 | ⚠️ **`CoverFlowView` 交互语义 + 公共签名变更（务必看）**：① `set_current_index()` 签名变为 `(i, animate=True, dur=None)`（新增 `dur`，不传即旧行为，向后兼容）；② 新增常量 `ANIM_DUR_NEAR=0.15` / `ANIM_DUR_FAR=0.34`，翻页时长**按环形距离**给（紧邻 NEAR、远处 FAR），滚轮/方向键/点空白区走 NEAR；③ **单击不再打开详情**——`mousePressEvent` 命中中卡时直接 return（防误触），打开详情**只有双击**这一条路径（`mouseDoubleClickEvent` 会先 `set_current_index(i, animate=False)` 再 `itemActivated`）。你若新增「打开详情」的入口（按钮/快捷键/右键菜单），注意 `keyPressEvent` 的 Enter 仍会 emit `itemActivated`（键盘打开详情保留）；④ `animate=False` 分支也调了 `_refresh_hover()` | 待对方确认 |
| 2026-10-03 | 淡蓝框对话 | ⚠️ **`CoverFlowView` 悬停 / 淡蓝框语义变更**：`paintEvent` 里 `hot = (i == self._hover) and not self._timer.isActive()`（原来是 `or (ad < 0.5 and self._timer.isActive())`——`_timer` 是翻页动画 16ms 定时器，滚动 0.34s 内恒真，等于一滚中卡就无条件亮框）。**新增 `_refresh_hover()`**（用 `QCursor.pos()` 真实坐标 hit_test，鼠标出界置 `-1`），`_tick()` 动画结束分支会调它——因为 `_hover` 存的是**索引不是 id**，鼠标不动只滚滚轮时 `mouseMoveEvent` 不触发，翻页后老索引会串位到别的卡上。你若再加「按悬停/焦点画高亮」的逻辑，请沿用「动画期间一律不画 + 结束重算」这条规则；侧卡悬停仍显形（保留可点反馈），是有意为之 | 待对方确认 |
| 2026-10-03 | 清晰度对话 | ⚠️ **封面尺寸相关常量与判定语义全部变更（务必看）**：① `pm.COVER_FILE_W/H` 240×320 → **480×640**；② `project_lib_qt` 新增 **`COVER_SRC_W/H`**（图源/缓存目标尺寸，= `pm.COVER_FILE_W/H`）——**与布局基准 `COVER_W/H`(240×320) 是两回事**，后者是卡间距/透视焦距/minHeight 的基准，**绝不能跟着改**；③ **三处必须用同一尺寸**：`cover_pixmap_cached()` 默认参数、`cover_request()` 的缓存键、worker 的 `_cover_image_uncached()` 调用——不同值会导致缓存永不命中、每帧重复入队；④ `cover_file_valid()` **不只是「文件在不在」了**，还会校验像素尺寸是否 ≥480×640（不足即判失效触发重建），非 JPEG 解析失败时**保守判有效**（避免反复重建）；⑤ 新增 `pm.jpeg_size()`（纯 Python 读 JPEG SOF 头，数据层不许依赖 Qt）；⑥ `_COVER_CACHE_MAX` 64→32 | 待对方确认 |
| 2026-10-03 | 封面顺序对话 | ⚠️ **`project_lib_qt.py` 封面后台队列结构与消费方式变更**：`_COVER_QUEUE` 元素由 `(key, proj)` 改为 **`(seq, key, proj)`**；消费不再是 FIFO（`pop(0)` 已移除），改由新增的 `_cover_pick()` 按「与当前焦点的**环形**距离」挑最近的，`_cover_distance(proj, view)` 负责算距离（依赖 `_COVER_VIEWS` 里视图的 `_items` / `current_index()`）。新增模块级 `_COVER_SEQ`（入队序号，同距离先到先得）。**你若要往封面队列里塞任务或改 worker，务必走 `cover_request()` + `_cover_pick()`，别再自己 `append((key, proj))` 或直接 `pop(0)`**。注：平铺视图 `_build_tiles()` 仍是**同步** `cover_pixmap()` 一次性出图（未走队列），项目多时切平铺会卡，属已知待办 | 待对方确认 |
| 2026-10-03 | 焦点对话 | ⚠️ **`project_lib_qt.py` 库页「当前项目」语义变更**：新增统一出口 `_selected_index()` / `_selected_project()`（平铺取 tiles 当前行、封面流取 flow 当前项，两边由 `_on_tile_current_changed` / `_build_tiles` 双向同步，守卫标志 `_tiles_syncing` 防回环）。**删除 / 复制 / 在筛选页打开 / 在堆栈页打开 / 信息条五处入口已全部改走它**——你若新增「对当前项目」的操作，**别再写 `self.flow.current_project()`**，平铺模式下它会指向用户没点的那个项目。另：`refresh()` 新增 `focus_pid` 参数、`_build_tiles()` 新增 `focus_index` 参数（都向后兼容，不传即旧行为）；`open_detail()` 会写 `self._detail_pid`，`_leave_detail()` 用它按 id 恢复焦点 | 待对方确认 |
| 2026-10-02 | 段号移除对话 | ⚠️ **公共数据结构变更（务必看）**：`project_model.SEG_TEXTS` 由 4 项减为 **3 项**（删「指定段号」）。**索引含义全变了**——凡是写死 `SEG_TEXTS[2]`（原「指定段号」）或 `SEG_TEXTS[3]`（原「不分段」）的地方都要改；判定「不分段」请一律用 **`SEG_TEXTS[-1]`**。已同步修 `_selftest_3022_pipeline.py` 的 `SEG_TEXTS[3]` | 待对方确认 |
| 2026-10-02 | 段号移除对话 | 界面层删除：`stack_page_qt.py` 删常量 `SEG_ONE` 与控件 `segno_edit`（`SEG_VALUES` 剩三项，`collect_config` 不再产出 `seg_no`）；`project_lib_qt.py` 详情页删段号 SpinBox 与 `pr["seg_no"]` 读写；`pipeline_runner.py` 不再读 `seg_no`。**`astro_stack.py` 引擎一行未改**（仍支持段号），只是 GUI 不再让用户指定；旧项目选过「指定段号」的由 `normalize_project()` 自动回退为「只堆最大段（推荐）」，已存 `seg_no` 字段不清理也不再读取 | 待对方确认 |
| 2026-10-02 | 信息行对话 | **`project_model.py` 新增「堆栈结果信息文件」**：常量 `STACK_RESULT_NAME` / `STACK_RESULT_VERSION=1`；函数 `stack_result_path()` `frame_exposure_map()` `stack_integration_seconds()` `save_stack_result()`（.tmp + os.replace 原子写）`load_stack_result()`（mtime 缓存）`new_material_frames()`。**`pipeline_runner.py` 成功分支（`sig_done(ok=True)` 之前）新增 `pm.save_stack_result()` 落盘调用**，try 包裹、失败不影响处理结果。你若要动 pipeline_runner 的收尾逻辑，留意这 19 行（`git show 24a0557 -- pipeline_runner.py`） | 待对方确认 |
| 2026-10-02 | 信息行对话 | **`project_lib_qt.py` 新增公共/内部符号**：`ProjectLibraryPage._sky_type()`（天体分类星表反查）、`self.gpu_card` 引用 + `gpu_card.hide()`（GPU 条隐藏，`_detect_gpu` 入口保留可恢复）；重新 `import catalog as cat`（v3.0.30 曾随概览卡下线，本次只为反查类型）。信息行文案大改：不再有「目标：」「状态：」「总积分」字样 | 待对方确认 |
| 2026-10-02 | 封面落盘对话 | **`project_model.py` 数据结构新增字段**：`cover_file` / `cover_origin` / `cover_error`（`normalize_project` 会补齐，旧 `projects.json` 直接兼容）；新增常量 `COVER_FILE_W=240` `COVER_FILE_H=320` `COVER_FILE_EXT=".jpg"`；新增函数 `safe_filename()` `cover_file_path_for()` `cover_file_valid()` `ensure_cover_dir()` | 待对方确认 |
| 2026-10-02 | 封面落盘对话 | **`auto_cover()` 优先级已重排**：自定义封面 > 成片导出 > 堆栈成品（原来「手动指定」在最末位，会被成片盖住，属行为变更） | 待对方确认 |
| 2026-10-02 | 封面落盘对话 | `project_lib_qt.py` 新增公共符号：`build_cover_file()` / `cover_file_request()` / `cover_file_forget()` / `_read_image_scaled()` | 待对方确认 |
| 2026-10-02 | 交接板对话（v3.0.51 订正） | **行尾混用·实测清单**：**LF** = `AGENTS.md` `CHANGELOG.md` `README.md` `project_model.py` `pipeline_runner.py`；**CRLF** = `HANDOFF_PROMPT.md` `PRD.md` `project_lib_qt.py` `stack_page_qt.py`。改前一律用 python 探测（`b.count(b'\r\n')`），**别用 `grep -c $'\r$'`**——Git Bash 下该模式退化成只匹配行尾锚，每行都命中、恒为真（实测把纯 LF 的 AGENTS.md 报成 262/262 CRLF）。**字节级替换脚本必须先把 raw 与 old/new 都归一成 LF 再匹配、输出时按探测到的原行尾还原**——否则 CRLF 文件整批 count=0（v3.0.51 第一次跑 9 条 FAIL 7 条就是这个原因） | 待对方确认 |

## 4 待办 / 待同步

- [x] **发布同步已完成**（信息行对话，commit `8b32bb8`）：gui / stack `__version__` 3.0.45 → 3.0.50；`启动_GUI.bat` 7 处版本（字节仍 4585 / CRLF 135）；README「当前版本」与 CHANGELOG 覆盖范围对齐；CHANGELOG 补 v3.0.48、v3.0.50 两条；AGENTS §1 当前版本与各模块标注刷新；HANDOFF_PROMPT 版本行全刷新并去掉「发布同步未完成」字样。VERSION_GUARD PASS。
- [ ] **根目录分区已立规矩（§9-C10）**：新建文件前先看 `FILE_LAYOUT.md`。根目录每多出约 10 个非约定前缀的文件就应归拢一次（用 `git mv`，不用 `rm`）。
- [ ] **v3.0.57 待同步**（新建项目对话，commit `8f5a0a3`）：`project_lib_qt.py` 与 `stack_page_qt.py` 都已升到 **3.0.57**，但 `astro_filter_gui_qt.py` 与 `启动_GUI.bat` 仍是 **3.0.50**（`_selftest_version.py` 的 VERSION_GUARD 因此仍是 FAIL）。按 §9-C3 **同一时刻只由一方做**，需用户指定执行方。
- [ ] **升级后首次启动有一批封面后台重建**（旧 240×320 全部按尺寸失效重生成），属预期行为，异步不阻塞；重建完 `cover_file` 原路径覆盖，不会堆废图。
- [ ] **平铺视图封面仍是同步生成**：`_build_tiles()` 用 `cover_pixmap()` 一次性现算所有可见项目的封面，项目多时切到平铺会卡一下（封面流已走后台队列并按焦点优先）。要改需同时让 `_on_cover_ready` 能刷新平铺项的 icon，否则会永远停在占位块——未做，等用户提。
- [ ] 改详情页（`ProjectDetailView`）时留意：旧项目首次打开会异步补封面，回写 `cover_file` 后 `_on_cover_file_ready` 会**重设 `_baseline`**；若删掉这段，`is_dirty()` 会误判为真并在返回时弹模态保存询问（自检 `_selftest_3026_detail.py` 会卡死）。

## 5 归档（已处理 / 过期）

- 2026-10-02 两个对话同时取 v3.0.47 撞号 → 已固化为 §9-C8。
- 2026-10-02 `project_lib_qt.py` 被两个对话同时改 → 靠双方都做「局部 Edit」才没互相覆盖，已固化为 §9-C1。

---

## 收尾更新模板（照抄，追加到对应小节）

```
# §1
| v3.0.xx | 已占用（未提交） | <主题> · <你的对话标识> |

# §2
| `<commit>` | v3.0.xx | <一句话> | <改动文件> |

# §3（改了共享模块的公共签名 / 数据结构才写）
| YYYY-MM-DD | <你的对话标识> | <模块>：<新增/变更了什么> | 待对方确认 |

# §4
- [ ] <待同步 / 待办>
```

*（内容由AI生成，仅供参考）*
