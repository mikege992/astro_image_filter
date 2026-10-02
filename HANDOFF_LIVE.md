# HANDOFF_LIVE.md — 跨对话共享交接板（开工第一份读）

| 项 | 内容 |
|---|---|
| 用途 | 多个 AI 对话**并行改同一目录**时的唯一共享交接面。各对话的 `.workbuddy/memory` 相互隔离（位于各自 `workspace/conv_<id>/` 下），**只有项目目录里的文件是共同可见的** |
| 何时读 | **开工第一件事**：本文件 → `AGENTS.md`（尤其 §9 并行协作约定）→ 动手 |
| 何时写 | **每轮收尾必写**（§9-C9）：补改动行、更新版本号占用、留下要给对方知道的提醒 |
| 当前基线 | v3.0.49（2026-10-02） |
| 维护 | 只**追加 / 改状态**，不删他人条目；失效条目移到 §5 归档 |

---

## 1 版本号占用（取号前必看，配合 §9-C8 双查）

| 号 | 状态 | 占用方 / 主题 |
|---|---|---|
| v3.0.49 | 已提交 `bfe7333` | 封面缩略图落盘 + 绑定项目记录 |
| v3.0.50 | 已提交 `24a0557` | 库首页信息行四项改造 + GPU 条隐藏（信息行对话） |
| v3.0.51 | **空闲，下一可用** | 取号后立刻把本行改为「已占用（未提交）」并写明主题 |
| ~~3.0.45~~ | ✅ 已同步（commit `8b32bb8`） | 发布同步完成：三处 `__version__` 全为 3.0.50（gui / stack 原停在 3.0.45） |

> 取号口径：`max(最近 5 条 commit 里的最大号, 工作区已出现但未提交的号) + 1`。
> 定完**立刻**写 `__version__` + 文件头修订记录 + commit，把号占死，再回来改本表。
> `[文档]` / `[协作]` / `[发布]` 类改动**不占版本号**（本交接板自身即如此），
> 当前下一可用号仍是 **v3.0.51**。

## 2 最近改动（倒序，最新的在上）

| commit | 版本 | 一句话 | 影响文件 |
|---|---|---|---|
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
| 2026-10-02 | 信息行对话 | **`project_model.py` 新增「堆栈结果信息文件」**：常量 `STACK_RESULT_NAME` / `STACK_RESULT_VERSION=1`；函数 `stack_result_path()` `frame_exposure_map()` `stack_integration_seconds()` `save_stack_result()`（.tmp + os.replace 原子写）`load_stack_result()`（mtime 缓存）`new_material_frames()`。**`pipeline_runner.py` 成功分支（`sig_done(ok=True)` 之前）新增 `pm.save_stack_result()` 落盘调用**，try 包裹、失败不影响处理结果。你若要动 pipeline_runner 的收尾逻辑，留意这 19 行（`git show 24a0557 -- pipeline_runner.py`） | 待对方确认 |
| 2026-10-02 | 信息行对话 | **`project_lib_qt.py` 新增公共/内部符号**：`ProjectLibraryPage._sky_type()`（天体分类星表反查）、`self.gpu_card` 引用 + `gpu_card.hide()`（GPU 条隐藏，`_detect_gpu` 入口保留可恢复）；重新 `import catalog as cat`（v3.0.30 曾随概览卡下线，本次只为反查类型）。信息行文案大改：不再有「目标：」「状态：」「总积分」字样 | 待对方确认 |
| 2026-10-02 | 封面落盘对话 | **`project_model.py` 数据结构新增字段**：`cover_file` / `cover_origin` / `cover_error`（`normalize_project` 会补齐，旧 `projects.json` 直接兼容）；新增常量 `COVER_FILE_W=240` `COVER_FILE_H=320` `COVER_FILE_EXT=".jpg"`；新增函数 `safe_filename()` `cover_file_path_for()` `cover_file_valid()` `ensure_cover_dir()` | 待对方确认 |
| 2026-10-02 | 封面落盘对话 | **`auto_cover()` 优先级已重排**：自定义封面 > 成片导出 > 堆栈成品（原来「手动指定」在最末位，会被成片盖住，属行为变更） | 待对方确认 |
| 2026-10-02 | 封面落盘对话 | `project_lib_qt.py` 新增公共符号：`build_cover_file()` / `cover_file_request()` / `cover_file_forget()` / `_read_image_scaled()` | 待对方确认 |
| 2026-10-02 | 交接板对话 | **文档行尾混用**：`AGENTS.md` 是 **LF**，`HANDOFF_PROMPT.md` / `CHANGELOG.md` 是 **CRLF**。改前用 python 探测（`b.count(b'\r\n')`），**别用 `grep -c $'\r$'`**——Git Bash 下该模式退化成只匹配行尾锚，每行都命中、恒为真（实测把纯 LF 的 AGENTS.md 报成 262/262 CRLF，据此写的替换脚本 6 条 FAIL 5 条） | 待对方确认 |

## 4 待办 / 待同步

- [x] **发布同步已完成**（信息行对话，commit `8b32bb8`）：gui / stack `__version__` 3.0.45 → 3.0.50；`启动_GUI.bat` 7 处版本（字节仍 4585 / CRLF 135）；README「当前版本」与 CHANGELOG 覆盖范围对齐；CHANGELOG 补 v3.0.48、v3.0.50 两条；AGENTS §1 当前版本与各模块标注刷新；HANDOFF_PROMPT 版本行全刷新并去掉「发布同步未完成」字样。VERSION_GUARD PASS。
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
