# -*- coding: utf-8 -*-
"""背景与校准节点 —— 每个节点一个文件。

    polynomial_be.py         多项式背景提取
    rbf_be.py                RBF 背景提取
    setiastro_dbe.py         SetiAstro 自动 DBE（占位，需脚本文件）
    manual_dbe.py            手动采样点 DBE
    mgc.py                   MGC 多尺度梯度校正（占位，需外部程序）
    background_neutralize.py 背景中和
    brightness_match.py      亮度匹配（跨帧对齐背景与信号亮度，就地覆盖）

**这一组是"任务包原文与 siril 实机差异最大"的地方**，每个文件开头都写清了
实测结论与原文的出入。核心三条：

1. 原文 `subsky -polynomial=阶数` ❌ → 实测 `subsky 阶数`（阶数是位置参数）；
2. 原文 `bg_neutralize` ❌ → 1.4.4 **没有这个命令**，改用 `subsky 1` 近似；
3. `subsky ... -rbf` 在 1.4.4 实测**不被接受**（报 Unknown parameter），
   所以 RBF 节点做成占位。

原则：宁可在界面上明确告诉用户"这个功能在当前 siril 版本上不可用"，
也不要生成一条必然报错的命令让用户去猜。
"""
