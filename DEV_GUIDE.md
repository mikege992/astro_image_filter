---
AIGC:
    Label: "1"
    ContentProducer: 001191440300708461136T1XGW3
    ProduceID: dfa9f150cff9920e0afa0d8038a92253_b63b7442bb2811f1a1bf52540064ee0f
    ReservedCode1: u5MVBdp8W9cSPUA3+5ls4Fo3lI5/+dyYKSlCZjRwPdMB4cSf7AYht6mZE/GvCMFdS+TyaIwtJcKFB6Zr7SuEd9t0FT35SC96kDQqaU4eGWt2IOnWjCRgNkoLZeG39OxdkF6qHDgVwLs1H58S9vukh43I/90zwu0hc9bemKdqsCa9sJabBZVXehNL9+E=
    ContentPropagator: 001191440300708461136T1XGW3
    PropagateID: dfa9f150cff9920e0afa0d8038a92253_b63b7442bb2811f1a1bf52540064ee0f
    ReservedCode2: u5MVBdp8W9cSPUA3+5ls4Fo3lI5/+dyYKSlCZjRwPdMB4cSf7AYht6mZE/GvCMFdS+TyaIwtJcKFB6Zr7SuEd9t0FT35SC96kDQqaU4eGWt2IOnWjCRgNkoLZeG39OxdkF6qHDgVwLs1H58S9vukh43I/90zwu0hc9bemKdqsCa9sJabBZVXehNL9+E=
---

# DEV_GUIDE.md — 开发、运行、打包与验证指南

| 项目 | 内容 |
|---|---|
| 文档版本 | v1.1（2026-09-30） |
| 对应产品版本 | GUI **v3.0.10** ／ 识别引擎 v2.10.2 ／ 堆栈引擎 v1.19.1 |
| 项目根目录（`<ROOT>`） | `H:\astro_image_filter` |
| 适用对象 | 接手开发者 / AI Agent |

---

## 1. 环境要求

### 1.1 实测基线（当前开发机）

| 项 | 值 |
|---|---|
| 操作系统 | Windows 10（Build 19045） |
| Python | 3.14.6 |
| **真实解释器路径** | `C:\Users\Administrator\AppData\Local\Python\bin\python.exe` |
| PySide6 | 6.11.2 |
| PySide6-Fluent-Widgets | 1.11.3 |
| PyInstaller（打包用） | 6.22.3 |

> ⚠️ **解释器红线**：本机系统默认 `python` **没有 PySide6**，执行任何 Qt 相关脚本会立刻 `ModuleNotFoundError: No module named 'PySide6'`。凡涉及 Qt 界面，一律显式使用上面的真实解释器路径。

### 1.2 依赖清单（`requirements.txt` 原文口径）

| 分类 | 包 | 版本约束 | 用途 |
|---|---|---|---|
| 运行时 | `numpy` | >= 1.21 | 数组与数值计算 |
| 运行时 | `opencv-python` | >= 4.5 | 图像处理（星点 / 轨迹检测） |
| 运行时 | `astropy` | >= 5.0 | FITS 读写 |
| 运行时 | `rawpy` | >= 0.17 | 相机 RAW 解码（CR2/NEF/ARW/DNG 等） |
| 运行时 | `pillow` | >= 9.0 | 通用图像解码与 PNG 预览 |
| **Qt 界面** | `PySide6` | >= 6.6 | Qt6 绑定 |
| **Qt 界面** | `PySide6-Fluent-Widgets` | >= 1.5 | WinUI(Fluent) 组件库 |
| **Qt 界面** | `send2trash` | >= 1.8 | 跨平台回收站删除 |

> 注：`requirements.txt` 文件头声明 Python 3.9+，实际开发基线为 3.14.6。

### 1.3 安装

```powershell
cd <ROOT>
$py = "C:\Users\Administrator\AppData\Local\Python\bin\python.exe"
& $py -m pip install -U pip
& $py -m pip install -r requirements.txt

# GBK 控制台下出现编码报错 / 安装崩溃时，改用镜像：
& $py -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
```

---

## 2. 启动方式

| 方式 | 命令 | 说明 |
|---|---|---|
| 一键启动（推荐） | 双击 `启动_GUI.bat` | 依赖自检 → 缺则自动安装 → 启动 Qt 界面；文件内声明版本 v3.0.10 |
| 直接启动 Qt 界面 | `& $py astro_filter_gui_qt.py` | 跳过依赖自检 |
| 旧 Tkinter 版 | `& $py astro_filter_gui.py` | 仅保留并存，新功能不加在这里 |
| 命令行批量识别 | 双击 `启动_命令行识别.bat` | 不启界面，直接批量识别 |
| macOS（Tk 版口径） | 双击 `启动_GUI.command` | **仍指向 Tk 版**，见 §7 |

启动后主窗口默认**最大化**（v3.0.3 起），顶部为「筛选识别 / 对齐堆栈」两个页面。

### 2.1 界面自检入口（`astro_filter_gui_qt.py --selftest`）

| 参数 | 取值 / 含义 |
|---|---|
| `--selftest <mode>` | `shots`（默认，截图）/ `filter`（筛选页自检）/ `stack`（堆栈页自检） |
| `--shot <path>` | 指定单张截图输出路径 |
| `--png-only` | 只写 1 张 PNG（控体积） |
| `--input <dir>` | 自检用输入目录 |
| `--limit <N>` | 自检处理帧数上限 |
| `--json <path>` | 自检结果写 JSON |
| `--out-dir <dir>` | 截图输出目录 |

不带任何参数时按正常使用启动。**自检时必须设置 `ASTRO_FILTER_CONFIG_DIR` 指向临时目录**，否则会覆盖用户真实配置。

---

## 3. 最小验证（每次改完代码必做）

### 3.1 语法编译（秒级）

```powershell
cd <ROOT>
$py = "C:\Users\Administrator\AppData\Local\Python\bin\python.exe"
& $py -m py_compile astro_filter_gui_qt.py stack_page_qt.py qt_ui_kit.py
if ($LASTEXITCODE -eq 0) { "py_compile OK" } else { "py_compile FAILED" }
```

### 3.2 离屏界面自检（隔离配置，不弹窗、不污染用户配置）

```powershell
cd <ROOT>
$py  = "C:\Users\Administrator\AppData\Local\Python\bin\python.exe"
$tmp = Join-Path $env:TEMP ("aif_selftest_" + (Get-Date -Format yyyyMMdd_HHmmss))
New-Item -ItemType Directory -Force -Path $tmp | Out-Null

$env:QT_QPA_PLATFORM          = "offscreen"
$env:ASTRO_FILTER_CONFIG_DIR  = $tmp

& $py astro_filter_gui_qt.py --selftest shots --out-dir "$tmp\shots" --json "$tmp\selftest.json"

Remove-Item Env:QT_QPA_PLATFORM
Remove-Item Env:ASTRO_FILTER_CONFIG_DIR
```

判定：进程退出码 0、无 Traceback、`$tmp\selftest.json` 生成。

### 3.3 布局回归（左栏控件越界检查）

历史做法（v3.0.5）：用离屏脚本以 `MainWindow` 起真实界面，等页面可见后用 `QTimer` 复位尺寸，遍历左栏所有子控件，断言**每个控件右边界 ≤ 左栏可用宽度**；两种几何各测一遍——分栏拖到最窄（左栏 388px）与拉宽（左栏 620px）。

v3.0.5 验证结果（留档）：36 项断言 ALL PASS；左栏 81 个控件越界 0；关键几何：左栏 388×667、滚动视口 388、承载件 388×1141、可用宽 332、标签宽 112。

> 该验证脚本属会话中间产物，不在项目内；重做时按上面口径自己写一份即可，无需依赖历史脚本。

### 3.4 引擎自检（确认引擎未受影响）

```powershell
cd <ROOT>
$py = "C:\Users\Administrator\AppData\Local\Python\bin\python.exe"
# 建议先备份两份引擎文件，改动前后比对哈希 / 内容完全一致
Get-FileHash astro_image_filter.py, astro_stack.py -Algorithm SHA256 | Format-Table -AutoSize
```

---

## 4. 目录位置速查

### 4.1 配置与日志

| 内容 | 位置 |
|---|---|
| 配置文件 | `%APPDATA%\AstroImageFilter\config.json` |
| 配置备份临时文件 | `%APPDATA%\AstroImageFilter\config.json.tmp`（原子写中间态，正常瞬时消失） |
| 错误日志 | `%APPDATA%\AstroImageFilter\error.log`（配置写入失败、启动异常） |
| 配置覆盖（自检用） | 环境变量 `ASTRO_FILTER_CONFIG_DIR`，指向任意目录即生效 |
| macOS 配置目录 | `~/Library/Application Support/AstroImageFilter/` |
| 项目内运行期错误留档 | `<ROOT>\gui_error.log`（历史运行错误记录，只读参考） |

### 4.2 用户数据目录（引擎产出，不在项目内）

| 内容 | 位置 |
|---|---|
| 成品 FITS / PNG | 输出目录（默认与源帧同级的输出目录；可在界面自定义） |
| 对齐报告 CSV | 过程文件目录 |
| 过程文件 / 星点缓存 | 源帧文件夹下 `process_files\`（可在界面改；勾选"结束后清理"则本次文件被删） |

---

## 5. Windows exe 打包（PyInstaller onedir）

### 5.1 关键结论（先看这里）

| 要点 | 值 |
|---|---|
| 打包形式 | **onedir**（目录式，`_internal` 与 exe 同级，缺一不可） |
| 窗口模式 | `--windowed`（无控制台窗口） |
| 入口文件 | **必须自建**：先 `multiprocessing.freeze_support()`，再转调界面 `main()` |
| 为什么必须 freeze_support | 引擎用 `ProcessPoolExecutor` 多进程；缺它会在打包后无限重开窗口（见 `GOTCHAS.md` G05） |
| 历史产物 | v3.0.4（109 MB）、v3.0.8（104.9 MB）、v3.1.53（105.8 MB）、**v3.1.65（`AstroImageFilter_v3.1.65_win64_exe.zip`，105.9 MB，解压 252.8 MB，当前）** |
| onefile 补充（v3.1.53 新增） | 另出**单文件版**：同一份源码加 `--onefile`（同样 `--windowed` + `freeze_support` 入口）再打一次，产物 **125.7 MB**（PyInstaller 内部压缩，比 onedir 的 252 MB 小一半）。⚠️ 单文件**没法事后瘦身**（内容已封进 exe）；启动后**任务管理器里是 2 个同名进程**（引导进程 ~9 MB + 主进程 ~191 MB），这是 onefile 的正常父子结构，**不是**「无限重开窗口」。冷启动 10～30 秒。打包耗时：onedir 2m53s / onefile 3m53s（同一台机器） |
| 打包环境 | PyInstaller 6.22.3 + 真实解释器（§1.1） |
| ⚠ 路径长度 | **不要把 onedir 目录展开在深路径下**：`_internal` 内文件全长会超 Windows 260 字符上限，导致静默丢文件、启动报「Unhandled exception in script」。工作区只放 **zip**；验证时解压到短路径。详见 `GOTCHAS.md` G19 |
| ⚠ exclude 无效 | `--exclude-module PySide6.QtQml/QtQuick/QtPdf/...` **减不了体积**——PyInstaller 的 Qt hook 仍按 `Qt6Core` 全量收集 dll。要瘦身只能打完包后手动删 dll（见 5.2 ④） |

### 5.2 步骤

**① 准备构建目录**：新建独立构建目录（**短路径**，如 `H:\aif_build_v3165`），把**当前源码**复制进去（不要在发布目录里原地打包）。⚠️ 代码已拆成子包，只复制 `*.py` 会打不出：

```powershell
$src   = "H:\astro_image_filter"
$build = "H:\aif_build_v3165"                     # 构建目录（短路径）
New-Item -ItemType Directory -Force -Path $build | Out-Null
Copy-Item "$src\*.py","$src\requirements.txt" $build -Force
Copy-Item "$src\astro_gui","$src\project_lib_qt","$src\project_model","$src\stack_page_qt" $build -Recurse -Force
Remove-Item "$build\dev.py" -Force               # 只给开发用，会拖进画布模块
Get-ChildItem $build -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
```

**② 写入口文件** `frozen_entry.py`（放在构建目录内）。要点：入口必须先做多进程冻结准备，再摆启动卡，最后调用界面 `main()`，把命令行参数原样透传：

```python
# frozen_entry.py —— 打包专用入口（v3.1.65 起）
import multiprocessing
import sys

_SPLASH = None


def _start_splash():
    # 打包后 astro_filter_gui_qt 是被 import 的（__name__ 不是 "__main__"），
    # 它顶层的启动卡代码不会执行 —— 不补这一步，分发版就没有启动卡。
    global _SPLASH
    try:
        import app_splash
        app_splash.start()
        _SPLASH = app_splash
    except Exception:
        _SPLASH = None


def _run():
    import astro_filter_gui_qt as gui
    gui.main()
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()   # 必须在最前，且必须位于 __main__ 保护块内
    _start_splash()
    sys.exit(_run() or 0)
```

**③ 打包**

```powershell
cd $build
$py = "C:\Users\Administrator\AppData\Local\Python\bin\python.exe"
& $py -m pip install --upgrade pyinstaller

& $py -m PyInstaller `
    --noconfirm --clean `
    --onedir --windowed `
    --name "AstroImageFilter_v3.1.65" `
    --hidden-import astro_image_filter `
    --hidden-import astro_stack `
    --add-data "astro_gui/version.py;astro_gui" `
    --add-data "astro_gui/whatsnew.py;astro_gui" `
    --add-data "astro_gui/skymap/viewer.html;astro_gui/skymap" `
    --add-data "astro_gui/skymap/aladin.js;astro_gui/skymap" `
    frozen_entry.py
```

⚠️ 最后两行 `--add-data` 不能省：`app_splash._read_text()` 在 frozen 下按
`_MEIPASS/astro_gui/*.py` 找版本与更新条目，不带就退回空版本号（启动卡只剩产品名）。
⚠️ 重打包时 PyInstaller 会先删旧 `dist\<名字>\`，773 个文件会撞上安全删除确认；
卡住就换 `--distpath dist2 --workpath build2` 输出到新目录，别在前台干等。

产物：`dist\AstroImageFilter_v3.0.8\`（内含 exe 与 `_internal\`）。实测耗时约 2～3 分钟。

**④ 体积瘦身（v3.0.8 实测：310 MB → 251 MB，释放 56 MB）**

PyInstaller 的 Qt hook 会按 `Qt6Core` 全量收集 Qt dll，`--exclude-module PySide6.QtQml` 等参数**无效**，只能打包后手动删：

| 删除对象 | 位置 | 释放 |
|---|---|---|
| opencv 的 ffmpeg 视频库（本程序无视频读写） | `_internal\cv2\opencv_videoio_ffmpeg*.dll` | 30.9 MB |
| Qt 的 QML / Quick / Pdf / 虚拟键盘（纯 Widgets，源码与 qfluentwidgets 均不依赖） | `_internal\PySide6\Qt6Qml*.dll`、`Qt6Quick*.dll`、`Qt6Pdf*.dll`、`Qt6VirtualKeyboard.dll` 及同名 `.pyd` | 约 11 MB |
| 多余 Qt 翻译 qm（只留 `_zh`） | `_internal\PySide6\translations\` | 6.5 MB |
| astropy 测试与示例 | `_internal\astropy\**\tests\` | 3.7 MB |
| 纯许可证文本（顺带缓解路径过长） | `_internal\*.dist-info\licenses\` | 0.2 MB |

**保留** `opengl32sw.dll`（20.6 MB）：无 GPU 机器上的软件渲染后端，删了有兼容风险。
**保留** `numpy.libs\libscipy_openblas64_*.dll`：numpy 必需，文件名自带哈希不可改短。

校验：删完必须启动一次 exe（见 5.3），确认功能无缺。

**⑤ 压缩分发**

```powershell
Compress-Archive -Path "dist\AstroImageFilter_v3.0.8" -DestinationPath "AstroImageFilter_v3.0.8_win64_exe.zip" -Force
```

（v3.0.8 实测用 Python `zipfile` + `ZIP_DEFLATED` level 6，314 个文件耗时 6.4 秒，产物 104.9 MB。
zip 内根目录应为 `AstroImageFilter_v3.0.8_win64_exe\`，其下是 `AstroImageFilter_v3.0.8\` 与 `使用说明.txt`。）

### 5.3 exe 最小验证（必做）

```powershell
# 在「隔离目录」启动，确认标题版本号正确、退出码为 0
$exe = "dist\AstroImageFilter_v3.0.8\AstroImageFilter_v3.0.8.exe"
$env:ASTRO_FILTER_CONFIG_DIR = Join-Path $env:TEMP "aif_exe_cfg"   # 隔离配置，别污染真实配置
$p = Start-Process -FilePath $exe -PassThru
Start-Sleep -Seconds 20
"进程数: $(@(Get-Process -Name 'AstroImageFilter_v3.0.8' -ErrorAction SilentlyContinue).Count)"   # 应为 1
Get-Process -Name "AstroImageFilter_v3.0.8" | ForEach-Object { $_.MainWindowTitle }               # 看标题版本号
if (-not $p.HasExited) { $p.CloseMainWindow() | Out-Null; Start-Sleep -Seconds 6 }
"ExitCode=$($p.ExitCode)"
```

判定：窗口标题显示 `AstroImageFilter v3.0.8`；进程数为 **1**（>1 说明 `freeze_support` 缺失、窗口反复重开）；
关闭后 `ExitCode=0`。

> 注意：PowerShell **禁止执行 .ps1 脚本文件**（ExecutionPolicy）时，把上面命令整段内联进
> `powershell -Command` 即可，不要为了跑验证去改系统执行策略。

### 5.4 分发使用说明

发布目录内需带 `使用说明.txt`（v3.0.4 包内已有此文件）：告知用户**解压后整个文件夹一起用**，不要只拷 exe（`_internal` 是必需的），配置位于 `%APPDATA%\AstroImageFilter\`。

---

## 6. macOS 打包

### 6.1 现状（重要）

| 文件 | 现状 |
|---|---|
| `build_mac.sh` | 版本 v2.1.1，打包的是 **Tk 版** `astro_filter_gui.py`，双架构参数 `arm64` / `x86_64`，产物 `dist/AstroImageFilter.app` |
| `启动_GUI.command` | 仍指向 Tk 版 |
| `macOS 使用说明.md` | Tk 版口径 |

**Qt 版目前没有 macOS 打包脚本**。

### 6.2 PyInstaller 的硬约束

打包是**本地行为**：在 Windows 上无法产出 macOS 的 `.app`，必须在一台 macOS 机器上执行。

### 6.3 源码版分发包步骤（macOS Tk 版历史做法）

```bash
cd <源码目录>
./build_mac.sh            # 按当前机型架构
./build_mac.sh arm64      # 强制 Apple Silicon
./build_mac.sh x86_64     # 强制 Intel
# 产物：dist/AstroImageFilter.app
```

脚本流程：检查 `python3` → 建 `.venv` → `pip install -r requirements.txt` → 安装 / 升级 PyInstaller → `PyInstaller --windowed --osx-bundle-identifier com.astroimagefilter.gui` 打包。

首次双击被系统拦截时的处理（脚本已内置提示）：

```bash
# ① 右键点击 App → 「打开」→ 弹窗再点「打开」；或
xattr -dr com.apple.quarantine "dist/AstroImageFilter.app"
```

### 6.4 若要做 Qt 版 macOS 包（迁移要点）

1. 复制 `build_mac.sh` 为 Qt 版脚本（不要直接改原脚本，避免两个界面口径混在一份文件里）。
2. 把 PyInstaller 入口从 `astro_filter_gui.py` 换成 **Qt 入口**（`astro_filter_gui_qt.py`，并同样需要 `freeze_support` 的入口文件）。
3. 依赖必须装 `requirements.txt` 中 Qt 段（PySide6 / PySide6-Fluent-Widgets / send2trash）——注意 macOS 上 PySide6 的可用版本与 wheel 架构。
4. 同步新增/更新一份 `使用说明`，并明确版本号与界面口径（Qt 还是 Tk）。
5. 打包后在目标架构机器上按 §5.3 的口径做最小验证。

---

## 7. 排查清单（按现象定位）

| 现象 | 首查 |
|---|---|
| `ModuleNotFoundError: No module named 'PySide6'` | 是否用错了默认 `python`（§1.1 红线） |
| 界面能开但一片白字 / 暗色下白底 | 主题自适应工具是否漏用（`qt_ui_kit.make_scroll_theme_aware`），见 `GOTCHAS.md` G04 |
| 子控件滚轮没反应 | `WheelRelay` / `install_wheel_relay` 是否挂上，见 G09 |
| 分栏拖不动 / 布局没按预期 | `QSplitter` 布局用法，见 G03 |
| 打包后窗口反复自行打开 | 入口缺 `freeze_support`，见 G05 |
| 配置改了不生效 | 是否被 `ASTRO_FILTER_CONFIG_DIR` 指向别处；`error.log` 是否有写入失败记录 |
| 单帧显示"对齐失败" | 引擎按 `load_fail` 处理，查日志中 `_align_fail_info` 输出，见 G06 |
| 左栏控件被裁切 / 出现横向滚动条 | 左栏宽度策略，见 G07 / G08 |
| pip 安装过程中崩溃报编码错误 | 用镜像安装，见 G01 / G02 |

---

## 8. 交付前自检清单

1. `py_compile` 全部通过（§3.1）。
2. 离屏自检通过、无 Traceback（§3.2）。
3. 布局回归（若动了界面布局）（§3.3）。
4. 版本号已递增并同步（`astro_filter_gui_qt.py`、`stack_page_qt.py`、`启动_GUI.bat`、窗口标题、`CHANGELOG.md`、必要时 `README.md`）。
5. 文件头已补修订记录。
6. 引擎两份文件哈希未变（§3.4）。
7. 若重新打包：exe 在隔离目录启动正常、标题版本号正确、退出码 0。
*（内容由AI生成，仅供参考）*
