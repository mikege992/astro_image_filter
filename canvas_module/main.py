# -*- coding: utf-8 -*-
"""无限画布（ComfyUI 风格）后期处理模块 —— 入口。

两种用法
--------
1) **被主程序集成为第四个导航页**（正式使用）::

       from canvas_module.main import CanvasPage
       page = CanvasPage(parent)
       nav.addItem(page, "后期处理")

   此时本文件只提供 `CanvasPage`，不启窗口。

2) **独立运行**（开发调试，不必开主程序）::

       python canvas_module/main.py            # 正常启动
       python canvas_module/main.py --isolated # 用临时配置目录，不污染真实配置

   此时 `CanvasMainWindow` 会以 `CanvasPage` 为内容开一个独立窗口。

当前阶段范围（阶段三十三）
------------------------
阶段一：空白画布 + 缩放平移 + 网格背景（已完成）。
阶段二：节点图元 —— 节点框、端口、折叠展开、拖拽选中（已完成）。
阶段三：工具箱 → 拖入画布（已完成）。
阶段四：连线（已完成）。
阶段五：参数控件（已完成）。
阶段六：缩略图预览（已完成）。
阶段七：执行引擎框架 —— DAG / 拓扑排序 / .ssf / siril-cli（已完成）。
阶段八：节点实现（一）—— 文件输入输出 / 裁剪 / 背景，共 11 个节点类（已完成）。
阶段九：网格吸附开关（画布空白处右键菜单勾选项）（已完成）。
阶段十：修白边 —— 页面 / 工具箱 / 状态栏各自铺深色底（已完成）。
阶段十一：加载 FITS / 保存图像 两个 IO 节点的 UI 与导入导出重构
          （「导入素材」按钮 + 单/多帧引入 + 递归扫文件夹 + 多帧逐帧保存 +
           输出文件名前缀 AK_）（已完成）。
阶段十二：加载 FITS 的预览改造——**只显示首帧**（不再横排一串），
          预览图放到节点**下方居中**，旁边加「放大」按钮开大图窗口
          （`widgets/image_dialog.py`）（已完成）。
阶段十三：加载 FITS 版面收尾（v0.9.4）——
          ① 文件名太长不再撑破节点（摘要改成"中间打省略号"，全文进 tooltip）；
          ② 修好首帧预览"看不见 / 不居中"（根因是长文字把参数面板顶宽，
             预览被推到节点框外；见 `param_widgets._ElidedLabel`）；
          ③ 「导入素材」一行上移、紧贴标题栏（`NodeSpec.params_tight`，
             端口不带文字的节点不必为端口行那座空白让位）（已完成）。
阶段十四：预览区定稿（v0.9.5）——
          ① 「放大」文字按钮改成**放大镜徽标**，**浮在预览图右上角**
             （不再与图并排，图因此真正居中；实测偏 29px → 0px）；
          ② 未选素材时预览行**整行收起**，节点跟着变矮（`.params_tight`
             的空节点底部不再空一大块；高度随显隐双向联动）（已完成）。
阶段十五：星点解析节点（v0.9.6）——
          新增**真节点「星点解析」**（`star/plate_solve`，分类「星点处理」），
          跑 siril 的 `platesolve`：读图里的星点分布、跟在线星表比对，解出
          这张图在天球上的位置与朝向，把 WCS 写进图像头。
          ① 参数：中心坐标 / 焦距 / 像素尺寸 / 星表 / 强制重解 / 不翻转；
          ② **就地覆盖**：`load + platesolve + save` 三段，save 的目标就是
             读进来的那个文件本身 —— 跑完文件数不变，只是头里多了 WCS
             （实测卡片 43 → 106 张，像素数据不变）；
          ③ 上游是多帧时**逐帧各解算一遍**（每帧一组三段命令，串在同一份
             `.ssf` 里，引擎仍只起一次 siril）；
          ④ 原「星点检测」占位升级成这个真节点并改名（叫"检测"容易和
             "找星点位置"混淆），剩「星点去除 / 星点回贴」两个占位留着。
          ⚠️ **实测口径（写在这里免得后人再踩）**：`platesolve` 只改内存里
          那份图像的头，**不跟 `save` 就什么都不落盘**（实测原文件 md5 完全
          不变）；头里既没 `RA/DEC` 又没给中心坐标时报
          `Cannot plate solve, no target coordinates passed`；
          它按视场自动挑星表并**联网下载**，单张约 3.4 秒。
阶段十六：加载 FITS 不产副本 + 状态灯改形（v0.9.7）——
          ① **「加载 FITS」不再产生过程文件副本**（用户口径）：
             `load` 完不再 `save` 一份到过程目录，而是把**素材路径本身**
             传给下游；引擎原先"每个节点必须产出文件"的硬规则也随之放开
             （节点可用 `ctx.extra["no_output_file"] = True` 声明"我这轮不写
             文件"，引擎跳过存在性校验，但仍把 `output_path` 交给下游）。
             实测影响面：各处理节点都是"读入→处理→存自己的新产物"，唯一
             写回原地的是「星点解析」（就地覆盖设计），去副本后它改的就是原
             素材（用户上一轮已明确"就覆盖原素材"）。
          ② **状态灯从圆点改成竖长胶囊**（8×8 实心圆 → 6×18 倒圆角竖条）：
             原来它与左上角折叠圆点在同一水平线上、形状语言撞车，容易让人
             以为是第二个按钮。改竖条后两者一眼可辨。
             （收拢态的位置见阶段十八，v0.9.9 又挪了一次。）
阶段十七：星点解析预判已解算帧（v0.9.8）——
          「星点解析」动手之前**先自己看一眼**这一帧解算过没有，解过就
          整帧跳过，连 `save` 都不发。
          ① **为什么要预判**：siril 遇到已解算帧确实会跳过**解算**，但脚本里
             紧跟着的 `save` 照样执行 → 文件仍被**重写一次**（md5 变、内容不变）。
             本节点是就地覆盖，重写等于白碰一次原素材。
          ② **判据**：读 FITS 头，`PLTSOLVD` 为真、或 `CTYPE1` 里带 `RA---`，
             就算"解过"（`PlateSolveNode.is_solved()`）。
          ③ **与「强制重解」联动**：开关关着（默认）才预判；勾上就是要重来，
             全部照做（语义与 siril 的 `-platesolve` 一致）。
          ④ **全都跳过时**返回空命令 + 走本地分支（覆写 `process()`，**不写任何
             文件**，只把素材路径交给下游），日志说「N 帧已经解算过，全部跳过」，
             引擎按成功收尾。
          ⑤ 读不到头（没装 astropy / 文件损坏）当"没解算过"，宁可多解一次。
阶段十八：收拢态状态灯挪到输出端口左边（v0.9.9）——
          收拢成一条后，右侧要同时放"状态灯 + 输出端口"两样东西。用户要的
          顺序是 **状态灯在左、输出端口在右**：
              [+折叠圆点] 标题 ...... [▮状态灯] [○输出端口]
          ① `_collapsed_pill_right()`：收拢态灯右缘 = 输出端口圆点**左缘**
             再让开 `STATUS_PILL_CLEAR`（端口左缘要算上描边 `PORT_RADIUS +
             PORT_RING`）。实测灯占 [195..201]、端口占 [209..223]，不相交。
             ⚠️ 那两个数字是**当时**的（`PORT_EDGE_GAP` 还是 4）；v0.9.13 起
             端口圆心移到边缘（gap = 0），灯随之变成 [199..205]、端口
             [213..227] —— 公式一字未改，仍然不相交。
          ② `_collapsed_port_x()`：输出端口**恢复贴右边缘**（不再内缩 ——
             v0.9.7 的内缩是因为当时灯在最右，现在灯挪走了，没必要缩）。
          ③ **展开态不动**：灯仍在右上角（`_status_pill_rect()` 按 `_collapsed`
             分支取位置）。
          ④ 标题文字让位边界跟着灯的实际左缘走（否则标题会写到灯上）。
阶段十九：「导入素材」行标签与按钮对齐 + 按钮改名（v0.9.10）——
          ① **按钮文字「导入素材」→「选择文件」**（用户口径）：左侧标签已经
             写着「导入素材」，按钮再写一遍就重名了，看着像两个标签、不知道
             哪个能点。改成动词短语后一眼分得清"标签"与"可点的按钮"。
          ② **标签与按钮对齐**：`file` 行是三段（按钮 + 摘要 + 预览），整行
             比 24px 高，`QHBoxLayout` 默认把标签**竖直居中**到整行中间
             （实测标签 y=10），而按钮顶在行首（y=0）→ 两者差一截。
             修法：标签**固定高 24** + 文字在标签内居中 + 标签在行里
             **顶对齐**（`rl.setAlignment(lb, Qt.AlignTop)`）→ 实测标签与
             按钮都从 y=0 起、都 24 高、文字中心都落在 y=11（差 0）。
阶段二十：脚本头「输出：」写真实产物路径（v0.9.11）——
          v0.9.7「加载 FITS 不产副本」之后，「加载 FITS」「星点解析」都不再写
          引擎分配的那个 `ctx.output`，但 `_run_external()` 生成的 `.ssf`
          **文件头注释**还在照抄 `ctx.output` → 注释指向一个根本不会出现的
          文件（实测 `…process_files/01_加载_FITS.fit`），对着注释找产物会
          一头雾水。
          修法（只动注释、不动任何产物逻辑）：
          ① `no_output_file` 为真（加载 FITS 这类就地传路径不落盘的节点）→
             写「输出：不产出文件（产物路径原样传下游）」；
          ② 其余节点写 `ctx.extra.get("output_path") or ctx.output` ——
             `to_siril_command()` 先于 `_run_external()` 执行，此时
             `extra["output_path"]` 已是真实产物（星点解析 = 就地覆盖源帧）。
          实测：n01 头写「不产出文件」、n02 头写真实 `r_L_stacked.fit` 路径。
阶段二十一：siril 启动即切到本次工作目录（v0.9.12）——
          siril **自己**会把"上次的工作目录"记进配置，下次启动先跳过去
          （日志里那句 `Setting CWD to '...'`）。即使我们早就在起进程时
          `cwd=work_dir`，它启动瞬间仍会先恢复记忆里的旧目录 → 日志上跳去
          **别的项目**（实测跳 `J:/seestar/NGC7000  MOSCI`），看着像跑错了。
          修法：`siril_runner.build_argv_for_dir()` 新出口 —— 命令行显式带上
          `-d <工作目录>`（排在 `-s` **之前**，先定目录再跑脚本），
          `popen(..., work_dir=)` 走这条路；引擎传 `ctx.work_dir`。
          ① **临时生效**：只对这一次进程有效，**不写** siril 的记忆配置
             （用户明确要"临时改"）；
          ② 工作目录为空 → 退化成不带 `-d`（不传空串给 siril）；
          ③ **不美化**任何日志文案（siril 自己打印的那行改不了，让它跳对
             目录即可 —— 用户明确"不用美化"）。
          实测（真机 siril-cli）：改前 `Setting CWD ... 'J:/seestar/NGC7000  MOSCI'`，
          改后 `Setting CWD ... 'J:/seestar'`（= 我们给的目标目录）。
阶段二十二：收拢态折叠圆点与输入端口不再重叠（v0.9.13）——
          用户报「图标重叠了」（附截图）：收拢态节点**左上角**，输入端口圆点
          与折叠圆点（那个「＋」号）糊成一团。
          根因（量出来的，不是猜的）：端口圆心离左边缘 4px（占 [-1, 9]）、
          折叠圆点圆心 11（占 [6, 16]），两个半径都是 5 → **横向叠约 4px**。
          修法 = 照 ComfyUI（litegraph）的排法，两边各让一半：
          ① `port_item.PORT_EDGE_GAP` 由 `PORT_RADIUS - 1`(4) 改成 **0** ——
             圆心**正好落在边缘线上**，圆的一半露在节点外。这正是 litegraph
             的做法：`getConnectionPos()` 折叠态输入取 `pos[0]`、输出取
             `pos[0] + w`，圆心就在边缘上（读的是它的源码，不是印象）。
          ② 折叠圆点圆心 11 → **16**（= `TITLE_H * 0.5`），照 litegraph 的
             `title_height * 0.5`；新增唯一出处 `_collapse_dot_center()`，
             绘制与命中区共用（原来两处各写一遍同一个表达式）。
          ③ 标题文字起点 24 → **32**（= `TITLE_H`），照 litegraph 的
             `title_height`。
          → 端口圆占 [-7, 7]、折叠圆点占 [10.2, 21.8]，净距约 3px，不再重叠。
          ⚠️ 影响面：端口贴边对**所有节点、两种状态**都生效（展开态的端口
          同样从"往内缩 4px"变成"跨在边缘上"）；收拢态状态灯位置随之右移
          4px（`_collapsed_pill_right()` 公式没动，跟着 `PORT_EDGE_GAP` 走）。
          实测（真机渲染，301 字体）：收拢态左端放大特写确认两圆分开。
阶段二十三：折叠态宽度自适应 + 只显示已连线的端口（v0.9.14）——
          用户要"照 ComfyUI 整改"这两条（上一轮列为"ComfyUI 有、我们没抄"）。
          ① **宽度自适应**：折叠后节点宽度不再固定 `NODE_W`(220)，改成
             `min(NODE_W, 标题文字宽 + TITLE_H×2)` —— 照 litegraph 的
             `_collapsed_width = min(size[0], measureText(title) +
             TITLE_HEIGHT*2)`（左右各留一个"标题高"的边，中间正好装标题）。
             新增唯一出口 `_collapsed_width()` / `_node_width()` 与共用字体
             `_title_font()`；`boundingRect()`、`paint()` 的底/标题栏/分隔线、
             输出端口 x、收拢态状态灯右缘**全部改走它**。另给下限
             `COLLAPSED_MIN_W`（极短标题兜底，别把节点压得放不下灯和端口）。
             实测：标题「星点解析」→ 折叠宽 **116**（原 220）。
          ② **只显示已连线的端口**：新增 `NodeItem.refresh_port_visibility()`
             —— 展开态全部显示；折叠态**只显示挂在线上的端口**，没连线的不画
             （照 litegraph 折叠时只留"这条边真的有线"的槽）。连线增删后由
             `CanvasScene._refresh_ports_visibility()` 通知两端节点重算；进场景
             那一刻也补一次。
             ⚠️ 隐藏的端口收不到鼠标事件 → **折叠态没法从空端口拉新线**，
             要加线得先展开（与 ComfyUI 一致）。
          实测（真机渲染）：收拢未连线节点两个端口全隐；连线后上游只显输出、
          下游只显输入；孤立节点全隐。
阶段二十四：缩略图真读源图 + 预览格按素材宽高比（v0.9.15）——
          用户报「加载节点预览图看不到」（附截图）。查下来不是没显示，
          而是**显示的是假的**：`thumbnail_cache.generate()` 当时"不管传什么
          路径都返回一张随机生成的假星空"（代码里写着"将来：读源图"，一直
          没做）。实测两个八竿子打不着的路径拿到的图**逐像素完全相同**；
          那张图正好 192×256，与放大窗口状态栏的尺寸一致 → 放大窗口里
          也是同一张假图。
          ① `generate()` 改成**真读源图**：FITS 走 astropy（必须先拿到
             16/32bit 原始线性数据，才谈得上自动拉伸；Qt 不认 FITS）、
             位图走 Qt；读不到才退回占位图（界面不白屏）。
          ② 先**等间隔抽稀**到 ~40 万像素再算分位数：源图 3840×2160 ≈ 830 万
             像素，全量排序要几百毫秒，缩略图用不着那个精度。
          ③ **彩色保留颜色**：FITS 存彩色时通道在最前 `(3,H,W)`，转成
             `(H,W,3)` 再画；之前把三通道平均成了灰度（彩色堆栈在预览里是灰的）。
          ④ `CACHE_VERSION` 1→2：老缓存全是假图 / 灰度图，必须整体作废。
          ⑤ `widgets/param_widgets.py`：预览格尺寸**跟着素材宽高比走**
             （新出口 `preview_box()`：竖版高顶满 `FILE_PREV_H`=128、
             横版宽铺满 `FILE_PREV_MAX_W`=188）。**预览行高恒为 `FILE_PREV_H`**，
             所以 `row_extra_height()` 与节点总高算法**一行都没改**
             （`preview_box()` 保证算出的高度不会超过行高）。
             放大窗口改用更大的取图尺寸（`DIALOG_THUMB_SIZE`），否则放大后糊。
          实测（真机 + 真实素材）：竖版马赛克堆栈（2160×3840）→ 预览格
          72×128、显示真实彩色星云；横版素材 → 预览格 188×106 横向铺开；
          节点高度保持 218 不变。

阶段二十五：保存图像 —— 位深 / 品质按格式显隐 + FITS 自己换位深（v0.9.16）——
          起因：用户问「FITS 支持哪些位深、分不分有符号，TIFF 是否也有位深
          规则，品质是不是只对 JPG/PNG 有效」，并要求据此优化「保存图像」节点。
          ① **先逐条实测 siril 1.4.4**（不是照文档抄）：
             - `save` 的位深**跟随源图**（源 16bit → uint16/BITPIX=16，
               源 32bit → float32/BITPIX=-32）；
             - ⚠️ `set16bits` / `set32bits` **改不动 `save` 的位深**（写进
               `.ssf`、跨进程、中间加一步运算都试过，一律无效）——这一点
               **与 siril 官方 help 的文字矛盾，以实测为准**；
             - `savetif` = 16bit、`savetif8` = 8bit、`savetif32` = 32bit（浮点），
               三者都收 `-astro`（带 WCS 的天文 TIFF）与 `-deflate`（压缩）；
             - `savejpg filename [quality]` → 固定 8bit，quality 是 **1~100
               百分数**（默认 100，写 0.9 会直接报错）；
             - `savepng filename` → 源 16/32bit 出 16bit、源 8bit 出 8bit，
               **根本没有 quality 参数**。
             → 结论：品质**只对 JPG 有效**（TIFF / FITS 没有，PNG 无损也不收）。
          ② **参数显隐机制**（`widgets/param_widgets.py`，通用不专属于本节点）：
             `ParamSpec` 新增 `show_when = (另一个参数名, 允许的值序列)`；
             新增 `param_visible(spec, values)`、`rows_height(specs, values)`；
             `ParamPanel` 新增 `_rows` / `_hidden` / `_build_rows()` /
             `_apply_visibility()` / `row_visible()` / `row_visible_values()`。
             隐藏**只改可见性、不清值**（换回该格式时用户填过的还在）。
             ⚠️ 两个坑当场踩过并修掉：
             - 建行过程中 `QComboBox.addItem` 会触发 `currentTextChanged` →
               `_apply_visibility()` 在"行还没建完"时就算出 `_hidden` 并
               "没变就 return"，导致**该藏的行没藏**（8 行全画出来，伸到框外）。
               修法 = 建行全程包在 `self._loading` 里，建完统一算一次；
             - 不可编辑的 `QComboBox` 用 `setCurrentText()` 会留下**"文字被
               选中"的深蓝高亮**（`setCurrentIndex()` 没有这个副作用）→
               新增唯一出口 `_combo_select()`（`findText` + `setCurrentIndex`），
               控件默认值与 set 回调全改走它。
          ③ 「保存图像」参数由 4 个扩到 **8 个**：`格式` / `FITS 位深`（只在
             FITS 显示）/ `TIFF 位深`、`Astro-TIFF`、`TIFF 压缩`（只在 TIFF
             显示）/ `品质`（只在 JPG 显示）/ `文件名` / `前缀`。
             TIFF 的位深做成**三档真选**（之前想存 8bit/32bit 只能改代码），
             命令按档位换成 `savetif8` / `savetif` / `savetif32`。
          ④ **FITS 换位深只能自己读写**（siril 不认那个开关）：新增
             `source_fits_bits()` 读源图 BITPIX；选的档位是「跟随源图」或
             本来就与源图一致 → 照旧交给 siril 的 `save`（等价还快）；
             真的要换 → `to_siril_command()` 返回空命令（引擎转本地分支）
             → `_write_fits_depth()` 用 astropy 读一遍写一遍。
             换算口径**照抄 siril 自己**（实测出来的一对一关系）：
             16bit 存 0~65535 整数 ↔ 32bit 存 0~1 浮点，即 ×65535 / ÷65535，
             超范围截断并在 note 里报出被截断的像素数。图像头原样带走（WCS
             等都在里面），只清掉 BITPIX/NAXIS*/BZERO/BSCALE/DATAMIN/DATAMAX。
             多帧路径 `_save_frames()` 同样支持逐帧换位深。
          ⑤ 顺手修掉一个**从未真正跑过**的方法：`validate()` 里写的是
             `self.default_values()`，而画布这条版本线的 `BaseNode` 只有
             `default_params()`（`default_values` 在旧的 `nodes/base_node.py`
             上）→ 一调就 AttributeError。改成 `default_params()`，并补上
             FITS 位深 / TIFF 位深的值校验。
          实测（真机解释器 + 真机 siril）：
          - 参数面板行高随格式变：FITS 4 行 186 / TIFF 6 行 246 / JPG 4 行
            186 / PNG 3 行 156；隐藏行 `isHidden()` 确为真；换格式不清值；
          - 端到端「加载 FITS → 保存图像」8 组（TIFF 三档、TIFF+astro+deflate、
            FITS 跟随/32bit、JPG、PNG）**全部成功**，落盘位深逐个核对
            （TIFF 8bit mode=L / 16bit mode=I;16 / 32bit mode=F；
            FITS uint16 BITPIX=16 与 float32 BITPIX=-32）；
          - 32bit → 16bit → 32bit 往返偏差 ≤ 1/65535；
          - 另：一度怀疑 `TIFF/32bit + -astro + -deflate` 端到端会失败
            （上一轮探针报 `siril 退出码 1`）。单独直跑 12 组命令
            （单层/彩色 × 四种选项组合）**全部退出码 0**，端到端换干净过程
            目录与共享过程目录各跑一遍也都成功 → **复现不出来**，判定是那次
            探针自身的偶发（旧探针没清过程目录），**命令拼装本身没有问题**，
            因此未做任何"绕开 -astro/-deflate"的改动。

阶段二十六：中心坐标两行显示 + 修掉参数面板"缩不下去"的溢出（v0.9.17）——
          起因：v0.9.16 的截图发给用户后，用户指出 **PNG 那张节点里参数溢出了**。
          用户另提一条要求：「星点坐标拆成两行，**只是在节点块里面显示的时候**
          以两行显示，其他地方不动」；并澄清「保存图像」的位深不需要改
          （他原先没注意到「FITS 位深」点开其实有三档）。
          ① **先修溢出的真 bug**（v0.9.16 的遗留，量出来的）：
             切到 PNG（参数行 4 → 3）后节点框确实变矮了（高度是我们自己算的
             156），但**参数面板本身还停在旧高度 114**（应为 84）→ 三行被摊开
             摆（行距从 30 变 37），**最后一行露到节点框外面**。
             根因：`_apply_visibility()` 刚 `setVisible(False)` 的行此刻**还挂在
             布局的"最小高度"里**（Qt 把布局重算排成了延后事件）；外面收到
             `layout_changed` 去 `resize()` 时被这个陈旧的最小高度顶住，**缩不
             下去**。手动在事件循环转一圈之后再 resize 就好了 —— 这就是铁证。
             修法：`ParamPanel._apply_visibility()` 在发信号**之前**补一次
             `self.layout().activate()`，让布局立刻按新显隐重算。
          ② **「中心坐标」在节点里显示成两行**（赤经 / 赤纬），但**仍然是一个
             参数、一个值**：`param_widgets` 新增参数类型 `coord` ——
             `_make_coord()` 造上下两行（小标签「赤经」/「赤纬」+ 输入框），
             `get()` 把两行拼回 `"RA DEC"`、`set()` 拆开填进两行；新增唯一
             出处 `split_coord()` / `join_coord()`（`clamp()` 也走同一套归一）。
             参数名、默认值、传给 siril 的写法**一个字都没改**（用户口径
             "其他地方不动"）→ 命令生成 / 校验 / 存盘一律不用动。
             行高 = `ROW_H * 2 + COORD_GAP`(4) = 52，节点高 214 → **242**（+28）。
             为什么必须两行（量出来的）：坐标写成一串时文字宽 109px，
             而输入框可用宽只有 102px → **开头两个字符被裁掉**；标签列又缩不了
             （全项目 38 个参数名里最长的两个正好要 72px，`LABEL_W`=76 只剩 4px）。
             两行之后可用内宽 114px，减去 30px 小标签与 4px 间距还剩 80px，
             「20:58:00.00」量出来 65px，够放。
          ③ **位深不改**：用户确认他原先没看到「FITS 位深」点开有三档
             （跟随源图 / 16bit / 32bit），现状保持。
          实测（真机解释器 + 真机渲染）：
          - 四种格式的面板高度全部 == 可见行高（FITS/JPG 114、TIFF 174、
            PNG 84），面板底缘都没越过节点框底缘；再切回去也能长回来；
          - 坐标：赋值拆进两行、改一行能拼回一串、清空 → 空串（= 用图里的
            RA/DEC）、只填一段也能用；发给 siril 的三段命令一个字没变；
          - 截图 `_canvas_platesolve.png`（两行坐标）与四张 `_canvas_save_*.png`
            重新出过，逐张确认没有溢出。

阶段二十七：保存图像参数区紧贴标题（v0.9.18）——
          用户口径「保存节点块布局按你推荐的调整」（v0.9.17 结尾我提过的可选项）。
          「保存图像」两侧端口**都不画文字**（端口元组第 5 项都是 False），
          端口那一行 24px 里空空如也 —— 参数区没必要在它下面等着。
          改法：类上声明 `params_tight = True`（与「加载 FITS」「星点解析」
          同一个机制，安全阀会自动放行：确实没端口画字，所以真生效）。
          效果：参数区从"端口行下方"上移到**标题下沿**，节点**每种格式都矮 32px**
          （24 端口行 + 8 留白）：FITS/JPG 186→154、TIFF 246→214、PNG 156→124。
          端口圆点位置不动（仍贴边、与第一行参数并排），连线与命中不受影响。

阶段二十八：保存图像默认落素材目录 + 文件名/前缀合并成一个框（v0.9.19）——
          用户口径：①「这个节点默认保存的位置是素材目录位置」；②「把文件名和
          前缀这两个功能合并起来，像 siril 那样一个输入框解决」。
          ① **默认输出目录**从 `process_files/` 子目录改成**素材目录**（源帧所在
             那一层 = `process_files` 的上一级）—— 与主程序「成品留素材目录」
             的规矩对齐；中间节点的临时产物仍留 `process_files/`。
             唯一出处 `default_output_dir()`：优先从源输入推，其次 `work_dir`
             的上一级，最后退回 `work_dir`。
          ② **取消「前缀」参数**（8 个参数 → 7 个），只留一个「文件名」框。
             留空 → 自动命名 = **源文件主干 + `_out`**（`Light_0001.fit`
             → `Light_0001_out.fit`）；填了 → 按用户写的来（相对路径按素材目录算，
             扩展名一律由「格式」决定）。`OUT_SUFFIX="_out"` 同时保证
             **输出名 ≠ 源名** → **绝不覆盖原始素材**。
          多帧：逐帧 = 源名 + `_out`，也落素材目录；撞名自动加 `_2`/`_3`。
          删掉 `apply_prefix()` / `DEFAULT_PREFIX`（不再需要前缀）。
          节点高度随行数 -1 再降 30px：FITS/JPG 154→**124**、TIFF 214→**184**、
          PNG 124→**94**。

阶段二十九：「保存文件名」改名 + 框里默认 `out_`、命名顺序翻过来（v0.9.20）——
          用户口径：①「『文件名』改成『保存文件名』」；②「输入框里默认
          out_+原始素材名」；③「输出地址是素材目录，不要放到 process_files」。
          ① 参数改名：`文件名` → **`保存文件名`**（值/键随之改变，仍只有一个框）。
          ② 默认值：不再是空串，而是 **`out_`** —— 框里一眼能看到默认会叫什么。
             运行时规则：框里是 `out_`（或留空）→ 自动命名 = **`out_` + 源文件主干**
             （`Light_0001.fit` → `out_Light_0001.fit`）；改成别的 → 按用户写的来
             （相对路径按素材目录算，扩展名仍由「格式」决定）。
             `OUT_SUFFIX="_out"` → **`OUT_PREFIX="out_"`**；多帧同样 `out_` + 源名。
             前缀同样保证**输出名 ≠ 源名** → **绝不覆盖原始素材**。
          ③ 落盘位置**不变**（v0.9.19 已经是素材目录，本轮只是重申）：
             成品落素材目录，中间节点临时产物仍留 `process_files/`。

阶段三十：「保存文件名」框里**只能改前缀**，源素材名由程序补（v0.9.21）——
          用户口径：「如果用户把 out_ 这个前缀改掉，那就按用户改的输出，
          比如用户改成 SS_，下划线后面的原始素材名不要改，用户只能改前缀」。
          经询问确认：① 填的内容不带下划线 → **自动补一个**（`SS` → `SS_`）；
          ② 清空 → **回到默认 `out_`**（保证输出名 ≠ 源名）。
          实现：新增**唯一出处 `prefix_of(ctx)`**（取框内容 → strip → 空则 `out_`
          → 路径分隔符换成 `_` → 末尾没 `_` 就补上）；`output_stem()` 与
          `frame_target()` 都改成 `prefix_of(ctx) + 源名主干`。
          **取消"框里填完整文件名 / 相对路径"的旧能力**（v0.9.20 及以前允许），
          改为**只能改前缀** —— 用户明确要求。因为前缀恒非空、恒以 `_` 结尾，
          输出名一定长于源名主干 → **仍不可能覆盖原始素材**。

阶段三十一：「保存文件名」框里显示灰色提示 `out_` + 素材名（v0.9.22）——
          用户口径：「原素材文件名用什么文字代替一下，光显示一个 out_ 有点奇怪；
          要么就把原始素材的文件名加在下划线后面显示，如果超出输入框长度了就用
          `...` 代替」。
          ① 框的**默认值改为空**（有值时灰色提示是不显示的，这正是"光显示一个
             out_"的由来）；提示写在 `ParamSpec.placeholder = "out_{src}"`，
             `{src}` = 上游素材名。
          ② `NodeItem.upstream_source_name()`：沿输入口找上游节点 → 读它的参数 →
             挑第一个"像素材路径"的值（`_looks_like_source`）→ 取文件名主干。
             **取不到就用「原素材名」四个字兜底**，提示永远不会是半截。
             连线增删时自动重刷（`canvas_scene._refresh_ports_visibility` 里顺带
             调 `NodeItem._sync_param_hints`）。
          ③ 新增 `_HintEdit`（`QLineEdit` 子类）：Qt 自带的占位提示在宽度不够时是
             **直接裁掉右边、不给省略号**，用户要 `...`，所以这里记住原文、按可用
             宽度 `elidedText()`。
             ⚠️ 宽度**由调用方给**（`NODE_W - 2*PAD_X - LABEL_W - ROW_GAP`）——
             不能靠控件自身的 `width()`：proxy 里的控件在真正显示前**不派发
             `resizeEvent`**（实测 `resize()` 后 `placeholderText()` 纹丝不动，
             会算出"框很宽、不用省略"的假结论）。

阶段三十二：修「星点解析」`save` 的扩展名 bug（v0.9.23）——
          **起因**：用户贴了两节点执行日志让"看看有没有问题"（素材名正好是 `.fit`，
          所以没暴露问题）。顺手用真机 siril 1.4.4 实测了 `save` 的扩展名规则：

              save "o.fit"/"o.fits"/"o.fts"  → 原样用（小写才认）
              save "o3" → o3.fit；"o2.tif" → o2.tif.fit；"o6.FITS" → o6.FITS.fit

          旧代码**一律把扩展名剥掉**再交给 siril，于是：
            · 源是小写 `.fit` → `save "stem"` → `stem.fit`，正好覆盖源文件 ✅（碰巧）
            · 源是 `.fits`/`.fts`/大写 `.FIT` → siril 写成**另一个** `stem.fit`，
              **原文件根本没解算**；而引擎拿原文件对账（文件在）→ **判成功**，
              下游拿到的还是没有 WCS 的原图 —— **静默出错**。
          **改法**（只动本节点，引擎一行没改）：新增唯一出处 `save_paths(src)`
          → 返回 `(交给 siril 的名字, 实际落盘路径)`：小写 FITS 后缀 → 两个都是源
          路径（真·就地覆盖）；其它 → 剥掉原后缀交给 siril，实际落盘是 `stem.fit`。
          随后 `output_path` / `ctx.extra["frames"]` 一律改报**真实落盘**的路径，
          名不对时另加一句 `note`（"源名不是小写 FITS 后缀，解算结果另存为 X"）。
          同时把模块文档里「安全性：上游给的是副本」那段**已过期的说法**改成实情：
          v0.9.7 起上游不再产副本 → **就地覆盖碰的就是 J 盘原素材本体**（用户选的）。
          **验证**：`_dev/_check_canvas_star.py` 第 3/4 节改断言 + **新增第 7 节 17 项**
          → **80 → 97 全绿**。

阶段三十三：星点解析的四件收尾（v0.9.24）——
          用户一口气提了四条，逐条对齐后各选了一个口径：
          ① **「中心坐标」框里的"历史数据"其实不是数据，是灰色提示**。提示原文
             `20:58:00 或 314.5（十进制度数）` 装不下、被省略成 `20:58:00…`，
             看着跟上次跑剩的坐标一模一样（真机渲染确认框里值是空串）。
             → 用户选「**去掉提示**」：框里不再放任何灰字，格式说明留在 tooltip。
          ② **日志太啰嗦** → 用户选「只留结果与错误」：新增
             `siril_runner.display_line()/is_noise_line()`，把启动横幅、支持的文件
             类型、色彩管理、`正在运行命令：xxx`、进度百分比、`closing pipes`、
             脚本注释回显等**跑腿行**过滤掉；解算结果、保存了什么文件、失败行全留。
             ⚠️ **拉黑而不是白名单**（白名单会让 siril 换措辞后的新信息被静默吞掉）；
             ⚠️ **只影响显示** —— 判定成败与失败诊断用的仍是**未过滤的原始行**。
          ③ **重复启动 siril** → 用户选「只去掉白启那次」：`load_fits.to_siril_command()`
             恒返回空（不再发那句谁也拿不到的 `load`），改由新增的 `process()` 把
             素材路径直接交给下游。省一次进程启动 + 一次读盘 + 一整个节点的日志。
             ⚠️ 必须覆写 `process()`：本地分支第一顺位是它，不覆写会掉进打桩分支
             （`shutil.copyfile`）凭空多出副本文件。
          ④ **解算完不显示焦距/像素尺寸** → 用户选「**只在节点上显示只读结果**」
             （不写回输入框，避免换素材时旧值被当覆盖值传下去）：
             `BaseNode` 新增钩子 `after_run(ctx, lines, ok)`；「星点解析」从 siril
             日志里抠 `焦距： 162.78 mm` / `像素尺寸： 2.90 µm`（**取最后一条匹配**，
             前面那两行 `使用图像中的…` 是初值不是结果）→ `ctx.extra["result"]`
             → 引擎新信号 `node_result(key, text)` → `NodeItem.set_result_text()`
             在参数区下方画一行只读的「解析结果」。⚠️ 新跑一轮前会先清空这一行。

阶段三十四：架构整改（v0.9.25）——**不改功能，只修结构**：
          ① 修 `WorkflowEngine._commands_for()` 里 `raise NodeFailed(key, …)` 的
             **`key` 未在作用域内**（该函数签名是 `(self, ctx)`，没有 `key`）。
             影响：节点在生成命令阶段抛非 TypeError 异常时，本该给出
             「节点生成命令失败 + 原因」，实际会先炸 `NameError: name 'key' …`，
             **把真正的失败原因盖掉**。修法：签名改为 `_commands_for(self, key, ctx)`，
             调用点同步传 `key`（`key` 在 `_run_node()` 里本来就有）。
          ② 清理各文件的未用导入（静态检查基线，见项目根 `dev.py lint`）。

阶段三十五：首帧预览按节点宽度缩放（v0.9.28，用户口径）——
          用户原话：「下面这个预览图大小尺寸和节点块的大小不怎么符合…
          把展开后的加载的节点块的高度限高放开，导入图片按节点块的宽度缩放，
          节点块高度适配图片的高度」。改法：
          ① `preview_box()` 不再"长边顶上限"，改成**宽恒为节点内容宽 196**
             （`FILE_PREV_FILL_W`）、**高按素材比例现算且不设上限**；
          ② 预览行高随之变成**变量**：`_refresh_preview()` 里
             `prev_row.setFixedHeight(ph)`，并新增句柄 `preview_height` 把它
             交给 `ParamPanel.extra_height()` → 节点总高（两个算高度的函数
             一起改，口径仍是同一处）；
          ③ 行高变化也要通知节点重算（以前只判显隐 —— 那时行高是常量）；
          ④ 索图盒子改成"宽 2×、高 4× 内容宽"（`FILE_PREV_GEN_W/H`），
             竖版素材才有 2 倍超采样；同时把占位图尺寸与盒子解耦
             （`thumbnail_cache.PLACEHOLDER_SIZE`），否则读不到的素材会
             跟着盒子变成竖长条。

阶段三十六：新增真节点「提取 Ha / OIII」+ 引擎支持多产物（v0.9.29）——
          用户需求：「如何把彩色相机拍到的照片提取出 Ha、OIII 两种信号？
          需要哪些操作？设计一个节点块来一次性实现，可以先去看下 siril
          是如何操作的，自己重写代码」。
          ① **算法照 Siril 源码重写**（`src/algos/extraction.c` 的
             `extractHa` / `extractHaOIII`，只读参考、引擎一行未改）：
             Ha = R 光站（1/4 采样）→ Lanczos 放大；OIII = G 原值 + B 按
             「中位数 + MAD」拉齐 + R 位置反距离加权插值（轴向 √2 / 斜角 1）；
             两通道再按 MAD/中位数做亮度匹配（＝脚本末尾那条 PixelMath）。
          ② 新节点 `channel/extract_ha_oiii`（`nodes/channel/`）：
             自动认两种输入 —— 2 维 + BAYERPAT 走原生路径，3 通道成品走
             「R 当 Ha、G/B 组合当 OIII」的近似路径；纯本地 `process()`，
             不调 siril（3840×2160 实测约 0.5 s）。
             参数：Bayer 排列 / Ha 上采样 / 连续谱扣除 / 亮度匹配。
          ③ **引擎支持一个节点出多张图**：`Graph.edges` 每条边多带一个
             **上游输出口序号**（`upstream_edges()`），`produced[key]` 从
             单路径变成列表，`NodeContext` 新增 `set_outputs()`。
             下游连第几个口就拿第几张；口越界时**留空、不退而求其次拿第一张**。
             单产物节点的行为完全不变（op 恒为 0）。
          ④ 通道分类原有的三个占位（分离通道 / 通道合成 / 抽亮度）撤掉 ——
             同分类下真节点与灰占位并存会让用户以为"还有三个没做"。

仍**不做**：拉伸 / 增强 / GraXpert（分类树里占位）；
星点去除 / 星点回贴（占位）；
RBF 背景 / SetiAstro DBE / MGC（占位不可拖，待外部依赖确定）。

⚠️ **多帧在节点之间怎么表达还没有定论**（用户明确"先放一放"）：本阶段只是
把"这轮选中了哪些帧"塞进 `ctx.extra["frames"]` 备好，供下游逐帧处理的节点
（如「保存图像」）取用；**未定义**多帧的输出规范。将来定规范时改这一处。
"""

import os
import sys

# --------------------------------------------------------------------------- #
# 父目录补丁：独立运行时需要能 import 到项目根目录的 ui_metrics / qt_ui_kit
# --------------------------------------------------------------------------- #
# 放在模块最前面（且在 Qt import 之前）——因为没有它，下面的 import 会失败。
# 集成进主程序时，项目根目录本来就在 sys.path 上，这里只是重复添加，无副作用。
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import argparse                                                          # noqa: E402

from PySide6.QtCore import Qt                                           # noqa: E402
from PySide6.QtWidgets import (QHBoxLayout, QVBoxLayout,                  # noqa: E402
                               QWidget)

from canvas_module.ui.canvas_view import CanvasView                      # noqa: E402
from canvas_module.ui.run_bar import RunBar                              # noqa: E402
from canvas_module.ui.toolbox_panel import ToolboxPanel                  # noqa: E402

# 模块版本（与主程序版本号解耦：本模块独立演进，接入主程序时再统一）
__version__ = "0.9.76"

# 页面底色（与画布 `canvas_scene.BG_COLOR` 同值）。
# ⚠️ **必须有**：三个子控件各自铺自己的矩形，但布局缝（spacing / 状态栏上方）
# 没有子控件覆盖，会直接透出宿主窗口的底色 —— 深色主题下 Windows/qfw 给的是
# `#f0f0f0`（白），于是画布右边、底部执行条周围出现一圈白边（v0.9.0 用户报的）。
# 原先「只给子控件上色」的做法不够：父控件自己不画，缝就是白的。
PAGE_BG = "#1e1e1e"


class CanvasPage(QWidget):
    """第四个导航页：后期处理画布。

    主程序只需要实例化本类并挂到导航上，不需要知道内部结构。

    作为页面（而非 QMainWindow）实现，是为了被主程序直接 addWidget 进页面栈；
    独立运行时由 `CanvasMainWindow` 包一层窗口。
    """

    def __init__(self, parent=None, isolated_config=False, siril_path=None):
        super().__init__(parent)
        self.setObjectName("canvasPage")
        # 页面自身铺深色底 —— 盖住布局缝，别让宿主窗口的浅色透出来（见 PAGE_BG 注释）。
        # 用 objectName 选择器（不是直接 setStyleSheet 无选择器），与项目里
        # 「原生控件按 #objectName 上色」的既有做法一致，也不会波及子控件。
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("QWidget#canvasPage { background: %s; }" % PAGE_BG)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # 上半：工具箱（左）+ 画布（右）
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(0)

        # 左：工具箱（固定宽 240，不参与拉伸）
        self.toolbox = ToolboxPanel(self)
        top.addWidget(self.toolbox, 0)

        # 中：画布（吃掉剩余宽度）
        self.view = CanvasView(self)
        top.addWidget(self.view, 1)
        outer.addLayout(top, 1)

        # 底座：执行控制条（运行 / 停止 / 进度 / 日志）
        self.run_bar = RunBar(self)
        outer.addWidget(self.run_bar, 0)

        # 工具箱 → 画布：拖拽出货的唯一连线。
        # 用信号而不是让工具箱直接持有画布，是为了两边可以各自单独测。
        self.toolbox.spec_dropped.connect(self.view.handle_spec_drop)

        # 工具箱 → 页面：流程模板三件事（v0.9.39）。
        # 存盘/套用都要读画布，所以落点在页面；工具箱只管弹框、列表、发信号。
        self.toolbox.template_save_requested.connect(self._on_save_template)
        self.toolbox.template_apply_requested.connect(self._on_apply_template)
        self.toolbox.notice.connect(
            lambda text, kind: self.run_bar.set_summary(text, kind))

        # 画布右键的「跑一次」动作（v0.9.35）：视图只报"用户想在哪个节点上跑"，
        # 具体怎么跑（整段上游 / 只跑自己）由本页面决定。
        self.view.run_node_requested.connect(self.run_single_node)
        self.view.run_to_node_requested.connect(self.run_workflow_to_node)

        # 执行引擎（阶段七）：把画布上的节点排成 DAG 跑起来。
        # 延迟导入 + 容错：引擎依赖未就绪时不该让整个页面打不开。
        self.controller = None
        try:
            from canvas_module.engine import WorkflowController
            self.controller = WorkflowController(
                self.view.scene(), self, siril_path=siril_path)
            self._wire_engine()
        except Exception as e:                  # noqa: BLE001
            self.run_bar.set_summary("执行引擎未就绪：%s" % e, "err")
            self.run_bar.btn_run.setEnabled(False)

        # 记住隔离配置开关，后续阶段（TempManager / 配置读写）会用到；
        # 本阶段暂无落盘行为，只作为状态保留。
        self.isolated_config = bool(isolated_config)

        # 阶段三起画布默认是空的——节点由用户从工具箱拖进来。
        # 这里只把视角对准原点，保证第一个拖进来的节点落在视野中央附近。
        self.view.center_on_origin()

    # ---------------- 流程模板（v0.9.39）---------------- #
    def _on_save_template(self, name, note):
        """工具箱发来「存为模板」→ 读画布、存盘、刷新列表。

        为什么在这里而不在工具箱里：存盘要读**画布上的节点**，而工具箱
        从头到尾不认识画布（与 `spec_dropped` 同一纪律）。

        重名规则（v0.9.45，用户拍板）：撞名就问「覆盖 / 换个名字 / 取消」。
        - 覆盖 → 原地重写那一条，列表里始终只有一条同名模板；
        - 换个名字 → 把起名框再弹一次（预填旧名字，改一个字就行），改完重查；
        - 取消 → 什么都不做。
        以前是自动加序号偷偷并存，列表里会出现两条同名条目，用户分不清
        哪条是刚存的（2026-10-28 反馈的正是这个）。
        """
        from canvas_module.data import workflow_serializer as ws
        from canvas_module.widgets import template_dialog as tdlg

        scene = self.view.scene()
        name = str(name or "").strip()
        note = str(note or "").strip()

        while True:
            hit = ws.find_template_by_name(name)
            if hit is None:
                path, err = ws.save_template(scene, name, note)
                break

            ans = tdlg.ask_overwrite(self, name)
            if ans == "replace":
                # 用户没重填备注时沿用旧备注：覆盖的是流程，不是备注
                path, err = ws.save_template(
                    scene, name, note or hit.get("note") or "",
                    replace_path=hit.get("path"))
                break
            if ans != "rename":
                return                              # 取消：一个字都不动

            got = tdlg.ask_name(self, title="换个名字",
                                hint="已经有叫「%s」的模板了，换一个名字" % name,
                                name=name, with_note=False)
            if not got:
                return
            name = str(got[0] or "").strip()
            if not name:
                return

        if err:
            self.run_bar.set_summary(err, "err")
            return
        self.toolbox.refresh_templates()
        self.run_bar.set_summary("已存为模板：%s" % name, "ok")

    def _on_apply_template(self, data):
        """工具箱发来「套用模板」→ 铺到画布上。

        口径（用户 2026-10-25 定）：**追加，不清空画布上已有的节点**。
        模板内部相对摆布原样保留，整块平移到不压住现有内容的地方。
        """
        from canvas_module.data import workflow_serializer as ws
        scene = self.view.scene()
        was_empty = (scene.node_count() == 0)
        res = ws.apply_template(scene, data)
        if res.get("error"):
            self.run_bar.set_summary(res["error"], "err")
            return

        # 视角怎么跟：空画布 → 适应视图（模板是唯一内容，一上来就全看见）；
        # 已有内容 → **保持当前缩放**，只把新铺的这块挪到屏幕中央。
        # 不跟着适应视图：用户可能已经把画布缩放到适合自己流程的比例，
        # 为一小块新内容把整幅图缩小会很烦。
        rect = res.get("rect")
        if was_empty:
            self.view.fit_view()
        elif rect is not None and not rect.isNull():
            self.view.centerOn(rect.center())

        skipped = res.get("skipped") or []
        msg = "已套用模板：%d 个节点、%d 根连线" % (res.get("added", 0),
                                                 res.get("edges", 0))
        if skipped:
            msg += "（%d 个节点用不上：%s）" % (
                len(skipped), "、".join(skipped[:3]))
        self.run_bar.set_summary(msg, "err" if skipped else "ok")

    # ---------------- 执行引擎接线 ---------------- #
    def _wire_engine(self):
        """把控制条与引擎的状态信号接起来。"""
        ctl = self.controller
        bar = self.run_bar
        bar.run_requested.connect(self.run_workflow)
        bar.stop_requested.connect(self.stop_workflow)
        # 运行按钮右键「全部重跑」：忽略上一轮产物（v0.9.73）
        bar.full_run_requested.connect(lambda: self.run_workflow(force=True))
        bar.set_summary("就绪（拖入节点后点「运行全流程」）")

        # 引擎 → 控制条
        ctl.engine.node_log.connect(bar.append_log)
        ctl.engine.node_started.connect(
            lambda key, name: bar.append_log("▶ %s" % name))
        ctl.engine.progress.connect(bar.set_progress)
        ctl.engine.finished.connect(self._on_engine_finished)
        # 「只读结果」→ 贴在节点上（v0.9.24；目前只有「星点解析」用）
        ctl.engine.node_result.connect(self._on_node_result)
        # 逐帧进度 → 底部日志里一行一文件（v0.9.52）
        ctl.engine.node_step.connect(self._on_node_step)
        # 预览节点跑完 → 把抽稀后的原始数组交给画布，由画布按滑杆现拉伸
        ctl.engine.node_preview.connect(self._on_node_preview)
        # 状态变化 → 刷节点颜色（颜色唯一出处是 node_item.STATUS_COLORS）
        ctl.status.node_changed.connect(self._on_node_status)

    def _on_node_step(self, key, i, total, label, frac, state, note=""):
        """引擎报来一条逐帧进度（v0.9.52）→ 写进底部日志的一行里。

        同一帧只在同一行里跳百分比，这一帧处理完就定格成结果行（见
        `RunBar.step_line`）。和 `_on_node_result` 一样，信号来自工作线程、
        这里在主线程收，所以直接改控件是安全的。
        """
        self.run_bar.step_line(i, total, label, frac, state, note)

    def _on_node_result(self, key, text):
        """引擎报来一行只读结果 → 写到对应节点上（v0.9.24）。

        为什么走信号而不是直接改节点：引擎跑在**工作线程**里，节点是界面对象，
        跨线程直接改会出随机崩。信号从工作线程发出、在**主线程**被收到
        （Qt 自动排队），这就是安全的那条路。
        """
        if self.controller is None:
            return
        node = self.controller.node_of(key)
        setter = getattr(node, "set_result_text", None)
        if callable(setter):
            setter(text)

    def _on_node_preview(self, key, arr):
        """引擎交来一张"待显示的原始小数组" → 交给对应节点画出来（v0.9.33）。

        和 `_on_node_result` 同一条路：引擎在工作线程发信号，这里在主线程收，
        所以 `QPixmap` 的创建是安全的。真正的拉伸发生在节点里
        （`NodeItem._render_preview`），因为它要读节点上的三个滑杆。
        """
        if self.controller is None:
            return
        node = self.controller.node_of(key)
        setter = getattr(node, "set_preview_data", None)
        if callable(setter):
            setter(arr)

    def _on_node_status(self, key, state, message):
        """引擎报状态 → 找到对应节点改颜色。"""
        if self.controller is None:
            return
        node = self.controller.node_of(key)
        if node is not None and hasattr(node, "set_status"):
            node.set_status(state)

    def _on_engine_finished(self, ok, summary):
        """整轮结束：恢复按钮、给一句总结、自动展开日志（失败时）。"""
        bar = self.run_bar
        bar.set_running(False)
        bar.set_summary(summary, "ok" if ok else "err")
        if not ok and not bar.btn_log.isChecked():
            bar.btn_log.setChecked(True)        # 失败时自动把日志摊开

    # ---------------- 供主程序 / 界面调用 ---------------- #
    def run_workflow(self, force=False):
        """开始执行（控制条「运行全流程」）。

        Args:
            force: True = 忽略上一轮产物、从头全部重跑（运行按钮右键菜单）。
                默认 False：参数没变、产物还在的节点直接复用 —— 只改了
                「色彩微调」的饱和度，就不该把前面九个节点重算一遍（v0.9.73）。
        """
        if self.controller is None:
            self.run_bar.set_summary("执行引擎未就绪", "err")
            return False
        if self.controller.is_running():
            return False
        self.run_bar.clear_log()
        self.run_bar.set_summary("执行中…")
        self.run_bar.set_progress(0, 1)
        self.controller.reset_nodes()           # 先把节点刷回灰
        self.run_bar.set_running(True)
        started = self.controller.run(force=force)
        if not started:
            self.run_bar.set_running(False)
            self.run_bar.set_summary("上一轮还没结束", "err")
        return started

    def stop_workflow(self):
        """请求停止（控制条「停止」）。"""
        if self.controller is not None:
            self.controller.cancel()
            self.run_bar.set_summary("正在停止…")

    # ---------------- 右键菜单里的「跑一次」（v0.9.35）---------------- #
    def run_single_node(self, node):
        """只跑这一个节点（右键「单独运行一次」）。"""
        return self._run_scope(node, until=False)

    def run_workflow_to_node(self, node):
        """跑到这个节点为止（右键「运行到此节点块」）。"""
        return self._run_scope(node, until=True)

    def _run_scope(self, node, until):
        """跑一个子范围：`until=True` 连上游一起跑，`False` 只跑它自己。

        与 `run_workflow()` 共用同一套准备动作（清日志、刷灰、置运行态），
        区别只有两点：进入哪个引擎入口、以及**只刷会动到的那些节点**——
        把整张图的节点都刷灰，用户会以为"刚才跑好的结果没了"。
        """
        if self.controller is None:
            self.run_bar.set_summary("执行引擎未就绪", "err")
            return False
        if self.controller.is_running():
            self.run_bar.set_summary("上一轮还没结束，等它跑完再点", "err")
            return False
        key = self.controller.key_of(node)
        if not key:
            self.run_bar.set_summary("找不到这个节点，再点一次试试", "err")
            return False

        what = node.node_name if node is not None else "节点"
        self.run_bar.clear_log()
        self.run_bar.set_summary(("运行到「%s」…" % what) if until
                                 else ("运行「%s」…" % what))
        self.run_bar.set_progress(0, 1)
        self.controller.reset_nodes(
            self.controller.keys_involved(key, until=until))
        self.run_bar.set_running(True)
        started = (self.controller.run_until(key) if until
                   else self.controller.run_one(key))
        if not started:
            self.run_bar.set_running(False)
            self.run_bar.set_summary("上一轮还没结束", "err")
        return started

    # ---------------- 供主程序调用 ---------------- #
    def on_page_enter(self):
        """页面被切到前台时由主程序调用：把焦点给画布，键盘快捷键立即生效。"""
        try:
            self.view.setFocus()
        except Exception:
            pass

    def reset_view(self):
        """重置视图（供主程序工具栏 / 菜单调用）。"""
        self.view.reset_view()

    def fit_view(self):
        """适应视图（供主程序工具栏 / 菜单调用）。"""
        self.view.fit_view()


# --------------------------------------------------------------------------- #
# 独立运行入口
# --------------------------------------------------------------------------- #
def _main(argv=None):
    """独立运行：开一个窗口显示本页。"""
    parser = argparse.ArgumentParser(description="无限画布 · 后期处理模块（开发预览）")
    parser.add_argument("--isolated", action="store_true",
                        help="使用临时配置目录，不污染真实配置")
    args = parser.parse_args(argv)

    # 隔离配置：放在 Qt 之前设置才有效
    if args.isolated:
        import tempfile
        os.environ["ASTRO_FILTER_CONFIG_DIR"] = tempfile.mkdtemp(prefix="canvas_iso_")

    from PySide6.QtWidgets import QApplication
    from qfluentwidgets import setTheme, Theme

    app = QApplication(sys.argv if argv is None else [sys.argv[0]])
    # 本应用只保留深色主题（与主程序一致），不做浅色分支。
    # ⚠️ 两句缺一不可：`setTheme` 只管 qfluentwidgets 的控件（我们基本没用），
    # **原生弹层（右键菜单、提示气泡）看的是 QApplication 调色板** —— 不设它
    # 弹出来还是系统的浅色（v0.9.35 的右键菜单就是这么变白的，v0.9.36 补上）。
    setTheme(Theme.DARK)
    from canvas_module.ui.theme import apply_dark_palette
    apply_dark_palette(app)

    # 复用独立窗口外壳（含底部操作提示）；页面本体是 CanvasPage
    from canvas_module.ui.main_window import CanvasMainWindow
    win = CanvasMainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(_main())
