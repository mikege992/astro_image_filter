#!/bin/bash
# ================================================================= #
# AstroImageFilter v2.1.1 —— macOS 打包脚本（生成 AstroImageFilter.app）
#
#   用法（在本目录下的「终端」里执行）：
#       ./build_mac.sh              # 按当前机型架构打包（推荐）
#       ./build_mac.sh arm64        # 强制 Apple Silicon（M 系列）
#       ./build_mac.sh x86_64       # 强制 Intel
#
#   产物：dist/AstroImageFilter.app —— 双击即可运行，不依赖终端
#   说明：PyInstaller 是「本地打包」工具，无法跨平台出包——Windows 上
#         无法生成 macOS 的 .app，必须在 macOS 机器上执行本脚本。
#         首次运行会安装 PyInstaller 并耗时数分钟。
# ================================================================= #
set -euo pipefail

cd "$(dirname "$0")"
APP_NAME="AstroImageFilter"
ARCH="${1:-}"

echo "==================================================="
echo " AstroImageFilter macOS 打包（v2.1.1）"
echo "==================================================="

# ---------- 1. Python 3 ----------
if ! command -v python3 >/dev/null 2>&1; then
    echo "[错误] 未找到 python3。请先安装 Python 3：https://www.python.org/downloads/"
    exit 1
fi
echo "[1/5] Python：$(python3 -V)"

# ---------- 2. 虚拟环境 ----------
if [ ! -x ".venv/bin/python" ]; then
    echo "[2/5] 创建虚拟环境 .venv …"
    python3 -m venv .venv
else
    echo "[2/5] 复用已有虚拟环境 .venv"
fi
VPY=".venv/bin/python"

# ---------- 3. 依赖 ----------
echo "[3/5] 安装运行依赖 …"
"$VPY" -m pip install --upgrade pip >/dev/null
"$VPY" -m pip install -r requirements.txt

# ---------- 4. PyInstaller ----------
echo "[4/5] 安装 / 升级 PyInstaller …"
"$VPY" -m pip install --upgrade pyinstaller

# ---------- 5. 打包 ----------
echo "[5/5] 开始打包（首次约 2-5 分钟）…"
TARGET_ARGS=()
if [ -n "$ARCH" ]; then
    TARGET_ARGS=(--target-arch "$ARCH")
    echo "      目标架构：$ARCH"
else
    echo "      目标架构：当前机型（$(uname -m)）"
fi

rm -rf build dist
"$VPY" -m PyInstaller \
    --noconfirm --clean \
    --windowed \
    --name "$APP_NAME" \
    --osx-bundle-identifier "com.astroimagefilter.gui" \
    --hidden-import astro_image_filter \
    --hidden-import PIL._tkinter_finder \
    "${TARGET_ARGS[@]}" \
    astro_filter_gui.py

echo ""
echo "==================================================="
echo " 打包完成：dist/$APP_NAME.app"
echo "==================================================="
echo "首次双击若被系统拦截（提示“无法验证开发者”），请："
echo "  ① 右键点击 App → 选择「打开」→ 在弹窗中再点「打开」；"
echo "  ② 或执行：xattr -dr com.apple.quarantine \"dist/$APP_NAME.app\""
echo ""
