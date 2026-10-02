---
AIGC:
    Label: "1"
    ContentProducer: 001191440300708461136T1XGW3
    ProduceID: dfa9f150cff9920e0afa0d8038a92253_a8278143b26011f1b2fa525400638852
    ReservedCode1: PtaOD6low7PvtRkiIrXqHJdTKRwmh2f7nDuKcabLoppY5patG1yG1Zc30fyUlVIisXSueMxfsxRHS3oBx3vKJxwPDZdV+KkmNmbZxABoFHZdxzOXqAODAGaefx6sfrVr0QfIlnEQwb2MA7ouqAehxEaEPHNfHs+UfoHYmhepIuPVveMJewvlqQ1cyIc=
    ContentPropagator: 001191440300708461136T1XGW3
    PropagateID: dfa9f150cff9920e0afa0d8038a92253_a8278143b26011f1b2fa525400638852
    ReservedCode2: PtaOD6low7PvtRkiIrXqHJdTKRwmh2f7nDuKcabLoppY5patG1yG1Zc30fyUlVIisXSueMxfsxRHS3oBx3vKJxwPDZdV+KkmNmbZxABoFHZdxzOXqAODAGaefx6sfrVr0QfIlnEQwb2MA7ouqAehxEaEPHNfHs+UfoHYmhepIuPVveMJewvlqQ1cyIc=
---

# AstroImageFilter macOS 使用说明

**版本：v2.1.1（2026-09-17）** ｜ 天文摄影照片识别工具（图形界面版）

本包为 **macOS 源码版**：含全部源码、启动脚本与打包脚本，在 Mac 上开箱即用。
（Windows 用户的免安装 exe 版请用 Windows 包，二者识别算法完全一致。）

---

## 一、最快上手：双击启动（推荐）

1. 把整个文件夹解压到任意位置（**不要只拷单个文件**，脚本与源码需在同一目录）。
2. 双击 **`启动_GUI.command`**。
3. 首次运行会自动完成三件事（约 1~3 分钟，需联网）：
   - 检测系统 Python 3；
   - 在本目录创建虚拟环境 `.venv`；
   - 自动安装依赖 `numpy / opencv-python / pillow`。
4. 完成后图形界面自动打开，以后每次双击即为秒开。

> **首次双击没反应或提示“无法打开”**：这是 macOS 的安全拦截，右键点击 `启动_GUI.command` → 选「打开」→ 弹窗中再点「打开」即可。若仍不行，在终端执行一次：
> ```bash
> chmod +x 启动_GUI.command build_mac.sh
> ```
> 或对文件执行 `xattr -dr com.apple.quarantine .`（去掉下载隔离标记）。

---

## 二、终端运行（排错时用，可看到完整日志）

```bash
cd /路径/到/本文件夹
./启动_GUI.command
```

若提示缺 Python 3，任选其一：
- 官网安装：<https://www.python.org/downloads/>（**推荐**，自带 tkinter）
- 或终端执行：`xcode-select --install`

⚠️ 用 Homebrew 装 Python 的用户注意：Homebrew 的 python3 默认**不含 tkinter**，需补装
`brew install python-tk`，否则界面无法启动。

---

## 三、生成 .app（免终端，可拖进“应用程序”）

在本文件夹打开「终端」，执行：

```bash
./build_mac.sh
```

- 产物：`dist/AstroImageFilter.app`，双击即运行，可拖到「启动台 / 应用程序」。
- 想指定芯片架构（Apple Silicon / Intel）：`./build_mac.sh arm64` 或 `./build_mac.sh x86_64`；不加参数则按当前机型架构打包。
- 开发者未签名，首次打开可能被 Gatekeeper 拦截：**右键 → 打开**，或执行
  `xattr -dr com.apple.quarantine "dist/AstroImageFilter.app"`。

> 为什么必须自己在 Mac 上打包？PyInstaller 只能在目标系统本机打包，Windows 无法生成 macOS 的 `.app`，故此处只提供打包脚本。

---

## 四、界面与识别参数

识别引擎（`astro_image_filter.py`）与 Windows 版完全相同，判定链、阈值、并行策略一致：

- 识别 6 类异常：飞机线、卫星线、星点拉线、云层/雾霾、光害、轨迹点状线；
- 界面可调全部阈值，参数、输入目录、窗口尺寸等会**自动记忆**；
- 配置文件位置（按平台定位，Mac 与 Windows 互不干扰）：
  ```
  ~/Library/Application Support/AstroImageFilter/config.json
  ```
  删除该文件即回到出厂默认；界面亦有「恢复默认参数」按钮。
- 批量识别默认并发 = min(物理核数-预留, 内存许可, 8)；Mac 上如遇并行异常，可把界面「并行进程数」设为 1 串行运行，或设置环境变量 `ASTROFILTER_WORKERS=1` 后启动。

---

## 五、命令行用法（无图形界面，适合脚本批处理）

```bash
.venv/bin/python astro_image_filter.py "/Users/你/Pictures/astro" --export-csv
.venv/bin/python astro_image_filter.py --help        # 查看全部参数
```

---

## 六、目录说明

| 文件 / 目录 | 说明 |
| --- | --- |
| `启动_GUI.command` | macOS 启动脚本（双击运行） |
| `build_mac.sh` | 打包脚本，生成 `AstroImageFilter.app` |
| `astro_filter_gui.py` | 图形界面主程序 |
| `astro_image_filter.py` | 识别引擎（算法核心，与 Windows 版一致） |
| `requirements.txt` | 依赖清单（numpy / opencv-python / pillow） |
| `.venv/` | 首次运行自动生成的虚拟环境，可随时删除重建 |
| `gui_error.log` | 界面异常日志（仅出错时生成，排错用） |

---

## 七、常见问题

| 现象 | 原因与处理 |
| --- | --- |
| 双击 `.command` 无反应 | 未加可执行权限或被杀软隔离 → `chmod +x 启动_GUI.command`；右键→打开 |
| 提示 `No module named tkinter` | Homebrew Python 缺 tkinter → `brew install python-tk`；或改用 python.org 版 Python |
| 依赖安装很慢 / 失败 | 网络问题，用国内镜像：`.venv/bin/python -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple` |
| 界面中文显示为方框 | 属字体缺失，v2.1.1 已按平台自动选用 PingFang SC；若仍异常请反馈机型与系统版本 |
| 并行识别报错 | 把「并行进程数」改为 1（串行），或 `ASTROFILTER_WORKERS=1` |
| 想彻底重置 | 删除 `.venv` 目录与 `~/Library/Application Support/AstroImageFilter/` 即可 |

---

## 八、版本记录

- **v2.1.1（2026-09-17）**：跨平台适配。配置目录按平台定位（Mac 走 `~/Library/Application Support/`）；界面字体按平台选择（Mac 用 PingFang SC，修复中文方框）；新增 macOS 启动脚本与打包脚本。**识别算法零改动，结果与 v2.1 一致。**
- v2.1（2026-09-16）：新增参数记忆（配置持久化）与「恢复默认参数」按钮。
- v2.0（2026-09-16）：轨迹（卫星/流星线）判定改为沿线显著性双门槛，消除噪声误报。
*（内容由AI生成，仅供参考）*
