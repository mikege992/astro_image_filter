---
AIGC:
    Label: "1"
    ContentProducer: 001191440300708461136T1XGW3
    ProduceID: dfa9f150cff9920e0afa0d8038a92253_b5971482bb2811f19ba1525400638852
    ReservedCode1: qQ4Z2bAqxBzHRqGi87wkmIBvHAIJAGLQfoCaQqyWLhkx7PCfHLWzCc5HpPPpBSt6bwM4Hb0TqLYKDaWWO1k7vTty4vOvzE13t1hac+jy5AkUY+9BPrE6n0O1hOTd2BtJDtW342HKfWk6ZN6JxfT/mGrq6UGb+M47xFzYFbpwIIGNdgMlbjR/Zkl09ik=
    ContentPropagator: 001191440300708461136T1XGW3
    PropagateID: dfa9f150cff9920e0afa0d8038a92253_b5971482bb2811f19ba1525400638852
    ReservedCode2: qQ4Z2bAqxBzHRqGi87wkmIBvHAIJAGLQfoCaQqyWLhkx7PCfHLWzCc5HpPPpBSt6bwM4Hb0TqLYKDaWWO1k7vTty4vOvzE13t1hac+jy5AkUY+9BPrE6n0O1hOTd2BtJDtW342HKfWk6ZN6JxfT/mGrq6UGb+M47xFzYFbpwIIGNdgMlbjR/Zkl09ik=
---

# ARCHITECTURE.md — AstroImageFilter 架构与调用链

| 项目 | 内容 |
|---|---|
| 文档版本 | v1.1（2026-09-30） |
| 对应产品版本 | GUI **v3.0.10** ／ 识别引擎 v2.10.2 ／ 堆栈引擎 v1.19.1 |
| 项目根目录 | `H:\astro_image_filter` |
| 事实来源 | 源码：`astro_gui/`、`stack_page_qt/`、`project_lib_qt/`、`project_model/`、`qt_ui_kit.py`、`astro_image_filter.py`、`astro_stack.py` |

---

## 1. 分层总览

```
┌─────────────────────────────────────────────────────────────────────┐
│ 界面层（可变）                                                        │
│  astro_filter_gui_qt.py ── MainWindow(FluentWindow)                  │
│     ├─ FilterPageQt (筛选识别页: 参数列 + 结果表 + 统计条)             │
│     │    ├─ BatchWorker(QThread)   ── 批量识别                        │
│     │    ├─ PreviewWorker(QThread) ── 单帧预览                        │
│     │    └─ WheelRelay / install_wheel_relay（滚轮转发）              │
│     └─ StackPageQt (对齐堆栈页)  ← stack_page_qt/（包）                  │
│          ├─ _StackWorker(QThread) ── 运行堆栈                          │
│          ├─ PvView（预览画布：缩放 / 平移）                            │
│          └─ _LeftWidthPolicy（左栏宽度策略）                           │
│  qt_ui_kit.py ── PBtn / TTBtn / Edit / Lbl / HSlider + 主题工具        │
├─────────────────────────────────────────────────────────────────────┤
│ 引擎层（冻结，一行不改）                                               │
│  astro_image_filter.py (v2.10.2) ── 读图 / 星点 / 判据 / 批量多进程    │
│  astro_stack.py       (v1.19.1) ── 对齐 / 分段 / 叠加 / 预览 / 过程文件 │
├─────────────────────────────────────────────────────────────────────┤
│ 平台层                                                                │
│  配置: %APPDATA%\AstroImageFilter\config.json + error.log             │
│  删除: SHFileOperationW(Win) / send2trash·Finder(mac) / freedesktop   │
│  并行: multiprocessing（打包后依赖 freeze_support）                    │
└─────────────────────────────────────────────────────────────────────┘
```

分层约束（对应 `AGENTS.md` R3/R4）：**界面层可改、引擎层冻结**。界面层通过公开函数调用引擎，不复制引擎算法。

---

## 2. 模块职责表

> ⚠️ 本表是 **v3.0.10 时期**的快照，行数/版本列已过期；**模块名列已按 2026-10-11 的包化整改更正**。
> 当前状态请看 `PROJECT_MAP.md`，整改决策见 `REFACTOR_LOG.md` §6。

| 模块 | 体量 | 版本 | 职责 | 关键成员 |
|---|---|---|---|---|
| `astro_gui/`（包，入口薄壳 `astro_filter_gui_qt.py`） | 12 文件 | v3.1.5 | 主窗口、筛选识别页、配置读写、回收站删除、自检入口 | `MainWindow`、`FilterPageQt`、`BatchWorker`、`PreviewWorker`、`WheelRelay`、`install_wheel_relay`、`PARAM_GROUPS`、`TABLE_COLS`、`HEADERS`、`col_widths`、`load_config`/`save_config`、`config_dir`/`config_path`、`_write_error_log`、`parse_geometry`、`is_readonly`、`trash_target_ok`、`send_to_trash`、`_parse_argv`、`main` |
| `stack_page_qt/`（包，13 文件） | 13 文件 | v3.1.5 | 对齐堆栈页：参数区、预览、帧列表、日志、运行控制、左栏宽度策略 | `StackPageQt`、`_StackWorker`、`PvView`、`_LeftWidthPolicy`、`_left_min_panel_width`、`_WheelRelay`、`_add_to_splitter`、`fold_filename`、`pil_to_pixmap`、`collect_config`/`apply_config`、取值表 `SRC_VALUES`/`SEG_VALUES`/`ALIGN_ITEM`/`STACK_ITEM`/`REF_ITEM`/`CANVAS_ITEM`/`PAR_ITEM`/`GPU_ITEM`/`ALIGN_STRGY_ITEM` |
| `qt_ui_kit.py` | 111 行 | v3.0.1 特性级 | 界面层共用控件工厂与主题工具 | `PBtn`、`TTBtn`、`Edit`、`Lbl`、`HSlider`、`accent_text_color`、`make_scroll_theme_aware`、`apply_splitter_style` |
| `astro_image_filter.py` | 1157 行 | v2.10.2 | 识别引擎：图像读取、星点检测、判据计算、批量多进程、CLI | `read_fits_array`、`load_image`、`detect_stars`、`star_aspect`、`star_aspect_intensity`、`count_peaks`、`_is_elongated`、`_trail_highpass`、`_trail_pos_ratio`、`_trail_line_stats`、`detect_trails`、`analyze_image`、`collect_files`、`cpu_physical_cores`、`auto_worker_count`、`_pool_init`、`_worker_task`、`make_error_row`、`analyze_batch`、`main` |
| `astro_stack.py` | 3646 行 | v1.19.1 | 堆栈引擎：帧读取、对齐解算、分段、分带叠加、成品写出、过程文件与缓存、CLI | `default_params`、`normalize_params`、`FrameSource`、`read_frame_hwc`、`detect_align_stars`、`build_triangles`、`match_by_triangles`、`solve_pair`、`solve_align_parallel`、`split_segments`、`pick_ref_frame`、`resolve_manual_ref`、`combine_band`、`stretch_to_8bit`、`save_fits_stack`、`save_fits_stack16`、`save_png_preview`、`read_stack_hwc`、`downsample_hwc`、`_prepare`、`_release`、`run_stack`、`run_stack_all_segments`、`process_dir`、`process_file`、`clean_process_files`、`star_cache_path`/`load_star_cache`/`save_star_cache`、`write_reg_csv`/`load_reg_csv`、`available_memory_mb`、`auto_mem_budget_mb`、`resolve_parallel_workers`、`probe_gpu`、`resolve_gpu_backend`、`compute_bands_in_flight`、`cli_main` |
| `astro_filter_gui.py` / `stack_page.py` | 87KB / 89KB | v2.10.1 / v2.12.0 | 旧 Tkinter 版（并存保留，新功能不加这里） | — |

---

## 3. 调用链

### 3.1 启动链

```
启动_GUI.bat
  └─ python astro_filter_gui_qt.py
       └─ main()
            ├─ SetCurrentProcessExplicitAppUserModelID("AstroImageFilter.Qt.3")   # Win 任务栏图标聚合
            ├─ QApplication.setHighDpiScaleFactorRoundingPolicy(PassThrough)
            ├─ MainWindow()                        # FluentWindow
            │    ├─ load_config() → config.json（缺失/损坏 → {}，全走默认）
            │    ├─ 顶部 SegmentedWidget（筛选识别 / 对齐堆栈）+ 主题按钮
            │    ├─ FilterPageQt()  ── apply_config: params / judges / input_dir / workers / columns
            │    ├─ StackPageQt()   ── apply_config(cfg["stack"])
            │    ├─ _apply_geometry(cfg["geometry"])  # 按 availableGeometry 钳制
            │    └─ showMaximized()（v3.0.3：默认最大化）
            └─ app.exec()
```

### 3.2 筛选识别链

```
FilterPageQt 上点击运行
  └─ BatchWorker(QThread).start()
       └─ af.analyze_batch(files, params, workers=..., use_parallel=...)
            ├─ collect_files(input_path, exts)         # 收集支持的图像
            ├─ 并行分支：ProcessPoolExecutor(_pool_init, max_workers=auto_worker_count(...))
            │     └─ _worker_task(task) × N
            │           └─ analyze_image(path, params)
            │                 ├─ load_image / read_fits_array
            │                 ├─ detect_stars → star_aspect / star_aspect_intensity / count_peaks
            │                 ├─ _is_elongated（拉线形状比）
            │                 ├─ detect_trails → _trail_highpass / _trail_pos_ratio / _trail_line_stats
            │                 └─ 返回 dict：n_stars / fwhm / elong / sat / satellite / airplane / sky /
            │                          verdict(OK|BAD|ERROR) / issues
            ├─ 串行分支：逐帧 analyze_image
            └─ 失败帧：make_error_row(path, reason) → verdict="ERROR"
       └─ 信号槽 → 主线程回填结果表行 / 刷新统计条 / 收尾提示
```

单帧预览：`PreviewWorker(QThread)` 解码选中帧 → 主线程显示（不写盘、不阻塞界面）。
删除：`is_readonly` / `trash_target_ok` 前置检查 → `send_to_trash`（平台分支）。

### 3.3 对齐堆栈链

```
StackPageQt 上点击「开始对齐堆栈」
  └─ collect_config() → params（界面取值 → 内部取值，见 PRD §6.4）
       └─ _StackWorker(QThread).run()
            ├─ seg_all 为真 → astro_stack.run_stack_all_segments(files, params, on_step, stop_flag, log)
            └─ 否则        → astro_stack.run_stack(files, params, on_step, stop_flag, log, ...)
                 ├─ normalize_params(params)        # 类型纠正 + 非法值回退默认（夹幅见 §5）
                 ├─ _prepare(files, p, on_step, stop_flag, log)
                 │    ├─ auto_mem_budget_mb / resolve_parallel_workers / resolve_gpu_backend
                 │    ├─ available_memory_mb → compute_bands_in_flight  # 分带并发预算
                 │    ├─ load_star_cache / detect_align_stars（命中缓存则跳过读盘与检测）
                 │    └─ split_segments(star_pts, smalls, p, ...)       # 分段
                 ├─ pick_ref_frame(...) / resolve_manual_ref(...)       # 参考帧
                 ├─ 对齐：solve_align_parallel(...)（parallel 档）
                 │        或链式：solve_pair(...) 逐帧依赖上一成功帧
                 │        └─ build_triangles / match_by_triangles / ncc_small 校验
                 ├─ 叠加：FrameSource 按行带只读取像素 → warp_band → combine_band(mode, kappa, iters)
                 ├─ 写出：save_fits_stack / save_fits_stack16 / save_png_preview / write_reg_csv
                 └─ _release(prep) + clean_process_files（勾选清理时）
            ├─ 预览：read_stack_hwc + downsample_hwc（最长边 ≤ 1800px）→ stretch_to_8bit → PvView
            └─ 信号槽 → 主线程刷新日志 / 进度 / 成品预览
```

「中止」：界面按钮 → `stop_fn`/`stop_flag` → 引擎在步骤回调处检查并安全退出。

---

## 4. 线程模型

| 层 | 机制 | 说明 |
|---|---|---|
| 界面线程 | Qt 主线程（事件循环） | 只做 UI 渲染与信号处理；不执行读图 / 检测 / 叠加 |
| 工作线程 | `QThread` 子类 | 筛选：`BatchWorker`（批量识别）、`PreviewWorker`（单帧预览）；堆栈：`_StackWorker`（运行堆栈） |
| 通信 | 信号槽 | 行回填 / 进度 / 日志 / 完成 / 异常信号回主线程；界面永不直接操作工作线程内部状态 |
| 中止 | 停止标志 / 回调 | 引擎在 `on_step` / `stop_flag` 检查点退出，保证半途可停 |
| 语言 | Python | 引擎内部再起 `multiprocessing` 进程池（见下） |

### 4.1 多进程策略

| 引擎 | 进程池 | 初始化 | 工作单元 |
|---|---|---|---|
| `astro_image_filter.analyze_batch` | `ProcessPoolExecutor` | `_pool_init` | `_worker_task`（单帧 `analyze_image`） |
| `astro_stack` | 检测 / 对齐 / 分带 warp 三处 | `_pool_init_worker` / `_align_pool_init` | `_detect_worker`、`_align_worker`、`_warp_band_worker` |

**打包红线**：引擎使用多进程，PyInstaller 打包后子进程会重新导入入口模块。因此 `--windowed` exe 的入口文件必须**先 `multiprocessing.freeze_support()`，再转调界面 `main()`**；否则会出现无限重开窗口。详见 `DEV_GUIDE.md` §6 与 `GOTCHAS.md` G05。

并行规模：`resolve_parallel_workers(p)` 把 `parallel_level`（`eco` / `balanced` / `aggressive`）换算为进程数——省电=单进程、均衡=物理核-1（默认）、激进=逻辑核-1。

---

## 5. 内存与性能策略

### 5.1 内存预算

| 机制 | 函数 | 规则 |
|---|---|---|
| 可用内存探测 | `available_memory_mb` | 探测本机可用物理内存 |
| 自动预算 | `auto_mem_budget_mb` | `(可用 − 预留) × 0.60`；预留守系统 / 桌面 / GUI 余量 `MEM_RESERVE_MB = 2048`；探测失败回退 `MEM_FALLBACK_MB = 512` |
| 手工预算 | `normalize_params` | `mem_budget_mb`：`0` = 自动推算；正数夹幅 `64 ~ 8192` |
| 分带并发 | `compute_bands_in_flight` + `_band_height` | 按帧数 / 带宽 / 通道数 / 预算推算同时在处理的行带数量 |
| 零临时文件 | `FrameSource` | 只读映射源 FITS、按行带取像素，临时占用归零（v2.5.0；707 帧原需约 70GB 临时空间） |
| 强制串行 | `parallel_level=eco` / `parallel_workers=0` | 排查问题用 |

### 5.2 GPU 旁路

`probe_gpu()` 探测设备 → `resolve_gpu_backend(p, log)` 给出 `cpu` / `cuda` / `opencl`。

⚠️ **v3.1.20 起界面不再提供 `force` 档**（用户拍板下线）：实测该档对速度零影响 —— 它只把
`setUseOpenCL(True)` 打开，而本程序像素运算传的都是普通 numpy 数组，OpenCV 仅在显式使用
`cv2.UMat` 时才走 OpenCL（换 UMat 实测反而慢约 50 倍）。CUDA 加速因此标记为**待开发**，
两个引擎当前都只用 CPU。引擎侧 `force` 代码保留（冻结文件），但已无界面入口。

| `gpu_accel` | 行为 |
|---|---|
| `auto`（默认） | 有 CUDA 设备才用，否则回退 CPU。界面文案：「自动：CUDA 加速（待开发）」 |
| ~~`force`~~ | **v3.1.20 界面下线**（引擎仍认，无入口） |
| `off` | 只用 CPU。界面文案：「关闭：只用 CPU」 |

### 5.3 过程文件与缓存（`astro_stack` v1.10+ / v1.13）

| 类型 | 落点 | 复用 / 清理 |
|---|---|---|
| 星点缓存 `.npz` | 过程文件目录（默认 `源帧文件夹\process_files\`） | 按文件名 + 大小 + 修改时间 + 检测参数签名校验；参数一变即作废重算 |
| 对齐数据 CSV | 同上 | `--compute-only` 只算矩阵；`--use-reg` 复用矩阵重跑 warp（与首次逐像素最大差 0） |
| 对齐报告 CSV | 同上 | 含每帧变换矩阵六分量（`M00/M01/M02/M10/M11/M12`）与 FWHM 列 |
| 清理 | `clean_process_files` | 运行结束后删除**本次写出**的过程文件及随之产生的空目录；成品 FITS / PNG 不受影响 |

### 5.4 界面侧性能约定

| 约定 | 实现 |
|---|---|
| 大表格不卡 | 结果表逐行回填，仅「文件」「原因」两列自适应，其余固定宽（`col_widths`） |
| 长文件名不撑破 | `fold_filename(name, max_len, head, tail)` 折叠 |
| 预览降采样 | `downsample_hwc(hwc, max_side)` 整数步进切片，最长边压到 1800px 内（不插值） |
| 滑块节流 | 拖动合并节流后现场重拉伸，只改屏幕像素、不写盘 |
| 滚轮不失效 | `WheelRelay` / `install_wheel_relay`：除输入类 / 滑块类控件外，子控件滚轮一律转发给参数区滚动条 |

---

## 6. 配置结构（`config.json`）

### 6.1 位置与写入

| 项 | 值 |
|---|---|
| 目录常量 | `CONFIG_DIRNAME = "AstroImageFilter"` |
| 文件名 | `CONFIG_FILENAME = "config.json"` |
| 结构版本 | `CONFIG_SCHEMA = 1`（`save_config` 自动写入 `schema_version`） |
| Windows 路径 | `%APPDATA%\AstroImageFilter\config.json` |
| macOS 路径 | `~/Library/Application Support/AstroImageFilter/config.json` |
| 其它平台 | `$XDG_CONFIG_HOME/AstroImageFilter/` 或 `~/.config/AstroImageFilter/` |
| 覆盖（自检用） | 环境变量 `ASTRO_FILTER_CONFIG_DIR` 优先 |
| 写入方式 | 原子写：先写 `config.json.tmp` 再 `os.replace`；失败仅写 `error.log`，不影响识别主流程 |
| 读取容错 | 文件不存在 / JSON 损坏 / 顶层非 dict → 返回 `{}`（全部走默认值） |

同目录下 `error.log` 记录配置写入失败、启动异常等（`_write_error_log`，同时打印到 stderr，不弹窗）。

### 6.2 顶层键

| 键 | 类型 | 归属页 | 说明 |
|---|---|---|---|
| `schema_version` | int | 全局 | 配置结构版本（写入时自动填 `1`） |
| `theme` | str | 全局 | `light` / `dark`，重启恢复 |
| `geometry` | str | 全局 | `WxH+X+Y`（`parse_geometry` 解析，支持负坐标） |
| `maximized` | bool | 全局 | 上次是否最大化启动（v3.0.3） |
| `params` | dict | 筛选页 | 20 个筛选参数（键名见 PRD §6.2） |
| `judges` | dict | 筛选页 | 7 个判据开关：`min_stars` / `fwhm_min` / `fwhm_max` / `sat` / `elong` / `trail` / `sky` |
| `input_dir` | str | 筛选页 | 上次输入目录 |
| `workers` | str | 筛选页 | 并行进程档位（`自动` / `1` / `2` / `3` / `4` / `6` / `8` / `12`，即 `WORKER_VALUES`） |
| `skip_stack` | bool | 筛选页 | 「跳过堆栈成品（STACK_ 前缀）」开关，默认 `True`：勾选时文件名以 `STACK_` 开头的帧不参与识别 |
| `columns` | dict | 筛选页 | 结果表各列宽度 |
| `sash` | int | 全局 | 页面级左右分栏宽度位置 |
| `stack` | dict | 堆栈页 | 见 §6.3 |

### 6.3 `stack` 子键（`StackPageQt.collect_config` / `apply_config`）

| 键 | 类型 | 取值 | 默认 |
|---|---|---|---|
| `src_mode` | str | `SRC_VALUES`：识别结果 OK 帧 / 输入目录全部帧 / 指定目录 | 识别结果 OK 帧 |
| `src_dir` | str | 指定帧目录 | `""` |
| `align` | str | `similarity` / `translation` | `similarity` |
| `align_strategy` | str | `chain` / `parallel` | `chain` |
| `stack` | str | `kappa` / `mean` / `median` | `kappa` |
| `ref` | str | `best` / `cover` / `first` / `middle` / `manual` | `best` |
| `ref_frame` | str | 序号或文件名片段 | `""` |
| `kappa` | str | `0.5 ~ 10.0` | `3.0`（引擎默认，界面回退） |
| `kappa_iters` | str | `1 ~ 5` | 引擎默认 |
| `seg` | str | `SEG_VALUES` 四项（界面原文，非内部值） | 只堆最大段（推荐） |
| `seg_no` | int | `1 ~ 999` | `1` |
| `seg_min_frac` | str | `0.0 ~ 0.95` | 引擎默认 |
| `canvas` | str | 界面原文三项 | 最小化：全体帧公共交集（推荐） |
| `min_cover` | str | `>= 1` | 引擎默认 |
| `parallel` | str | `eco` / `balanced` / `aggressive` | `balanced` |
| `gpu` | str | `auto` / `force` / `off` | `auto` |
| `out_custom` | bool | 是否自定义输出目录 | `false` |
| `out_dir` | str | 自定义输出目录 | `""` |
| `save_fits` / `save_png` / `save_report` | bool | 三类产物是否写出 | 引擎默认口径 |
| `process_dir` | str | 过程文件目录（留空＝默认 `源帧文件夹\process_files\`） | `""` |
| `clean_process` | bool | 结束后清理过程文件 | `false` |
| `pv_ev` / `pv_hi` / `pv_asinh` | number | 预览拉伸口径（亮度 EV / 白点 / asinh） | 引擎默认口径 |

> ⚠️ 兼容性口径：`seg` / `canvas` 等键在配置中保存的是**界面原文**（如「只堆最大段（推荐）」），读取时按取值表还原；引擎侧另有内部值（`largest` / `off`、`min` / `cog` / `max`）。改动界面文案会破坏旧配置兼容，**不要改文案**。

---

## 7. 错误处理与日志

| 层面 | 策略 |
|---|---|
| 配置层 | 读写失败只写 `error.log` + stderr，不弹窗、不中断；非法值不写盘（保留上次有效值） |
| 单帧层 | 解码 / 分析失败 → `make_error_row(path, reason)`，`verdict="ERROR"`，`issues` 记原因，整批不中断 |
| 对齐层 | 单帧对齐失败 → `_align_fail_info(note)` 记入 `load_fail` / 失败清单并在日志说明，其余帧继续 |
| 预览层 | 回读成品失败只记日志，GUI 退回内存预览图（相应控件置灰） |
| 界面层 | 工作线程异常经信号回主线程提示；顶部启动异常走 `_write_error_log` |
| 日志语言 | 全部中文 |

---

## 8. 常见改动落点（给接手的 Agent）

| 想改什么 | 改哪里 | 注意 |
|---|---|---|
| 筛选页参数项 / 默认值 / 分组 | `astro_filter_gui_qt.py` 的 `PARAM_GROUPS` | 参数键要与引擎 `analyze_image` 口径一致；改默认值等于改产品行为，需在 CHANGELOG 说明 |
| 结果表列 | `TABLE_COLS` / `HEADERS` / `col_widths` | 列 key 必须与引擎返回 dict 字段同名 |
| 堆栈页控件与布局 | `stack_page_qt/` 的 `StackPageQt` 布局段（`build.py` / `state.py`） | 左栏必须接入 `_LeftWidthPolicy`，行尾保留 `addStretch(1)`（见 `GOTCHAS.md` G07/G08） |
| 界面通用控件样式 / 主题适配 | `qt_ui_kit.py` | 新增控件工厂放在这里，不要在页面里散写 QSS |
| 配置新增持久化项 | `collect_config` / `apply_config` + 顶层键读写处 | 只增不改（`AGENTS.md` R6）；读不到时回退默认 |
| 引擎能力（如新增判据） | **不改引擎**，作为需求上报 | 引擎冻结（R3） |
*（内容由AI生成，仅供参考）*
