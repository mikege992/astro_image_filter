---
AIGC:
    Label: "1"
    ContentProducer: 001191440300708461136T1XGW3
    ProduceID: dfa9f150cff9920e0afa0d8038a92253_b7889848bb2811f1a1bf52540064ee0f
    ReservedCode1: O6c8Gjqpl0W9qGewWpOAMQ/ESSBLO+6Q97syjIo3zITRr/goPTA6nRXf5wIe4cdu8dvC15bPAsDZxX6tnqjuxFQ8t214MP04bCC5fjEOxr16Dm7zHIDXvk3Z2wYTQGCQ9Nq/bvA4FAKrkJXIPj+0BLspUbv4WnZyt5Dmq5DPlKqK3+Q8t2IEZngA/eg=
    ContentPropagator: 001191440300708461136T1XGW3
    PropagateID: dfa9f150cff9920e0afa0d8038a92253_b7889848bb2811f1a1bf52540064ee0f
    ReservedCode2: O6c8Gjqpl0W9qGewWpOAMQ/ESSBLO+6Q97syjIo3zITRr/goPTA6nRXf5wIe4cdu8dvC15bPAsDZxX6tnqjuxFQ8t214MP04bCC5fjEOxr16Dm7zHIDXvk3Z2wYTQGCQ9Nq/bvA4FAKrkJXIPj+0BLspUbv4WnZyt5Dmq5DPlKqK3+Q8t2IEZngA/eg=
---

# GOTCHAS.md — 踩坑与避坑库

| 项目 | 内容 |
|---|---|
| 文档版本 | v1.1（2026-09-30） |
| 对应版本 | GUI **v3.0.10** |
| 用法 | 遇到怪现象先在本表按关键词检索；每条含「现象 / 原因 / 解法」三段，可直接照做 |

格式约定：`Gxx` 为条目编号，正文中可互相引用（如"见 G07"）。

---

## 总览

| 编号 | 关键词 | 一句话 |
|---|---|---|
| G01 | 解释器、PySide6 | 默认 `python` 没有 PySide6，必须用项目真实解释器 |
| G02 | pip、GBK、编码 | GBK 控制台下 pip 安装会崩，改镜像源 |
| G03 | QSplitter、stretch | `QSplitter` 不吃 `stretch`，要用初始比例 + 拉伸因子 |
| G04 | 暗色、白底、调色板 | 只调 `setTheme()` 不改 `QPalette`，暗色下会残留白底 |
| G05 | 多进程、打包 | 打包后窗口反复自行打开＝入口缺 `freeze_support` |
| G06 | load_fail、坏帧 | 单帧失败走 `load_fail`，不要让它抛异常掀翻整批 |
| G07 | 左栏、越界、硬下限 | 左栏控件越界＝硬下限 + 剩余空间均摊，须改宽度策略 |
| G08 | QGridLayout、拉伸列 | 拉伸列会把控件顶到整行最右，改用固定标签宽 + 行尾留白 |
| G09 | 滚轮、ScrollArea | 子控件滚轮不冒泡到父滚动区，用 `WheelRelay` |
| G10 | FluentWindow、顶部导航 | `FluentWindow` 只有左侧导航，顶部导航要自建 |
| G11 | QThread、跨线程 | 工作线程不许直接碰控件，一律走信号槽 |
| G12 | geometry、看不见窗口 | 不钳制窗口几何会把窗口丢到屏幕外 |
| G13 | 配置、原子写 | 配置直写会写坏，用 `config.json.tmp` + 替换 |
| G14 | 删除、回收站 | 删除失败要原样上报，不许静默降级处理 |
| G15 | 自检、配置污染 | 自检必须用 `ASTRO_FILTER_CONFIG_DIR` 隔离，否则覆盖用户配置 |
| G16 | 内存、行带 | 全画幅常驻会爆内存，堆栈按行带只读映射 |
| G17 | 打包体积 | astropy tests / opencv ffmpeg dll / 多余 qm 可剔，运行库不能剔 |
| G18 | 版本号 | 三条版本线互相独立，不要为了"统一"乱同步 |
| G23 | spawn、模块顶层、重复弹窗 | worker 重新导入主入口，顶层副作用会被放大 N 倍 |
| G24 | 「重新分组」卡死 | 不是算法慢，是**逐帧重读 FITS 头**跑在界面线程上（7898 帧 72 s） |

---

## G01 — 默认 `python` 没有 PySide6

**现象**：运行 `python astro_filter_gui_qt.py` 立即报 `ModuleNotFoundError: No module named 'PySide6'`，但 `pip list` 里看起来装过东西。

**原因**：本机存在多个 Python。系统默认 `python` 指向的解释器环境里**没有** PySide6；项目实际使用的解释器是另一个。

**解法**：凡涉及 Qt 的命令 / 脚本，一律显式使用项目真实解释器：

```powershell
$py = "C:\Users\Administrator\AppData\Local\Python\bin\python.exe"
& $py astro_filter_gui_qt.py
& $py -m py_compile astro_filter_gui_qt.py
```

排查手段：`& $py -c "import PySide6, sys; print(PySide6.__version__, sys.executable)"`。

---

## G02 — GBK 控制台下 pip 安装崩溃

**现象**：在 GBK 默认代码页的控制台里执行 `pip install -r requirements.txt`，安装过程崩溃或抛编码相关错误（进度条 / 中文提示刷屏时尤其容易触发）。

**原因**：控制台编码与 pip 输出编码不一致，长输出流在 GBK 下被截断 / 解码失败。

**解法**（按优先级）：

```powershell
# ① 改用国内镜像源安装（同时显著提速）
& $py -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# ② 或临时切 UTF-8 代码页
chcp 65001
$env:PYTHONIOENCODING = "utf-8"
& $py -m pip install -r requirements.txt
```

---

## G03 — `QSplitter` 不吃 `stretch`

**现象**：给 `QSplitter` 内的子控件设 `setStretchFactor` 或往子布局里加 `stretch`，窗口变大时左右两栏宽度却纹丝不动。

**原因**：`QSplitter` 的分栏宽度由**初始尺寸 / 比例**与手柄拖动决定，不按子布局的 `stretch` 分配。

**解法**：用「初始比例 + 拉伸因子」组合：

```python
splitter = QSplitter(Qt.Horizontal)
splitter.addWidget(left_panel)
splitter.addWidget(right_panel)
splitter.setSizes([360, 930])          # 初始比例（v3.0.4 采用值）
splitter.setStretchFactor(0, 0)         # 左栏不跟着长
splitter.setStretchFactor(1, 1)         # 新增宽度全给右栏
```

要求：比例驱动，**不要**硬编码像素卡死宽度，手柄必须保持可拖动。

---

## G04 — 暗色主题下「白底残留」

**现象**：切到暗色后，参数区（`ScrollArea` 内容区）底色仍是浅色 `#f0f0f0` / `#ffffff`，滚动条槽、分栏手柄、右键菜单也泛白。

**原因**：这些部件是按 `QPalette` 取色的，而 qfluentwidgets 的 `setTheme()` **不会**改 Qt 调色板，只改自身组件样式。

**解法**（v3.0.1 的完整做法）：

1. 参数区 `ScrollArea` 及其 `viewport`、内容承载件的背景改为**随主题自适应**（统一走 `qt_ui_kit` 的 `make_scroll_theme_aware`，不要自己写判断）。
2. 应用级 `QPalette` 跟随主题切换：暗色换暗色调色板、浅色还原系统标准调色板。
3. 分栏手柄显式配色。
4. 页面内的硬编码颜色（如强调色 `#6ea8ff`、预览提示色 `#7d9cc9`）改为按主题取色——新增控件时**禁止**再写死颜色。

---

## G05 — 打包后窗口反复自行打开

**现象**：PyInstaller 打出的 exe 一运行就不断弹出新窗口，任务管理器里进程越来越多。

**原因**：引擎用 `ProcessPoolExecutor` 多进程；Windows 上子进程会重新执行主模块，若无 `freeze_support()`，每个子进程都会再跑一遍 GUI 启动逻辑。

**解法**：打包**必须自建入口文件**，且 `freeze_support()` 要在最前、必须在 `if __name__ == "__main__":` 保护块内（写法见 `DEV_GUIDE.md` §5.2）。源码直接运行不受影响，所以这个坑只在打包后暴露——**打包后必须实际启动验证一次**。

---

## G06 — 单帧读取失败要「记而不炸」

**现象**：一批帧里混入一个坏文件（损坏 / 截断 / 非图像），整批识别中断，前面跑完的结果也拿不到。

**原因**：异常没有被收敛到单帧级别。

**解法**：坏帧一律走 `load_fail` 路径——该帧标记为失败、记录中文原因、继续处理后续帧，**不要**向上抛异常。改动识别流程时必须保持这条收敛：任何单帧级错误都不得升级为批级中断。

---

## G07 — 左栏控件越界 / 被裁切（v2.9.2 与 v3.0.5 同源问题）

**现象**：左栏被拖窄后控件被裁切、出现横向滚动条、按钮被顶破左栏；或（Tk 版）左栏参数区整片空白。

**原因**（两种表现、同一本质）：

- Tk 版：左栏是可滚动容器，画布未映射时宽度读数为 1，把内层 frame 宽度回写成 1 后画布再变宽也不会触发内层重排，参数区永久停在 1px。
- Qt 版：控件写了 `setMinimumWidth(180~300)` 硬下限，左栏被拖窄时硬下限顶破容器；再叠加 `QGridLayout` 把剩余空间均摊给控件，导致行尾越界。

**解法**：

1. **删掉所有硬下限**（v3.0.5 已删除全部 `setMinimumWidth(180~300)`）。
2. 建立统一左栏宽度策略：首建 / 分栏拖动 / 窗口缩放时按「左栏宽度与滚动视口宽的较小值」重新推算控件宽度，控件的 `setMaximumWidth` 跟随；左栏最小宽度也按字体推算。
3. Tk 版口径：由画布 `<Configure>` 主动把内层撑到画布宽，**禁止**把 1px 回写。
4. 回归口径：遍历左栏全部子控件断言右边界 ≤ 可用宽度，至少在「最窄」与「拉宽」两种几何下各测一遍（v3.0.5：81 个控件越界 0）。

---

## G08 — `QGridLayout` 拉伸列把控件顶到最右

**现象**：参数行里标签靠左、控件却被推到整行最右边，中间一大段空白；不同行标签起始位置也不齐。

**原因**：`QGridLayout` 默认把多余空间分给可拉伸列，控件被拽到列末端。

**解法**：参数行统一采用「**标签左对齐固定宽 + 控件紧随其后 + 行尾留白**」：

```python
row.addWidget(label)                 # label 设固定宽（按该组最长标签的字体宽度统一推算）
row.addWidget(ctrl)                  # 控件按内容定宽
row.addStretch(1)                    # 行尾留白 —— 必须有，否则标签会被挤离对齐线
```

要点：标签列宽要在整组行之间**统一推算**（保证各行标签对齐），而不是每行各自算。

---

## G09 — 子控件上的滚轮没反应

**现象**：鼠标悬停在下拉框 / 按钮 / 标签上时滚轮无效，只有把鼠标移到滚动条或空白处才能滚动参数区。

**原因**：Qt 中子控件消费掉滚轮事件后不再向父 `ScrollArea` 冒泡（Tk 版 `MouseWheel` 同样不冒泡，靠逐个后代绑定容易漏）。

**解法**：用 `WheelRelay`（装在 `qt_ui_kit`）——给需要转发的子控件安装事件过滤器，把滚轮事件转交参数区滚动条。新增交互控件时记得一并挂上（`install_wheel_relay`），否则又会出现"这块区域滚不动"。

---

## G10 — `FluentWindow` 没有顶部导航

**现象**：想做成顶部横向导航（对齐 Tkinter 版观感），但 `FluentWindow` 只有左侧导航栏。

**原因**：qfluentwidgets 社区版只提供 `FluentWindow`（自带 `NavigationInterface` 在左侧），没有 `TopFluentWindow`。

**解法**（v3.0.1 做法）：

1. `navigationInterface.hide()`。
2. 从 `widgetLayout` 里取出 `stackedWidget`，套进 `QVBoxLayout`：`[顶部 SegmentedWidget, stackedWidget（stretch=1）]`，再 `addLayout` 回 `widgetLayout`。
3. `resizeEvent` 里 `titleBar.move(0, 0)` 并 `resize(宽, 高)`——默认 `move(46, 0)` 是给左栏留位的。
4. 原挂在 `navigationInterface` 底部的主题切换按钮**必须改挂到顶部导航栏**，否则会随左栏一起隐藏。

---

## G11 — 工作线程直接改控件

**现象**：任务运行中偶发崩溃 / 界面卡死 / 表格出现半截数据。

**原因**：Qt 控件只能在主线程操作；识别与单帧预览跑在 `QThread` 里，若直接 `setText` / 加行就会出问题。

**解法**：一律「工作线程算 + 信号回主线程刷」：任务对象发信号（行回填 / 进度 / 完成 / 异常），主线程的槽函数负责更新控件。禁止在任务线程内直接触碰任何 widget，也禁止在主线程里同步等待任务（会假死，进度条不刷新）。

---

## G12 — 窗口几何未钳制，启动后"看不见窗口"

**现象**：上次把窗口拖到副屏并最大化，这次启动窗口完全看不见（或超出屏幕）。

**原因**：配置里存的 `geometry` 直接套用，未按屏幕可用区校正。

**解法**：套用前按 `QScreen.availableGeometry()` 钳制尺寸与位置（v3.0.0 修复 5a）。另注意 v3.0.3 起：最大化时 `geometry_str()` 要取 `normalGeometry()`，否则会把最大化尺寸当成"普通窗口尺寸"写回配置，导致"还原窗口"还原不出用户原来的大小。

---

## G13 — 配置文件写坏

**现象**：程序异常退出后 `config.json` 变成空文件或半截 JSON，下次启动配置全丢。

**原因**：直接对目标文件写，写入中途失败即损坏。

**解法**：原子写——先写同目录 `config.json.tmp`，成功后替换正式文件；读取时任何解析失败 / 非法项都**逐项回退默认值**，绝不因配置问题阻止启动。配置文件键名与取值口径只增不改（旧版配置必须能直接用）。

---

## G14 — 删除失败被"顺手兜底"

**现象**：点删除后图片没进回收站、也没提示，用户以为删了。

**原因**：为"保证成功"写了静默降级（直接删除 / 静默 `chmod`）。

**解法**：删除只走**系统回收站 / 废纸篓**（可还原）；只读属性、所在位置无回收站（U 盘 / 网络 / 光盘）、文件被占用等失败原因**原样上屏**。绝不做静默永久删除，严禁静默改权限。macOS / Linux 需 `send2trash`，缺失时明确提示安装命令。

---

## G15 — 自检脚本污染用户配置

**现象**：跑完自检后用户界面参数全变了。

**原因**：自检启动的是真实 `MainWindow`，默认会读写真实配置目录。

**解法**：自检**必须**隔离配置：

```powershell
$env:QT_QPA_PLATFORM         = "offscreen"
$env:ASTRO_FILTER_CONFIG_DIR = "$env:TEMP\aif_selftest_xxx"
```

两个变量缺一不可：前者避免弹窗，后者避免写用户配置。用完整命令见 `DEV_GUIDE.md` §3.2。

---

## G16 — 堆栈内存爆掉

**现象**：帧数一多（几百帧）内存飙到几十 GB 甚至 OOM。

**原因**：把全画幅像素读进内存常驻（2160p 彩色约 99.5MB/帧 × 707 帧 ≈ 70GB）。

**解法**：堆栈阶段**按行带**处理，帧像素始终留在源文件里，用 `np.memmap(mode='r')` 只读映射按带取像素（引擎 v1.5 起的口径）；`mem_budget_mb` 控制行带高度。改堆栈流程时不得退回"整帧读入"的写法。

---

## G17 — 打包体积无谓膨胀

**现象**：exe 包体积远超预期。

**原因**：默认把测试数据、多媒体动态库、全语言翻译都打进去了。

**可剔除**（历史做法）：astropy 的 tests / 测试数据；opencv 自带的 ffmpeg 相关 dll；`PySide6\translations` 下用不到的 `.qm`。

**不可剔除**：运行必需的依赖库、Qt 平台插件、`_internal` 目录本身。剔除后**必须启动一次 exe 验证**（见 `DEV_GUIDE.md` §5.3），并发说明告知用户"解压后整个文件夹一起用"。

---

## G18 — 版本号乱同步

**现象**：改了界面却顺手把引擎版本号也加了，或改了引擎却没升版本号。

**原因**：项目有**三条独立版本线**：GUI（`astro_filter_gui_qt.py` / `stack_page_qt.py`，当前 v3.0.10）、识别引擎 `astro_image_filter.py`、堆栈引擎 `astro_stack.py`（当前 v1.19.1）。

**约定**：

| 场景 | 正确做法 |
|---|---|
| 只改界面 | 只升 GUI 版本号；引擎文件**一行不改**，版本号也不动（v3.0.4 / v3.0.5 即"本文件仅同步版本标识"） |
| 改了引擎 | 升引擎自己的版本号，并在引擎文件头补修订记录；GUI 是否升版按是否伴随界面改动决定 |
| 任何改动 | 必须递增版本号 + 补文件头修订记录，不得原地改而不升版 |

---

## G19 — 分发包放在深目录下启动报「Unhandled exception in script」

**现象**：`dist` 里跑得好好的 onedir 包，整个目录复制到项目工作区（深路径）之后，双击 exe 弹出
「Unhandled exception in script」，退出码 1；同一个包放到短路径下又完全正常。

**原因**：Windows 对**单个文件的完整路径**有 260 字符上限（MAX_PATH）。onedir 包的
`_internal` 里有很深的目录（如 `numpy-*.dist-info/licenses/...`、`astropy/timeseries/...`），
一旦外层路径本身就长，内部文件全长会超限：

| 位置 | `_internal` 内最长文件全长 |
|---|---|
| 构建目录 `%TEMP%\aif_build_v308\dist\...` | 175 字符 ✅ |
| 项目工作区 `…\output\astro_image_filter\AstroImageFilter_v3.0.8_win64_exe\...` | **292 字符** ❌ |

超限时**复制 / 解压会静默丢文件**（不报错），得到的包是不完整的，启动时才炸。
注意：本项目工作区路径本身就有 153 字符，**任何**完整分发包都放不下——这不是打包失败。

**解法**：

| 场景 | 做法 |
|---|---|
| 落盘交付物 | 只把 **zip** 放到工作区，不要在深路径下展开 onedir 目录 |
| 本地验证 | 解压到短路径再跑（如 `C:\aif_test`、`D:\AstroImageFilter`），验证完删掉 |
| 瘦身时可顺手删 | `*.dist-info/licenses/`（纯许可证文本，约 200KB）、`astropy/**/tests`、`PySide6/translations` 非中文 qm、`cv2/opencv_videoio_ffmpeg*.dll`（30MB，本程序无视频读写） |
| 面向用户 | 使用说明里写清"解压路径尽量短"，并把该报错写进常见问题 |
| 删不动的 | `numpy.libs/libscipy_openblas64_*.dll` 文件名自带 64 位哈希，长度不可控，**不能删**（numpy 必需） |

---

## G20 — `sed -i` 改 `启动_GUI.bat` 版本号会把 CRLF 行尾吃成 LF

**现象**：`sed -i 's/3\.0\.28/3.0.29/g' 启动_GUI.bat` 看起来成功了（7 处全部替换、
替换前后字符串等长），但文件体积从 **3996 B 变成 3872 B**——正好少了 124 字节，
等于文件的行数。bat 在 Windows 下虽然多数情况仍能跑，但行尾契约已被破坏，
后续 diff / 打包 / 校验全部对不上。

**原因**：`sed -i` 按「行」重写文件时会输出 LF 结尾的文本，原文件的 CRLF 里的
`\r` 被当成行内容的一部分丢掉。这是 sed 在 MSYS/Git-Bash 下的通用行为，与替换
内容无关——**等长替换 ≠ 等长文件**。

**解法**（本项目 R1 版本同步规定）：

1. **不要用 sed 改 bat**。改用 Python 字节级读写，替换后再核对字节数：

   ```python
   p = '启动_GUI.bat'
   d = open(p, 'rb').read()
   assert d.count(b'3.0.28') == 7          # 7 处，等长替换后应仍是 3996 B
   d = d.replace(b'3.0.28', b'3.0.29')
   open(p, 'wb').write(d)
   ```

2. 若已用 sed 改坏，用下面一行把行尾归一化回 CRLF（同时验证行数）：

   ```python
   d = open(p, 'rb').read()
   d = d.replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')
   open(p, 'wb').write(d)                  # 应得到 3996 B、124 个 CRLF、0 个孤立 LF
   ```

3. **每次版本同步后必须核对 `3996 B`**——这是本项目 bat 的固定体积，
   体积一变就说明编码或行尾被动过。

**同类风险**：任何 GBK / CRLF 的 Windows 文本文件（`启动_命令行识别.bat`、
`启动_GUI.command`）都不该走 sed 原地替换。

---

## G21 — 截图验证的四个陷阱：grab 子控件丢底色 / 半透明顶层窗口 grab 全白 / grabWindow(0) 依赖前台 / 子对话框残影

**症状**：写截图脚本复核界面时，得到几张「看不出问题」的图——
`detail.grab()` 裁出来的特写整体发白、`MaskDialogBase.grab()` 得到的整张全白、
`grabWindow(0)` 抓到的整屏是别人的窗口、合成图里卡片下方多出一条重影。

**原因**：
1. `widget.grab()` 只画这个控件自己的 `paintEvent`，**不含父级链上的背景**。
   `ProjectDetailView` 自身没有底色（页面底色来自主窗口），所以单独 grab 它
   会得到透明底 → 存 PNG 后看着是白的，而卡片内原本是深色的一并失真。
2. `MaskDialogBase` 是 `Qt.FramelessWindowHint + WA_TranslucentBackground` 的
   顶层窗口，`grab()` 抓不到它的合成结果（遮罩与卡片都画不出来），只有全透明。
   同理 `widget.grab()` 抓 `dlg.widget` 也拿不到遮罩。
3. `app.primaryScreen().grabWindow(0)` 抓的是**屏幕像素**，谁在最前台就抓谁。
   自动化 / 非交互会话下主窗口往往不在前台（编辑器、IDE 会盖住它），
   抓到的就是别人的窗口——**不可复现**，不能作为交付图。
4. `win.grab()` 会**连带渲染作为子窗口的对话框**（`NewProjectDialog` 的 parent 是
   `lib`，仍在 `win` 的 widget 树里）。它的真实位置由 `MaskDialogBase.setGeometry(0,0,
   parent.w,parent.h)` 决定（全局 0,0 起算），与「在截图里居中贴回」的位置差了几十像素，
   于是卡片下沿多出一条已压暗的重影。

**正确做法**：
```python
# ① 特写：从**主窗口**截图里裁剪，保留页面底色
shot = win.grab()
p = card.mapTo(win, card.rect().topLeft())
shot.copy(p.x()-8, p.y()-8, card.width()+16, card.height()+16).save("card.png")

# ② 悬浮卡片：不要用 grabWindow(0)，改成**确定性合成**——
#    先抓背景（必须在弹出对话框之前！），按遮罩色压暗，再把卡片居中贴回
base = win.grab().toImage().convertToFormat(QImage.Format_ARGB32)   # ← 弹出前抓
p0 = QPainter(base); p0.fillRect(base.rect(), QColor(0, 0, 0, 153)); p0.end()  # 0.6*255
dlg = NewProjectDialog(lib)
QTimer.singleShot(500, shoot)   # > showEvent 的 200ms 淡入，否则抓到半透明帧
dlg.exec()
# shoot() 里：
eff = dlg.widget.graphicsEffect()
if eff is not None: eff.setEnabled(False)      # 带阴影效果 grab() 会二次绘制
card = dlg.widget.grab().toImage().convertToFormat(QImage.Format_ARGB32)
if eff is not None: eff.setEnabled(True)
p1 = QPainter(card)
p1.setCompositionMode(QPainter.CompositionMode_DestinationOver)
p1.fillRect(card.rect(), QColor(43, 43, 43))   # PANEL_BG #2b2b2b
p1.end()
x, y = (base.width()-card.width())//2, (base.height()-card.height())//2
p2 = QPainter(base); p2.drawImage(x, y, card); p2.end()
QPixmap.fromImage(base).save("dialog.png")
```
合成结果与「遮罩压暗 + 卡片居中」的实际观感逐像素一致，且**可复现**。
`grabWindow(0)` 只留作人工确认「遮罩有没有真的盖住窗口」的一次性探针（`_shot_dialog.py`）。

**另外两条**：
- 真机 GUI 脚本跑完必须显式 `os._exit(0)`——`win.close()` 之后进程常因残留的 Qt
  资源不退出，被外层 `timeout` 杀掉，看起来像「脚本卡死」。退出时那句
  `QThreadStorage: entry N destroyed before end of thread` 是无害的收尾噪声。
- GUI 会话需要真实桌面，沙箱里会 SIGTERM，得用 `dangerouslyDisableSandbox`；
  Windows 上要用**带 PySide6 的解释器**（`…\Python\pythoncore-3.14-64\python.exe`），
  托管 python 3.13.12 里没装 PySide6。

---

## G22 — Python 文本模式「读 + 写」会把 CRLF 悄悄吃成 LF

**现象**：批量改版本号时用了一段看起来最稳妥的 Python：

```python
s = open(p, encoding='utf-8').read()          # ← 读
open(p, 'w', encoding='utf-8', newline='').write(s.replace(old, new))   # ← 写
```

替换本身完全正确（等长、7 处全中、字符串断言通过），但事后核对体积才发现
`astro_filter_gui_qt.py` 从 **164 522 B 掉到 161 681 B**、`stack_page_qt.py`
从 **117 111 B 掉到 114 925 B**——正好各少了「行数」那么多字节。
**行尾从 CRLF 变成了 LF**，而 Python 语法、运行、自检全部照常通过，只有
字节级校验和 `diff` 会露馅。

**原因**：三件事叠在一起——

1. `open(p, encoding='utf-8')` 的 `newline=None`（默认）是**通用换行**：
   读进来时 `\r\n` 已被翻译成 `\n`，`\r` 在内存里**根本不存在**；
2. 写的时候 `newline=''` 表示「不做任何翻译」，于是 `\n` 原样落盘；
3. 一读一写 ⇒ 原文件的 CRLF 全部丢失。

反过来，**写的时候不指定 `newline`**（即 `newline=None`）反而安全：文本写入会把
`\n` 翻译成 `os.linesep`，Windows 下正好还原成 `\r\n`。所以两个实验脚本
（`open(p,'w').write(...)`）没造成破坏，而显式写了 `newline=''` 的那次造成了破坏。
—— 「更精确地控制」反而更危险，因为读的一侧没做对称处理。

**正确做法**：

1. **改字节的东西一律走二进制**，连编码问题也一并绕开：
   ```python
   d = open(p, 'rb').read()
   assert d.count(old_b) == n
   d = d.replace(old_b, new_b)
   open(p, 'wb').write(d)          # 读什么写什么，行尾形状原样保留
   ```
2. 必须走文本时，读和写要**对称**：要么都不指定 `newline`，要么读用
   `newline=''`（保留原始 `\r\n`）+ 写也用 `newline=''`。
3. **每次版本同步后核对体积**（与 G20 的 `3996 B` 同理）。本项目几个文件的
   「行数 ≈ 字节差」可以直接当指纹用，例如：
   ```python
   d = open(p,'rb').read()
   crlf = d.count(b'\r\n'); print(len(d), crlf, d.count(b'\n') - crlf)
   ```
   `astro_filter_gui_qt.py` / `stack_page_qt.py` 是 **CRLF**，
   `project_model.py` / 大多数 `_selftest_*.py` 是 **LF**，`启动_GUI.bat` 是
   **GBK + CRLF（恒 3996 B）**——本项目行尾本来就不统一，不能靠猜，量一下最省事。
4. 用编辑工具（Edit / Write）改文件是**安全**的：它保原行尾，已验证
   `project_lib_qt.py` 经过几十次编辑仍是 2978 个 CRLF、0 个孤立 LF。

**教训**：这类「不改变语义、只改变字节」的破坏最阴——编译通过、自检全绿、
窗口照常打开，只有等到打包 / 发版 / 比对体积时才炸。**凡是脚本批量改文件，
改完必须量一次字节数与行尾数。**

---

## G23 — 多进程 worker 把主入口重新导入，模块顶层的「副作用」会被放大 N 倍

**现象**（v3.1.59 用户原话：「小提示框 为什么会自动弹出来？还卡死了」）：程序启动后屏幕正中
出现一个 360×116 的深色小框，点不动、也不消失；堆过一次栈之后桌面干脆攒出一排这样的框，
盖在最前面，主界面点哪儿都没反应。

**原因**：`astro_filter_gui_qt.py` 模块顶层有一句 `app_splash.start(...)`（为了在导入
PySide6 / qfluentwidgets 那 1.5 秒之前先把窗口摆出来）。而堆栈用的 worker 是 `spawn`
启动的——`spawn` 的子进程会**把主入口模块重新导入一遍**（那时 `__name__` 是
`"__mp_main__"`）。于是每个 worker 都执行了那句 `start()`，各开一个窗；而子进程只走到
模块顶层、进不了 `if __name__ == "__main__":` 分支，也就永远没人调 `stop()`。
这些窗没有消息循环、又是 `WS_EX_TOPMOST`，所以「盖在最前面 + 点了没反应」。
实测一台机器上同时挂了 **11 个**。

**解法**（两道闸门，缺一不可）：

1. 入口脚本顶层判 `__name__ == "__main__"` 再 `start()`；
2. `app_splash.start()` 里再查一次 `multiprocessing.parent_process() is not None` →
   直接返回 `False`（先用 `"multiprocessing" in sys.modules` 短路，父进程正常启动时
   不会为了这条检查多付 import 成本）。

**推广**：凡是写在**模块顶层**的副作用（弹窗、写文件、开线程、申请大内存、改环境变量），
都要问一句「worker 重新导入这个模块时也会执行一次吗」。这和 G05（打包后窗口反复打开）
是同一类问题的两个面孔。

---

## G24 — 「重新分组」卡死：不是算法慢，是逐帧重读帧头

**现象**：帧多的项目点「重新分组」，界面整段无响应（用户 2026-10-18 报「程序会卡住」）。

**实测**（NGC 1499 马赛克，7898 帧，J: 盘）：

| 环节 | 耗时 |
|---|---|
| 逐帧 `read_fits_cards()`（冷读，单帧 ~10 ms） | **72.5 s** |
| 坐标已在手时 `group_frames()` 聚簇 7898 帧 | **0.04 s** |

**原因**：`split_sessions_by_pointing()` 对每一帧调 `frame_pointing()`（开文件读头）拿坐标，
而帧记录里当时**只存了路径**；同一批帧还要再读一次头拿画幅（`_size_filter_key`），
于是每帧开两遍文件，而且整个过程同步跑在界面线程上。

**解法**（v3.1.61，三条一起上，缺一条都还会慢）：

1. `scan_frames()` 扫描时把 `ra/dec/fov_x/fov_y` + `naxis1/naxis2` 写进帧记录 —— 头本来就已读完，
   零额外开销，且随项目存档；
2. `frame_pointing()` / `_size_filter_key()` 各加进程内记忆，且**共用同一次读盘**
   （`frames.remember_size()` / `cached_size()`）。记忆只按路径做键、不查 mtime；
   换素材时由 `_on_scan_done()` 调 `clear_pointing_cache()` + `clear_size_cache()`；
3. 「重新分组」挪进 `_ResplitWorker(QThread)`，按钮立刻返回 + 进度条报「已处理 N 帧」。

**判据**：循环里拿坐标只许用 `pm.pointing_of_frame(f)`，拿前两级键只许用
`pm.group_key_of_frame(f)` —— 直接调 `frame_pointing(path)` / `_size_filter_key(path)`
就是重新把卡死引回来。护栏：`_selftest_3058_groupedit.py` E 段。

---

## G25 — 打包版「启动卡不出现」或「版本号 / 本版更新空白」

**症状**：源码跑有启动卡；打成 exe 后直接干等 1.5 秒进主界面，或者卡出来了但只有产品名，
版本号与更新条目是空的。

**两个独立原因，各修一处**：

1. **启动卡整段不执行**。`astro_filter_gui_qt.py` 顶层的 `app_splash.start()` 挂在
   `_IS_MAIN = __name__ == "__main__"` 下面；打包入口 `frozen_entry.py` 是
   `import astro_filter_gui_qt`，那时 `__name__` 是 `"astro_filter_gui_qt"` → 不走。
   → 入口自己先 `app_splash.start()` 再 import 界面（顺序不能反，否则抢不到那 1.5 秒）。
2. **读不到版本文件**。`app_splash._read_text()` 用 `__file__` 所在目录拼
   `astro_gui/version.py` / `whatsnew.py`。frozen 下 `__file__` 在 `_MEIPASS`
   （onedir 即 `_internal`），里面没有这两份源码 → 退回空值。
   → 打包加 `--add-data "astro_gui/version.py;astro_gui"`（`whatsnew.py` 同）。

**判据**（不用看像素）：打包后 `EnumWindows` 找标题**恰好**为 `AstroImageFilter` 的窗口
（主窗标题带版本号，两者好区分）→ 点右下「开始使用」应消失 → 关主窗，进程退出码 0。
⚠️ 主窗还没建好时枚举到的那个同名窗口可能不是主窗，先等 12～14 秒再发 `WM_CLOSE`。

---

## 附：已确认「无用可排除」的依赖

Qt 版不再需要（Tkinter 版遗留）：`tkinter`、`matplotlib`、`scipy`。

引擎的设计约束明确「不引入 scipy / scikit-image」，算法全部由 `numpy` / `cv2` 实现——**不要**为了图省事引入新的大依赖，否则打包体积与兼容性都会受影响。
*（内容由AI生成，仅供参考）*
