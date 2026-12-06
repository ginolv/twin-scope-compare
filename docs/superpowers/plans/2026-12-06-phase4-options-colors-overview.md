# 四期(差异概览条 + 选项完备 + 颜色定制)实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 差异概览条(右缘定位条)+ 移动块检测/相似行配对引擎后处理 + BC 截图选项吸收(行内粒度/Tab 空格/递归开关/代码页容忍/文件类型页)+ FR-14-08 颜色定制(三子 tab 取色)。

**Architecture:** 引擎层在 myers 结果上加两段后处理(移动配对/相似行配对,开关参数默认 no-op);颜色在 ViewColors 上加覆盖层(QSettings 逐角色覆盖,folder/image/hex 硬编码色值角色化);概览条为独立 Widget 挂富视图右缘,数据=既有 hunk 列表;选项键面一次扩齐(OPTION_DEFAULTS 单点)。规格:docs/superpowers/specs/2026-12-06-phase4-options-colors-overview-design.md。执行分支 `feature/phase4`(基于 main@7fd4240)。

**Tech Stack:** 既有栈,零新依赖;difflib.SequenceMatcher 可用于相似度(标准库)。

## Global Constraints

- 运行时依赖不变(PySide6/charset-normalizer/numpy/Pygments);core/ 零 Qt 零 pygments;app/ 结构白名单——依赖 lint 双探针强制
- `.venv/Scripts/python.exe -m pytest`(勿加 `-q`,配置已含);offscreen;TDD;ruff clean(select E4/E7/E9/F)
- **全部开关默认态 = 现状行为 no-op 不变量**:detect_moves=True 是唯一默认改行为的项(用户裁决默认开);similar_lines/include_subdirs 改动/inline 粒度/tab 空格/代码页容忍默认值下行为与现状逐位一致
- 不触碰 `.backup/`、`requirements-dev.txt`、用户未提交编辑 `docs/superpowers/specs/2026-12-05-phase1c-cli-launch-args.md`、未跟踪用户文件(options.ini/docs/*.png)
- suite 基线 613;PySide6 6.12 探针适配协议;现实代码优先+申报偏离

---

### Task 1: 引擎后处理——移动块检测 + 相似行配对(core/diff)

**Files:**
- Create: `src/twinscope/core/diff/postprocess.py`
- Modify: `src/twinscope/core/diff/engine.py`(开关参数透传)、`src/twinscope/core/types.py`(行标记)
- Test: `tests/core/test_postprocess.py`

**Interfaces:**
- Produces: `detect_moves(mapping, get_line) -> set[int]`(参数:填充行映射 + 行文本访问器;返回 moved 行号集合——语义:mapping 中 kind=changed 的行内,若替换段左段行序列==某右段行序列则双侧标记;实现=对 hunk 序列做删除段/新增段内容相等贪心配对,每段至多消费一次,按删除段出现顺序);`pair_similar(mapping, get_line, threshold=0.5) -> dict[int, int]`(替换块内左行→右行配对号映射;相似度=SequenceMatcher.ratio+快速拒绝(长度差/公共前缀);未配对行不在 dict);两函数均为**纯后处理**(输入既有 mapping,不改 hunk 结构——moved/配对仅染渲染层,导航统计不变)
- 引擎:`DiffEngine.compare(..., detect_moves: bool = False, similar_pairs: bool = False) -> ...`(现签名后追加 keyword-only 两参;False=零调用 no-op);结果对象携带 `moved: frozenset[int]`(行号,左域)与 `pairs: dict[int, int]`(左行→右行)
- **关键简化裁决**:moved/pairs 不改变 hunk 结构与行对齐(对齐层不动),仅作为渲染标记随结果走——把 spec「相似行按 changed 渲染」落在渲染判定(有 pair 的行强制走行内染色路径),引擎侧零映射改动

- [ ] **Step 1: 失败测试**:`detect_moves`:① 简单移动(左 A B C / 右 B C A→A 段移动)双侧标记 ② 无相等段(全异)空集 ③ 开关关(引擎参 False)moved 空 ④ 多段贪心(两删段一配段,先到先配)⑤ 部分配对(一配一不配)。`pair_similar`:① 相似行配对(编辑距离近)有 pair ② 完全异行无 pair ③ 阈值边界 0.5 上下 ④ 关=空 ⑤ 配对号合法(在替换块行域内)
- [ ] **Step 2: 确认失败 → Step 3: 实现**(后处理独立模块;SequenceMatcher 标准库;O(n²) 限替换块内,大块先按行数截断防护——单块 >2000 行跳过配对并注释)
- [ ] **Step 4: 全套件绿(613 基线)→ Step 5: Commit** `feat(core): 移动块检测与相似行配对(diff后处理)`

---

### Task 2: 扫描扩展——递归开关 + 代码页容忍(core/scan + core/text)

**Files:**
- Modify: `src/twinscope/core/scan/scanner.py`(recursive 参数 + content 模式慢路径)、`src/twinscope/core/text/encoding.py`(如需探测复用入口)
- Test: `tests/core/test_scanner.py` 增补

**Interfaces:**
- Produces: `scan(..., recursive: bool = True)`(False=仅顶层,子目录条目不出现);content 模式判定:`hash 异 → 各自 charset-normalizer 探测解码 → 归一(strip_eol 逐行 list)相等 → SAME`;解码任一失败 → 维持不同。新参数 `ignore_codepage: bool = False`(False=现状逐位一致)
- 消费契约:orchestrator folder 任务透传两参(先加参数默认值,T3 接 UI 键)

- [ ] **Step 1: 失败测试**:① recursive=False 顶层文件在、子目录文件不出现 ② recursive=True 现状回归 ③ 代码页容忍:GBK vs UTF-8 同文(哈希异)→SAME(开)/DIFFERENT(关) ④ 异文仍不同 ⑤ 二进制文件(解码失败)不同 ⑥ 默认参数全量回归与现状一致
- [ ] **Step 2-4: 红→实现→绿**(慢路径仅在哈希异对触发;探测用现有 encoding 模块入口)
- [ ] **Step 5: Commit** `feat(core): 扫描递归开关与代码页容忍判定`

---

### Task 3: 选项键面——比较策略/编辑器组/文件夹/文件类型页(options_dialog)

**Files:**
- Modify: `src/twinscope/gui/options_dialog.py`、OPTION_DEFAULTS
- Test: `tests/gui/test_options.py` 快照同步增补

**Interfaces:**
- OPTION_DEFAULTS 新键(9):`text/detect_moves=True`、`text/similar_lines=False`、`text/inline_granularity="word"`、`text/show_inline=True`、`text/tab_inserts_spaces=False`、`folder/include_subdirs=True`、`folder/ignore_codepage=False`、`filetypes/image_exts="*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff"`、`filetypes/binary_exts="*.bin *.frx"`
- UI:文本视图页「比较策略」组追加 检测移动的区块(默认勾)/匹配相似行的行;新「编辑器」组:行内差异粒度 radio(词级/字符级)+显示行内差异勾选+Tab 键插入空格勾选;文件夹视图页追加 包含子目录/忽略代码页差异;新分类「文件类型」页:两个 QLineEdit(glob 空格分隔)+标签说明
- 快照测试同步(OPTION_DEFAULTS == DEFAULTS)

- [ ] **Step 1: 失败测试**:DEFAULTS 快照 17→26 键/编辑器组控件存在与默认值/radio 互斥/文件类型页读写往返
- [ ] **Step 2-4: 红→实现→绿**(沿既有页构建风格;控制初始化先于 connect——无预览误发不变量)
- [ ] **Step 5: Commit** `feat(gui): 四期选项键面(比较策略/编辑器/文件夹/文件类型)`

---

### Task 4: 颜色角色化 + 覆盖层(theme)

**Files:**
- Modify: `src/twinscope/gui/theme.py`(角色扩展 + 覆盖应用)、`src/twinscope/gui/folder_view.py`、`src/twinscope/gui/image_view.py`(或实际视图文件)、`src/twinscope/gui/hex_view.py`(硬编码色值→ViewColors 角色)
- Test: `tests/gui/test_theme_colors.py`

**Interfaces:**
- 第一步**盘点**(实现者执行,报告留档):grep 三视图全部 QColor("#...")/QColor(字面) 硬编码 → 角色清单(命名 `folder_aggregate`、`image_diff_box`、`hex_diff_fg` 等,稳定英文 snake_case=持久化键)
- Produces: ViewColors 扩展字段;`color_override(role: str) -> str | None`(读 QSettings `appearance/color/<role>`,空=无覆盖);`view_colors(name)` 应用覆盖(覆盖值应用于 resolved 主题对应角色);`text_fits(bg) -> fg`(亮度≥128 取黑否则白——覆盖色上的文字自适应)
- moved 角色:ViewColors 加 `moved: str`(明 "#bcd8f5"/暗 "#2d4a6b",BC 蓝系)

- [ ] **Step 1: 失败测试**:覆盖读写往返/覆盖应用(view_colors 带 override 返回覆盖色)/无覆盖=现状单例逐字段相等/亮度自适应函数矩阵/新角色存在且默认明暗成对
- [ ] **Step 2-4: 红→实现→绿**(frozen dataclass→`dataclasses.replace` 应用覆盖;三视图消费点改读角色——本任务只改色值来源,不改任何绘制逻辑;盘点清单写进报告)
- [ ] **Step 5: Commit** `refactor(gui): 视图色值角色化与覆盖应用层`

---

### Task 5: 颜色定制 UI——外观页三子 tab(options_dialog)

**Files:**
- Modify: `src/twinscope/gui/options_dialog.py`(外观页三子 tab)、`src/twinscope/gui/main_window.py`(确定→广播刷新)
- Test: `tests/gui/test_color_options.py`

**Interfaces:**
- 外观页右侧加 QTabWidget(文件夹视图/文件视图/图片比较):左 QTreeWidget 角色分组列表(比较颜色/文本与界面/图片容差),右「文字色」「背景色」两控件(QComboBox 风格色块预览 + 点击弹 QColorDialog + QLineEdit 十六进制直输);「重置」(单角色清覆盖)/「全部恢复默认」;**预览区**不变——即时生效走既有预览通道
- 写入即调 `color_override` 存 QSettings(预览态),取消→恢复快照回滚(沿选项对话框取消回滚机制);确定→`_apply_options` 广播:全开视图重建 ViewColors(沿 reload 路径);文字色自适应仅在覆盖背景上生效
- 广播面:现有视图实例 `set_colors(colors)`(若视图无此方法,走会话重建路径——实现者按现实申报)

- [ ] **Step 1: 失败测试**:三 tab 存在与角色清单完整(=T4 盘点)/改色→预览色块更新+QSettings 写入/重置单角色/全部恢复/取消回滚无残留/确定后视图刷新(Stub 会话断言 colors 更新)/AC-14-08 场景(改「不同」→红,文件夹+文本视图即时变)
- [ ] **Step 2-4: 红→实现→绿**
- [ ] **Step 5: Commit** `feat(gui): 颜色定制三子页(取色/持久化/即时刷新)`

---

### Task 6: 差异概览条(gui/overview_bar.py)

**Files:**
- Create: `src/twinscope/gui/overview_bar.py`
- Modify: `src/twinscope/gui/text_view.py`(富视图右缘集成)
- Test: `tests/gui/test_overview_bar.py`

**Interfaces:**
- Produces: `OverviewBar(QWidget)`: `set_domain(total_rows: int, hunks: list[tuple[int,int,str]])`(投影行域 hunk(起,末,侧色键 left/right/both))、`set_viewport(first: int, last: int)`、信号 `jump_requested(int)`(点击/拖动行号);宽 14 固定;paintEvent 按 hunk 块比例绘色块(hunk_left/right/both 角色色)+当前视口 sel 色半透明框;鼠标:按下/拖动 → `jump_requested(max(0,min(row,total-1)))` 视口中心对齐由宿主执行
- 富视图集成:两侧各嵌一条(布局最右列追加);滚动/重算/折叠投影变化 → `set_viewport`/`set_domain` 同步;折叠态用投影行域(恒等快速路径=物理行域)

- [ ] **Step 1: 失败测试**:set_domain+grab 冒烟/点击中央→jump 信号行号正确(点击 y→行映射)/拖动连续 jump/视口框位置随 set_viewport/hunk 侧色块几何(行域比例断言)/空文件 no-op
- [ ] **Step 2-4: 红→实现→绿**(性能:仅 O(hunks) 绘制;10 万行文件域只传 hunks 不传行表)
- [ ] **Step 5: Commit** `feat(gui): 差异概览条(右缘定位/点击拖动跳转)`

---

### Task 7: 视图接线——粒度/Tab/移动/相似/下钻路由(gui)

**Files:**
- Modify: `src/twinscope/gui/text_view.py`(InlineSpanCache 粒度+显示开关+概览条宿主联动)、`blank_text_view.py`(Tab 拦截)、`session.py`/`main_window.py`(广播/快照/路由)、`folder_view.py`(下钻路由)
- Test: `tests/gui/test_phase4_wiring.py`(新)+ 增补既有

**Interfaces:**
- 会话快照(创建时):`_session_rules`/会话 params 增 detect_moves/similar_lines/include_subdirs/ignore_codepage 读取(引擎调用点透传)
- 即时广播:`set_inline_options(granularity: str, show: bool)`(沿 set_display_options 广播面;InlineSpanCache 换粒度重建+重绘)/`set_tab_spaces(bool)`(编辑器);`_apply_options` 调用
- 染色:moved 行背景=moved 角色(富视图双栏);有 pair 的替换行强制行内染色路径(pairs 字段透传至渲染)
- 下钻路由(`_on_double`):图片扩展名(fnmatch 命中 image_exts)→ emit `open_image_compare(lp, rp)`(信号接线到 IMAGE 会话直建);二进制扩展名 → statusBar 提示「二进制文件,请用十六进制比较」+不建会话;其余现状
- Tab:`tab_inserts_spaces` 时 Tab 键插 `n=tab_width` 空格(光标处),Shift+Tab 不变

- [ ] **Step 1: 失败测试**:粒度广播(char 模式单字符 span 断言)/显示关=无 inline span/Tab 空格插入与 tab_width 联动/移动行背景断言(选区矩形像素或 fillRect 记录)/相似行强制 inline 路径/下钻三分支(stub 会话/提示断言)/快照四键透传(monkeypatch options→RuleSet/params 断言)
- [ ] **Step 2-4: 红→实现→绿**(每项独立提交粒度不强求,单任务一 commit)
- [ ] **Step 5: Commit** `feat(gui): 四期视图接线(粒度/Tab/移动染色/下钻路由/概览条宿主)`

---

### Task 8: README + 终验收

**Files:**
- Modify: `README.md`
- Test: 全套件 + ruff + 冒烟

**Interfaces:** 无新代码接口

- [ ] **Step 1: README**:功能一览补(概览条/移动块检测/相似行配对/行内粒度/Tab 空格/文件夹递归开关/代码页容忍/文件类型页/颜色定制);非目标更新(算法 combo/CPU 线程/Frhed 裁掉说明;defer 清单);选项段更新
- [ ] **Step 2: 终验收**:全套件绿/ruff 零/offscreen 启动冒烟/launch-arg 六模式(TWINSCOPE_SETTINGS_DIR 守卫)/打包 onedir --icon 构建后清理
- [ ] **Step 3: Commit** `docs: README 四期刷新(概览条/选项完备/颜色定制)`(验收结果入 task-8-report)

---

## Self-Review(写作时已执行)

1. **Spec 覆盖**:spec §2→T6;§3→T1(+T7 染色);§4 键面→T3;§5→T7;§6→T4/T5;§7→T2;§8→T8。无缺口。
2. **占位符**:T4 角色清单「盘点后钉死」=显式委托(代码事实优先,先例:T7 myers 协议);无 TBD。
3. **类型一致性**:detect_moves/pairs 签名 T1 定义 T7 消费;color_override/ViewColors 扩展 T4 定义 T5 消费;set_inline_options T7 定义;概览条接口 T6 内聚。快照键(T3)与透传(T7)键名一致。
