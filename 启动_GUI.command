#!/bin/bash
# ================================================================= #
# AstroImageFilter 天文摄影照片识别工具 —— macOS 启动脚本
#   v2.1.1  2026-09-17
#
#   用法：双击本文件即可（或在终端执行 ./启动_GUI.command）
#   流程：定位 Python 3 → 首次自动建虚拟环境并安装依赖 → 启动图形界面
#   说明：本脚本首次运行会在本目录生成 .venv 文件夹（约 300 MB，仅一次），
#         之后启动直接复用；删除 .venv 可重置环境。
# ================================================================= #
set -u

cd "$(dirname "$0")" || exit 1
APP_DIR="$(pwd)"
VENV_DIR="$APP_DIR/.venv"
APP_VERSION="2.1.1"

echo "==================================================="
echo " AstroImageFilter 天文摄影照片识别工具 v$APP_VERSION"
echo " 运行目录：$APP_DIR"
echo "==================================================="

# ---------- 1. 定位 Python 3 ----------
find_python() {
    for cand in python3.13 python3.12 python3.11 python3.10 python3.9 python3; do
        if command -v "$cand" >/dev/null 2>&1; then
            if "$cand" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1; then
                echo "$cand"
                return 0
            fi
        fi
    done
    return 1
}

PY="$(find_python)" || {
    echo ""
    echo "[错误] 未找到 Python 3.8 或更高版本。"
    echo "       解决办法（二选一）："
    echo "       1) 到 https://www.python.org/downloads/ 下载安装 Python 3；"
    echo "       2) 终端执行 xcode-select --install 安装开发者命令行工具。"
    echo ""
    echo "按回车键退出…"
    read -r _
    exit 1
}
echo "[1/4] 已找到 Python：$PY（$("$PY" -V 2>&1)）"

# ---------- 2. 准备虚拟环境 ----------
if [ ! -x "$VENV_DIR/bin/python" ]; then
    echo "[2/4] 首次运行：创建虚拟环境 .venv（仅此一次，请稍候）…"
    if ! "$PY" -m venv "$VENV_DIR"; then
        echo "[错误] 创建虚拟环境失败。请确认已安装完整的 Python 3。"
        read -r _
        exit 1
    fi
else
    echo "[2/4] 复用已有虚拟环境 .venv"
fi
VPY="$VENV_DIR/bin/python"

# ---------- 3. 检查 / 安装依赖 ----------
if "$VPY" -c 'import numpy, cv2, PIL' >/dev/null 2>&1; then
    echo "[3/4] 依赖已就绪"
else
    echo "[3/4] 缺少依赖，正在自动安装（首次约 1-3 分钟，请保持网络畅通）…"
    "$VPY" -m pip install --upgrade pip >/dev/null 2>&1
    if ! "$VPY" -m pip install -r "$APP_DIR/requirements.txt"; then
        echo ""
        echo "[错误] 依赖安装失败。若为网络问题，可改用国内镜像重试："
        echo "       \"$VPY\" -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple"
        echo ""
        echo "按回车键退出…"
        read -r _
        exit 1
    fi
fi

# ---------- 4. 启动图形界面 ----------
echo "[4/4] 正在启动图形界面…（关闭窗口即退出，本终端窗口可一并关掉）"
echo ""
exec "$VPY" "$APP_DIR/astro_filter_gui.py"
