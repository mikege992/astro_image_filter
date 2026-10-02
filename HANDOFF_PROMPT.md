---
AIGC:
    Label: "1"
    ContentProducer: 001191440300708461136T1XGW3
    ProduceID: dfa9f150cff9920e0afa0d8038a92253_f5d184bcbb2b11f1a1bf52540064ee0f
    ReservedCode1: WUFqqYsxGDLBRLpIjOIoWUQ0a12Ll5Xykybyp0G540spgGhFdmPCnooja+4BvRhStc10Xt3Q34/1SjdyA4hvmOpbaDlrw+UinLKL63maidy+rlY6QjUdMYzburGG5OJRJyzoNMOSfIc85wvSR0UsCFFbUuDhtGZMT4HKmkGtbBa46CthSlp+V0QITZw=
    ContentPropagator: 001191440300708461136T1XGW3
    PropagateID: dfa9f150cff9920e0afa0d8038a92253_f5d184bcbb2b11f1a1bf52540064ee0f
    ReservedCode2: WUFqqYsxGDLBRLpIjOIoWUQ0a12Ll5Xykybyp0G540spgGhFdmPCnooja+4BvRhStc10Xt3Q34/1SjdyA4hvmOpbaDlrw+UinLKL63maidy+rlY6QjUdMYzburGG5OJRJyzoNMOSfIc85wvSR0UsCFFbUuDhtGZMT4HKmkGtbBa46CthSlp+V0QITZw=
---

# HANDOFF_PROMPT.md — AstroImageFilter 接手提示词

| 项 | 内容 |
|---|---|
| 用途 | 一段可**整段复制**投喂给其他 AI Agent 的项目交接提示词 |
| 对应版本 | GUI **v3.0.49**（`project_lib_qt.py` 内 `__version__ = "3.0.49"`；`astro_filter_gui_qt.py` / `stack_page_qt.py` 内仍是 `"3.0.45"`，**发布同步未完成**）/ 识别引擎 `astro_image_filter.py`（v2.10.2 线）/ 堆栈引擎 `astro_stack.py` **v1.19.2** |
| 配套文档 | **`HANDOFF_LIVE.md`（开工先读）** `AGENTS.md`（必看 §9 并行协作约定） `ARCHITECTURE.md` `PRD.md` `DEV_GUIDE.md` `CHANGELOG.md` `GOTCHAS.md` |
| 维护 | 代码升版后同步更新本文件 §2 的版本号与 §4 的文档清单；**跨对话的协作状态一律写 `HANDOFF_LIVE.md`，不写在本文件** |

---

## 提示词正文（整段复制，勿含首尾围栏行）

```markdown
# 接手提示词 · AstroImageFilter

## 1 身份与任务
你是接手 AstroImageFilter 项目的 AI 开发 Agent。前一位 Agent 已完成 Qt 界面重置（GUI v3.0.5）与 Windows exe 分享包交付。你接手后继续做界面优化 / 功能修改 / 打包。
目标：改动可验证、版本可追溯、产物可直接交付用户；且**不破坏既有算法与配置兼容**。

## 2 项目一句话
AstroImageFilter：天文摄影（深空 / 星野）桌面工具。第一步批量筛选废帧（星点数 / FWHM / 过曝 / 卫星线 / 飞机线 / 星点拉线 / 背景天光，只提示、不替用户判死刑、不改原图、不产出文件）；第二步把通过筛选的亮场按星点对齐 + Kappa-Sigma 堆栈成一张成品 FITS（可选 PNG）。纯本地运行，无网络依赖。

当前状态 / 技术栈 / 环境
- 版本：GUI **v3.0.49**（`project_lib_qt.py` 内 `__version__ = "3.0.49"`；`astro_filter_gui_qt.py` / `stack_page_qt.py` 内 `__version__ = "3.0.45"`，**待发布同步**）；识别引擎 `astro_image_filter.py`（v2.10.2 线）；堆栈引擎 `astro_stack.py` **v1.19.2**；旧 Tkinter 版 `astro_filter_gui.py` / `stack_page.py` 保留可用（勿删勿改）。
- 技术栈：Python + PySide6 6.11.2 + PySide6-Fluent-Widgets 1.11.3（WinUI Fluent 风格）；两页 =「① 筛选识别」「② 对齐堆栈」；顶部横向导航 + 浅 / 暗主题一键切换。
- 环境：Windows 10 (Build 19045)；项目真实解释器 `C:\Users\Administrator\AppData\Local\Python\bin\python.exe`（Python 3.14.6）。**系统默认 `python` 没有 PySide6**，凡 Qt 相关命令必须用该解释器。
- 依赖（`requirements.txt`）：numpy / opencv-python / astropy / rawpy / pillow + PySide6 / PySide6-Fluent-Widgets / send2trash。

## 3 工作目录与关键文件
ROOT = `H:\astro_image_filter\`

| 文件 | 作用 |
|---|---|
| `astro_filter_gui_qt.py` | **Qt 入口 + 筛选识别页**（`main()` / `MainWindow` / `FilterPageQt` / `BatchWorker` / `PreviewWorker` / `WheelRelay`） |
| `stack_page_qt.py` | Qt 对齐堆栈页（`StackPageQt` / `_StackWorker` / `_LeftWidthPolicy` / `PvView`） |
| `qt_ui_kit.py` | 主题与控件小工具（`make_scroll_theme_aware` 等） |
| `astro_filter_gui.py` / `stack_page.py` | 旧 Tkinter 版（保留，勿动） |
| `astro_image_filter.py` | 识别引擎（**勿改**）；CLI：`python astro_image_filter.py <目录>` |
| `astro_stack.py` | 堆栈引擎（**勿改**）；CLI：`python astro_stack.py <目录> [选项]` |
| `启动_GUI.bat` | Windows 一键启动（自动定位解释器、补装依赖、启动 v3.0.49，失败可退回旧版）。**纯 CRLF 4585 字节，改版本号必须字节级等长替换** |
| `启动_命令行识别.bat` | 命令行批量识别 |
| `启动_GUI.command` / `build_mac.sh` | macOS 启动 / 打包（脚本仍指向旧 Tk 版，未适配 Qt） |
| `requirements.txt` / `README.md` | 依赖清单 / 用户向说明（含文档索引） |
| `PRD.md` `AGENTS.md` `ARCHITECTURE.md` `DEV_GUIDE.md` `CHANGELOG.md` `GOTCHAS.md` | 六份接手文档（见 §4） |
| `AstroImageFilter_v3.0.4_win64_exe/` + `.zip` | 已交付的 Windows 免安装 exe 分享包 |
| `*.bak_*` / `*.a1~a4` / `verify_*` / `dist_*` / `_srcpkg*` / `diag_*.png` / `gui_*.png` | 历史留档，**勿删** |

运行期文件（**不在 ROOT**）：配置文件 `%APPDATA%\AstroImageFilter\config.json`（macOS：`~/Library/Application Support/AstroImageFilter/`）；错误日志 = 同目录 `error.log`；自检隔离用环境变量 `ASTRO_FILTER_CONFIG_DIR`。

## 4 必读文档顺序
| 顺序 | 文档 | 作用 |
|---|---|---|
| **0** | **`HANDOFF_LIVE.md`** | **开工第一份读**：别的对话刚改了什么、版本号被谁占了、留给你的报备、待同步项。读完再往下 |
| 1 | `AGENTS.md` | 30 秒上手：目录速查、常用命令、改码铁律、禁区。**必读 §9 多 Agent 并行协作约定** |
| 2 | `ARCHITECTURE.md` | 分层与模块职责、调用链、QThread / 多进程模型、内存策略、`config.json` 键结构 |
| 3 | `PRD.md` | 功能清单与参数含义、界面布局约定、版本里程碑、验收标准（改功能前对照） |
| 4 | `DEV_GUIDE.md` | 装依赖、启动、打包（Win exe / macOS）、日志与配置位置、最小验证方法 |
| 5 | `CHANGELOG.md` | v1.x → v3.0.49 逐版本变更（含界面换皮、加速改造、左栏布局三次修复、封面落盘） |
| 6 | `GOTCHAS.md` | 22 条踩坑（现象 / 原因 / 解法）。**动手写码前扫一遍** |

分工：命令看 AGENTS / DEV_GUIDE，结构看 ARCHITECTURE，需求看 PRD，历史看 CHANGELOG，避坑看 GOTCHAS，协作状态看 HANDOFF_LIVE。
**并行协作时**：先读 `HANDOFF_LIVE.md` 再读 `AGENTS.md` §9；改完把改动与版本占用回写进 `HANDOFF_LIVE.md`。

## 5 硬约束（违反即返工）
R1 **版本号必递增**：改动必须升 GUI 版本号，并同步 `__version__`、`astro_filter_gui_qt.py` 与 `stack_page_qt.py` 的文件头修订记录、`启动_GUI.bat` 标题、窗口标题、`CHANGELOG.md`。
R2 **引擎不动**：`astro_stack.py` 与 `astro_image_filter.py` 一行不改、版本号也不动；界面问题一律在 GUI 层解决。
R3 **中文日志**：面向用户的一切日志 / 提示 / 错误原因用中文。
R4 **配置兼容**：`config.json` 键名与取值口径只增不改；旧配置必须能直接启动；缺失 / 非法项逐项回退默认值，非法值不写盘。
R5 **不阻塞界面**：耗时工作放 `QThread`，控件只在主线程改，全部走信号槽。
R6 **效率优先**：只做最小验证（编译 + 离屏构造 + 布局 / 参数断言），不做截图与端到端实拍测试。
R7 **产物只落 output 目录**：中间文件写会话 temp 目录，最终产物写 output 目录，不落桌面。
R8 **交接板必读必写**：多人 / 多对话并行改同一目录时，开工先读根目录 `HANDOFF_LIVE.md`，收尾回写（版本号占用 / 改动 / 报备 / 待办）。各对话的 `.workbuddy/memory` **相互隔离**，不能靠它传递信息。

## 6 常用命令（PowerShell；先执行前两行定义变量）
$ROOT = "H:\astro_image_filter"
$py = "C:\Users\Administrator\AppData\Local\Python\bin\python.exe"
cd $ROOT

启动 Qt 界面（v3.0.49，推荐）：  & $py astro_filter_gui_qt.py
启动旧版界面（Tkinter）：      & $py astro_filter_gui.py
装依赖（GBK 控制台下崩溃时走镜像）： & $py -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
编译自检： & $py -m py_compile astro_filter_gui_qt.py stack_page_qt.py qt_ui_kit.py
离屏最小验证（必须隔离配置，避免污染用户配置）：
  $env:QT_QPA_PLATFORM = "offscreen"; $env:ASTRO_FILTER_CONFIG_DIR = "$env:TEMP\aif_selftest"; & $py -c "import astro_filter_gui_qt as m; from PySide6.QtWidgets import QApplication; app = QApplication([]); w = m.MainWindow(); print('selftest ok', m.__version__)"
命令行批量识别： & $py astro_image_filter.py "D:\frames"
命令行对齐堆栈： & $py astro_stack.py "D:\frames" --out-dir "D:\out"
打包 Win exe（onedir；先在构建目录放入源码 + 自建 `frozen_entry.py`）：
  pyinstaller --noconfirm --onedir --windowed --name AstroImageFilter_v3.0.49 --hidden-import astro_image_filter --hidden-import astro_stack frozen_entry.py
macOS 打包（现状：脚本仍指向旧 Tk 版 v2.1.1）： ./build_mac.sh

## 7 禁区与常见坑
禁止：删历史留档（`*.bak_*` / `*.a1~a4` / `verify_*` / `dist_*` / `_srcpkg*` / 历史 zip 与 png）；改 `config.json` 键名或删除旧键；用系统默认 `python` 跑 Qt 代码；自检使用真实配置目录；把界面问题改到引擎里；引入 scipy 之类新重依赖；编造未实测的功能、命令与路径。
常见坑 → 全文见 `GOTCHAS.md`，速查：
G01 默认 python 无 PySide6 ｜ G02 GBK 下 pip 崩溃改镜像 ｜ G03 QSplitter 不吃 stretch（用初始比例 + 拉伸因子）｜ G04 暗色白底（`setTheme` 不会改 QPalette）｜ G05 打包后窗口反复重开（入口缺 `freeze_support`）｜ G06 坏帧走 `load_fail` 不抛异常 ｜ G07 左栏控件越界（删硬下限 + 统一宽度策略）｜ G08 QGridLayout 拉伸列把控件顶到最右（固定标签宽 + 行尾留白）｜ G09 子控件滚轮不冒泡（`WheelRelay`）｜ G10 `FluentWindow` 无顶部导航（自建 `SegmentedWidget`）｜ G11 工作线程禁止直接碰控件 ｜ G12 窗口几何未钳制导致"看不见窗口" ｜ G13 配置原子写 ｜ G14 删除失败要原样上报、不静默降级 ｜ G15 自检必须隔离配置 ｜ G16 堆栈按行带省内存 ｜ G17 打包体积瘦身 ｜ G18 三条版本线勿互相同步 ｜ G19 分发包放深目录启动报脚本异常 ｜ G20 `sed -i` 改 `启动_GUI.bat` 会吃掉 CRLF ｜ G21 截图验证四陷阱（grab 丢底色 / 半透明顶层全白 / grabWindow(0) 依赖前台 / 子对话框残影）｜ G22 文本模式读写把 CRLF 吃成 LF（**改文件一律字节级；判行尾也用 python 计数，别用 grep**）

## 8 交付与汇报要求
固定动作：改代码 → 升版本号 + 补文件头修订记录 → 编译自检 → 离屏最小验证 → 汇报。
汇报模板（中文、无客套）：
 1) 做了什么（一句话）；2) 改了哪些文件（绝对路径）；3) 版本号（旧 → 新）；4) 验证项与结论（逐条，附实测数字）；5) 未做 / 受限部分；6) 下一步建议。
硬性要求：结论必须有工具输出或源码支撑；未验证的必须标注"未验证"；不编造文件名 / 路径 / 命令；不用表情符号。
```

---

## 使用说明

1. **复制方式**：复制上面代码块内**从 `# 接手提示词 · AstroImageFilter` 到最后一行**的全部内容（不含首尾的围栏行），作为 system prompt 或首条消息投喂给任意具备文件读写与 shell 能力的 AI Agent。
2. **换机器必改两处**：§3 的 `ROOT` 与 §6 的 `$py` 解释器路径改为目标机器的真实路径；其余内容与机器无关。
3. **配合文档使用**：本提示词只是入口索引。投喂后要求 Agent **先读 `HANDOFF_LIVE.md` 与 `AGENTS.md`（尤其 §9 并行协作约定）再动手**，任何细节以项目文档与源码为准，不得凭提示词内的摘要直接改码。
4. **维护规则**：代码升版后同步更新本文件 §2 的版本号与 §4 的文档清单；**跨对话协作状态写 `HANDOFF_LIVE.md`，不写进本提示词**；提示词正文保持 150 行以内，新增内容优先并入已有条目，不新开章节。
5. **边界**：本文件不描述未经实测的功能与命令——凡提示词或文档中出现的命令均为项目中真实存在或已验证的做法，新增命令前请先实测。
*（内容由AI生成，仅供参考）*
