# 第五期(同步写操作 + 报告导出 + 追加需求)实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 文件夹同步写操作(copy/mirror/update/delete_orphans×双向,dry-run 预演+四覆盖策略)+ 差异报告导出(folder/text×HTML/文本/JSON/CSV)+ 追加三项(保存备份/路径地址条/查找替换)。

**Architecture:** 同步与报告均为 core 纯模块(plan/apply 与 report 字符串生成,零 Qt),GUI 层 SyncDialog/ExportDialog/FindBar 薄接线;保存备份与路径条为既有组件小增量。规格:docs/superpowers/specs/2026-12-06-phase5-sync-report-design.md。分支 `feature/phase5-sync-report`(基于 main@998b60a)。

**Tech Stack:** 既有栈,零新依赖(csv/json/heapq 标准库;QSvgRenderer 已引入)。

## Global Constraints

- core/ 零 Qt 零 pygments;运行时依赖不变;ruff clean(E4/E7/E9/F);`.venv/Scripts/python.exe -m pytest`(勿加 -q);TDD
- suite 基线 732;不触碰 `.backup/`、`requirements-dev.txt`、用户未提交 docs 编辑、未跟踪用户文件
- 同步是危险操作:**apply 前必须 plan(预演)**;UI 流程强制预演→确认→执行

---

### Task 1: 同步引擎(core/sync.py)

**Files:**
- Create: `src/twinscope/core/sync.py`
- Test: `tests/core/test_sync.py`

**Interfaces:**
- `SyncAction(direction: str, mode: str)`("to_right"/"to_left" × "copy"/"mirror"/"update"/"delete_orphans")
- `SyncOp(kind: str, src: str|None, dst: str, reason: str)`("copy"/"delete";src=None 仅 delete 无源概念→delete dst 即目标文件)
- `SyncPlan(ops: list[SyncOp], counts: dict[str, int])`(counts 按 kind+mode 汇总)
- `plan_sync(left_root: str, right_root: str, rows: list[AlignedRow], action: SyncAction, strategy: str, tolerance_sec: float = 2.0) -> SyncPlan`——纯读零副作用。rows=scanner AlignedRow(实现者核对其真实字段:relpath/is_dir/status/left/right;mtime 缺失则 plan 内 os.path.getmtime 现取,IO 失败按「不可判定→不复制」)
- `apply_sync(plan, token=None, on_progress=None) -> SyncResult(done: list[SyncOp], failed: list[tuple[SyncOp, str]])`:copy=shutil.copy2(父目录不存在则 makedirs);delete=os.remove+空父目录清理至根;backup 策略展开为前置 SyncOp(kind="copy", src=dst, dst=dst+".bak")于 plan 阶段(预演可见,AC-10-01)
- **plan 语义矩阵**:以 to_right 为例(镜像对称):
  - copy:LEFT_ONLY 文件/目录(目录→递归展开全部文件)+DIFFERENT 文件;SAME/RIGHT_ONLY 不动。DIFFERENT 按 strategy:overwrite→copy;skip→不产 op;newer→源 mtime 严格新于目标+tolerance 才 copy(目标缺失恒 copy);backup→先 backup op(目标→目标+".bak")再 copy
  - mirror:copy 全部 + RIGHT_ONLY 文件→delete op(策略不作用于删除)
  - update:LEFT_ONLY→copy;DIFFERENT→newer 判定(strategy 中 skip/backup 仍生效,overwrite 无附加)
  - delete_orphans:仅 RIGHT_ONLY 文件→delete
- **测试矩阵(先红)**:四动作×方向对称/LEFT_ONLY 目录树展开/mirror 删除列全(AC-10-01)/四策略(DIFFERENT 行为差异)/update 容差内不复制/plan 零副作用(临时树快照前后一致)/apply 复制内容+copy2 mtime 保留/delete+空目录清理/backup 产 .bak/失败收集(目标只读文件)/token 取消中止/on_progress 计数

- [ ] Step 1 失败测试 → Step 2 确认红 → Step 3 实现 → Step 4 全套件绿(732 基线)→ Step 5 Commit `feat(core): 文件夹同步引擎(plan/apply/四动作四策略)`

---

### Task 2: 同步 GUI(SyncDialog + folder 视图接线)

**Files:**
- Create: `src/twinscope/gui/sync_dialog.py`
- Modify: `src/twinscope/gui/main_window.py`(视图菜单「同步」子菜单 8 项,FolderSession 门控)
- Test: `tests/gui/test_sync_dialog.py`

**Interfaces:**
- `SyncDialog(folder_view_or_session, action: SyncAction, parent)`:顶部动作摘要 QLabel + 覆盖策略 QComboBox(覆盖/跳过/较新才覆盖/重命名备份,默认覆盖)+ 预演 QTreeWidget(kind/路径/reason;copy 蓝/delete 红行色)+「执行」QPushButton;执行→worker(沿既有 Worker 先例)apply(on_progress→QProgressBar 按 op 计数,取消按钮→token.cancel());完成→汇总标签(完成 N 失败 M)+失败项列表;关闭后由主窗触发 F5 重扫
- 视图菜单「同步」:8 项(复制到右侧/左侧、镜像到右侧/左侧、仅更新到右侧/左侧、删除右侧孤儿/左侧孤儿),仅 FolderSession 启用(_update_action_context 门控);触发→SyncDialog
- **测试(先红)**:菜单 8 项存在与门控(非 folder 会话禁用)/对话框预演行数=plan.ops/策略切换影响 plan/执行后文件树变化(stub 或真 apply)/取消路径/失败项展示

- [ ] Step 1-4 TDD → Step 5 Commit `feat(gui): 同步预演对话框与文件夹同步接线`

---

### Task 3: 报告引擎(core/report.py)

**Files:**
- Create: `src/twinscope/core/report.py`
- Test: `tests/core/test_report.py`

**Interfaces:**
- `folder_report(rows: list[AlignedRow], left_root: str, right_root: str, fmt: str, rules_name: str = "") -> str`(fmt: "html"/"text"/"json"/"csv")
- `text_report(result: TextDiffResult, left_path: str, right_path: str, fmt: str, embed: bool = True, rules_name: str = "") -> str`
- **报告头**(FR-11-02,四格式同构):generated_at(ISO 时间)/left/right/rules_name/tool_version(importlib.metadata.version("twinscope") 失败→"dev")/summary(四动作 counts 或差异统计)
- folder:HTML=状态色表格(相同/不同/仅左/仅右)+汇总;CSV=relpath,status,size,mtime 列(csv 模块 StringIO);JSON={header,summary,rows:[{relpath,status,...}]};text=对齐清单
- text:差异块列表(hunk 序号/行号范围;embed=True 含行内容 HTML `<details>` 折叠块+语义色;embed=False 仅统计——FR-11-03);text/JSON/CSV 同构
- **测试矩阵(先红)**:四格式×folder(状态行齐全/汇总正确)/四格式×text(hunk 统计;embed=True 含内容,embed=False 零内容仅行号)/头信息五字段/tool_version 回退/HTML details 标记存在

- [ ] Step 1-4 TDD → Step 5 Commit `feat(core): 差异报告生成器(folder/text×四格式)`

---

### Task 4: 导出 GUI(菜单 + ExportDialog)

**Files:**
- Create: `src/twinscope/gui/export_dialog.py`
- Modify: `src/twinscope/gui/main_window.py`(「文件→导出报告…」;能力门控)
- Test: `tests/gui/test_export_dialog.py`

**Interfaces:**
- `ExportDialog(kind: "folder"|"text", gather: Callable[[], dict], parent)`:格式 QComboBox(HTML/纯文本/JSON/CSV)+ 文本会话「包含差异内容」QCheckBox(默认勾;folder 隐藏)+ 路径 QFileDialog(getSaveFileName 按格式默认扩展名);确定→gather() 取数据→写 UTF-8→accepted
- 主窗 `_export_report`:folder 会话→folder_report(left_root/right_root 来自 session.result);TEXT/TEXT_COMPARE→text_report(路径=侧来源 value);table/image/hex/triple 禁用+状态栏提示「该会话类型暂不支持导出报告」(_update_action_context 门控 `act_export`)
- **测试(先红)**:菜单项存在与门控矩阵/对话框格式切换默认扩展名/导出 folder→文件内容含 relpath/导出 text embed 开关生效/取消不写文件

- [ ] Step 1-4 TDD → Step 5 Commit `feat(gui): 导出报告对话框与会话门控`

---

### Task 5: 保存备份(追加需求 1)

**Files:**
- Modify: `src/twinscope/gui/session.py`(save_side file 分支)、`src/twinscope/gui/options_dialog.py`+OPTION_DEFAULTS(编辑器组加 2 控件)
- Test: `tests/core/test_sync.py` 或独立 `tests/gui/test_backup.py` + test_options 快照

**Interfaces:**
- 新键(25→27):`editor/backup_on_save=True`、`editor/backup_suffix=".bak"`(`{timestamp}` 占位 → `strftime("%Y%m%d-%H%M%S")`,可自定义如 `".{timestamp}.bak"`)
- save_side file 写回路径:写前若 backup_on_save 且目标存在→`shutil.copy2(path, path+suffix_expanded)`;备份失败→该侧保存 failed(保护原文件,不静默丢备份);blank 另存为/clipboard 不涉及
- 选项 UI:文本视图「编辑器」组:保存时备份原文件(默认勾)+备份后缀 QLineEdit(tooltip 说明 {timestamp} 占位)
- **测试(先红)**:保存后 .bak 存在且内容=旧内容/{timestamp} 展开/backup_on_save=False 不产/备份目录不可写→保存 failed/快照 27 键

- [ ] Step 1-4 TDD → Step 5 Commit `feat(core): 保存写回备份(可配置后缀与时间戳占位)`

---

### Task 6: 路径地址条(追加需求 2)

**Files:**
- Modify: `src/twinscope/gui/text_view.py`(TextCompareView)、`folder_view.py`、`triple` 视图(三方容器,实现者定位真实类名);`session.py`(调用点)
- Test: `tests/gui/test_path_bars.py`

**Interfaces:**
- 各容器顶部 header 行:QLabel×2/3(QElidedLabel 语义=elideRight+setToolTip 全文;gutter_bg 底色随主题)
- `set_paths(*paths: str)` 通用签名:TextCompareView/FolderView 两参、Triple 三参;非 file 来源描述:「粘贴板」/「空白(临时)」(会话层传 SideSource.kind 映射)
- 调用点:会话 _build_view 与换源/set_result(folder left_root/right_root)后;富路由↔编辑路由切换均覆盖
- **测试(先红)**:文本会话双 file 路径显示/粘贴板侧显示「粘贴板」/换源刷新/folder set_result 后显示双根/triple 三路径

- [ ] Step 1-4 TDD → Step 5 Commit `feat(gui): 比较视图路径地址条(双栏/三栏/文件夹)`

---

### Task 7: 查找替换(追加需求 3)

**Files:**
- Create: `src/twinscope/gui/find_bar.py`
- Modify: `src/twinscope/gui/text_view.py`(TextCompareView 宿主)、`blank_text_view.py`(TextEditorView 宿主)、`session.py`/`main_window.py`(快捷键 Ctrl+F/Ctrl+H 接线;hex 不动)
- Test: `tests/gui/test_find_replace.py`

**Interfaces:**
- `FindBar(QWidget)`:QLineEdit+QCheckBox 正则+QCheckBox 大小写+上一个/下一个(+编辑器模式追加 替换输入/替换/全部替换 按钮)+关闭;信号 `find(dir: int, query: str, regex: bool, case: bool)`、`replace_all(query, repl, regex, case)`;Esc 关闭
- 富路由(TextCompareView):Ctrl+F 显示查找栏;匹配=从当前 first_row 起按投影行域对左侧行(strip_eol)匹配,循环;命中→scroll_to_row+select_rows(row,row)+状态「找到于行 N」;未找到状态提示
- 编辑器路由(TextEditorView):Ctrl+F 查找/Ctrl+H 替换;作用焦点侧 QTextDocument(普通=QTextDocument.find 字面 Flags;regex=QRegularExpression 循环);全部替换=循环替换计数;逐个=find+光标选中(再按替换)
- 快捷键接线:富路由 Ctrl+F;编辑路由 Ctrl+F/Ctrl+H(不与既有 Ctrl+←/→ 冲突)
- **测试(先红)**:富视图查找命中跳转+选区/regex 命中(`a.c`)/大小写开关/循环回绕/未找到提示/编辑器查找选中/全部替换计数与内容/regex 替换(捕获组可 defer)/Esc 关闭

- [ ] Step 1-4 TDD → Step 5 Commit `feat(gui): 查找替换栏(普通/regex;富视图查找+编辑器替换)`

---

### Task 8: 语法高亮语言选择 + Shebang(追加需求 4)

**Files:**
- Modify: `src/twinscope/core/highlight.py`(映射扩展+detect_shebang/detect_language_auto)、`src/twinscope/gui/session.py`(manual_lang 覆盖)、`src/twinscope/gui/main_window.py`(视图菜单「语法高亮语言」子菜单)
- Test: `tests/core/test_highlight.py` 增补 + `tests/gui/test_highlight_view.py` 增补

**Interfaces:**
- `EXT_MAP` 扩展(核对 Pygments 实际可用 lexer 名,逐一 get_lexer_by_name 验证;不可用→映射 None 并留档):C(.c/.h)/C++(.cpp/.cc/.cxx/.hpp)/C#(.cs)/Java/JS(.js/.mjs/.cjs)/TS(.ts/.tsx)/Vue(.vue)/Go/HTML(.html/.htm)/XML(.xml)/JSON/YAML(.yaml/.yml)/Shell(.sh/.bash/.zsh)/Python(.py/.pyw)/Perl(.pl/.pm)/PHP/PowerShell(.ps1/.psm1)/Batch(.bat/.cmd)/Ruby(.rb)/Rust(.rs)/SQL/Basic(.bas/.vb/.vbs)/ASP(.asp/.aspx)
- `detect_shebang(first_line: str) -> str|None`:解释器名→语言(python3/python→python;bash/sh/zsh→bash;perl;php;ruby;node→javascript;pwsh/powershell→powershell)
- `detect_language_auto(path: str) -> str|None`:扩展名命中→用之;未命中→读前 4KB 首行 Shebang;两者皆无→None(会话构造期小 IO 可接受)
- `TextCompareSession.manual_lang: str | None | "auto"`(默认 "auto");`set_manual_lang(lang)` 即时重染当前视图(视图菜单选择);_apply_languages:manual 非 auto→直接用;auto→detect_language_auto
- 视图菜单「语法高亮语言」子菜单:自动/关闭 + 语言列表(勾选态随当前会话同步;仅当前会话)
- **测试矩阵(先红)**:新后缀映射抽查(CS/Go/Rust/Batch/PowerShell/Vue)/Shebang(#!python/bash/perl/node;扩展名优先;无扩展名脚本)/auto 组合/manual 覆盖即时生效/菜单勾选态同步

- [ ] Step 1-4 TDD → Step 5 Commit `feat(core): 语法高亮映射扩展与 Shebang 自动检测+会话级手动选择`

---

### Task 9: 标签页管理(追加需求 5)

**Files:**
- Modify: `src/twinscope/gui/main_window.py`(文件菜单「关闭」组+tab 右键菜单+批量关闭辅助)
- Test: `tests/gui/test_tab_management.py`

**Interfaces:**
- 动作:关闭当前(Ctrl+W)/关闭其它/关闭全部/关闭左侧/关闭右侧(菜单+tab contextMenu);批量关闭按索引序逐个走 _close_session(脏会话 _confirm_discard;用户取消即中止剩余——**取消语义=保留当前及之后所有未关标签**)
- `close_tabs_except(keep_idx)`/`close_all_tabs()`/`close_tabs_range(range)` 辅助(均复用 _close_session 逐个路径,保证 dirty/cleanup 一致)
- **测试矩阵(先红)**:关闭其它(保留当前)/关闭全部(含脏会话确认流:stub Save 放行全关/cancel 中止)/关闭左侧与右侧/空会话栈回首页/右键菜单存在

- [ ] Step 1-4 TDD → Step 5 Commit `feat(gui): 标签页管理(关闭其它/全部/左/右+右键菜单)`

---

### Task 10: README + 终验收

**Files:**
- Modify: `README.md`
- Test: 全套件 + ruff + 冒烟

**Interfaces:** 无新代码接口

- [ ] Step 1 README:功能一览补(文件夹同步/报告导出/保存备份/路径地址条/查找替换/语法高亮语言选择与 Shebang/标签管理);非目标更新
- [ ] Step 2 终验收:全套件绿/ruff 零/offscreen 启动冒烟/六模式(TWINSCOPE_SETTINGS_DIR)/打包 onedir --icon 构建后清理
- [ ] Step 3 Commit `docs: README 五期刷新`(验收入 task-10-report)

---

## Self-Review(写作时已执行)

1. **Spec 覆盖**:§2→T1/T2;§4→T3/T4;§8-1→T5;§8-2→T6;§8-3→T7;§8-4→T8;§8-5→T9;§6 验收→T10。无缺口。
2. **占位符**:T1「AlignedRow 真实字段核对」、T8「Pygments lexer 可用性逐一核对」=显式现实核对委托(先例:myers 协议);无 TBD。
3. **类型一致性**:SyncOp/SyncPlan/SyncResult T1 定义 T2 消费;FindBar 信号 T7 内聚;set_paths T6 内聚;manual_lang T8 定义与 _apply_languages 一致。
