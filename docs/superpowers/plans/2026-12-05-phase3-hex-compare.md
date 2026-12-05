# 三期(十六进制比较 + 文本忽略策略)实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 十六进制比较会话(P0+P1:网格/差异高亮/分组/跳转/查找/C 数组/尾部差异,分块读取)+ 文本忽略策略完备(空白三级 UI 化/EOL 忽略/空行接线)。

**Architecture:** hex 引擎 core/hexdiff.py 复用 myers(行=16 字节,per-call 池,熔断+整块回退)+ HexFileReader(LRU 分块);hex 视图自绘三段网格(偏移/hex/ASCII);忽略策略在既有 RuleSet 四 bool 上做 UI 三级映射 + 新增 ignore_eol。执行分支 `feature/phase3`(基于 main@23a6de7)。

**Tech Stack:** 既有栈,零新依赖。CLI(FR-13)已移出分期(用户裁决 GUI-only)。

## Global Constraints

- 运行时依赖不变(PySide6/charset-normalizer/numpy/Pygments);core/ 零 Qt 零 pygments;app/ 结构白名单(orchestrator/image_loader 限 QtCore+QtGui)——依赖 lint 双探针强制
- `.venv/Scripts/python.exe -m pytest`;offscreen;conftest autouse QSettings 隔离;TDD;ruff clean(全仓零基线)
- PySide6 6.12 探针适配协议;现实代码优先+申报偏离
- 不触碰 `.backup/`、`requirements-dev.txt`、用户未提交的 docs 编辑

---

### Task 1: hex 引擎(core/hexdiff.py + HexFileReader)

**Files:**
- Create: `src/twinscope/core/hexdiff.py`
- Test: `tests/core/test_hexdiff.py`

**Interfaces:**
- Produces: `HexFileReader(path)`:`.size() -> int`、`.read_chunk(offset: int, length: int) -> bytes`(LRU 块缓存 64KiB,缓存上限 ~32 块)、`.close()`;`row_count(size) -> int` = ceil(size/16);`read_row(reader, row) -> bytes`(16 字节,尾部短行);`diff_hex(a_path, b_path, max_d: int = 3000, token=None) -> HexDiffResult`;`HexDiffResult`: `total_rows`(max 两文件行数)、`mapping: list[HexRowMapping]`(HexRowMapping(a: bytes|None, b: bytes|None, a_off: int|None, b_off: int|None, hunk: int, kind: str same|changed|left_only|right_only))、`byte_spans: dict[int, frozenset[int]]`(屏行→差异字节下标集合,changed 行)、`tail: tuple[str, int] | None`(("added"|"removed", 字节数) 仅当一侧在公共尾部后仍有行)、`identical: bool`、`diff_rows: int`;`group_spans(spans: frozenset[int], group: int) -> frozenset[int]`(字节下标→组起点下标聚合);`format_c_array(data: bytes) -> str`
- 语义:行=16 字节;公共前后缀修剪(myers 既有);熔断(3000)返 None → 整块替换回退(mapping=[changed a 全行/b 全行] 两段+尾部);尾部差异:a 行尽 b 仍有 → right_only 连续区,`tail=("added", b_len-a_len)`(反之 removed);None(=填充)的 a_off/b_off 为 None

- [ ] **Step 1: 失败测试 tests/core/test_hexdiff.py**(临时目录构造 bytes 文件对;不 mock reader,走真实 HexFileReader)

矩阵:① 相同小文件 identical;② 单字节差异 mapping changed + byte_spans={4};③ 尾部追加 mapping right_only 连续 + tail=("added", n);④ 尾部截断 removed;⑤ 中段插入(非尾部)→ changed/left_only 组合无 tail;⑥ 大熔断(两侧随机 40k 行,max_d=3000)→ 整块回退不崩且行数守恒;⑦ row_count/read_row 尾部短行;⑧ HexFileReader LRU:同 offset 二次读命中(缓存命中计数暴露或用 read 计数侧通道——reader 加 `reads` 属性计物理读次数);⑨ group_spans({4,5,6,9},4)=={4,8};⑩ format_c_array(b"AB")=="0x41, 0x42";⑪ token 取消抛 CancelledError;⑫ 空文件对(0 字节 vs 有内容 → 全 right_only + tail)

- [ ] **Step 2: 确认失败 → Step 3: 实现**(myers.diff_ids 真形状段计数流;per-call `_RowIds`(tuple 键,table.py 先例);分块读经 reader,行读取聚合块;diff 完成后 mapping 惰性物化行内容——mapping 构建期只记 (a_idx,b_idx),行 bytes 经 reader 按需)

- [ ] **Step 4: 测试通过+全套件绿(495 基线)→ Step 5: Commit** `feat(core): 十六进制差异引擎(行级 myers/分块读取/分组聚合)`

---

### Task 2: hex 视图(gui/hex_view.py 自绘三段网格)

**Files:**
- Create: `src/twinscope/gui/hex_view.py`
- Test: `tests/gui/test_hex_view.py`

**Interfaces:**
- Consumes: Task 1 HexDiffResult/HexFileReader/group_spans/format_c_array;ViewColors
- Produces: `HexCompareView(QWidget)`: `set_result(HexDiffResult)`(持 reader)/`set_group(n: int)`(1/2/4/8,重渲染)/`jump_to_offset(off: int)`、`find_next(query: str, is_hex: bool) -> bool`、`find_prev(...)`、`copy_as_c_array() -> str`、信号 `status_message(str)`;偏移列 8 位、hex 列分组间距、ASCII 边栏(`.` 代不可打印);差异行背景(hunk 色)+差异字节前景强调;滚动=视觉行(Task 5 恒等投影先例:无折叠,`range(total)`,视口虚拟化按需 read_row);Ctrl+G 跳转对话框内聚在 view(`prompt_jump` 由主窗或 view 内 QInputDialog——**view 内聚**,申报即可);查找:把 query 规范为字节序列(hex 串去空格分隔解码/ASCII utf-8),在 mapping 行 bytes 中循环匹配(从当前滚动行起,F3/F7 语义区分)

- [ ] **Step 1: 失败测试**:渲染冒烟(grab 不异常)/set_group 改列宽重渲染/jump_to_offset 滚动(首行偏移断言)/find hex+ASCII 命中与循环/copy C 数组格式/差异行前景色断言(像素扫描沿 T6 先例可选,渲染冒烟+状态断言为主)/短尾行 ASCII 对齐
- [ ] **Step 2-4: 红→实现→绿**(paintEvent 三段绘制;滚动条=行域;读取仅视口±缓冲行——断言 reader.reads 在小滚动后不暴增)
- [ ] **Step 5: Commit** `feat(gui): 十六进制网格视图(三段渲染/跳转查找/C数组/分组)`

---

### Task 3: HEX 会话接线 + 入口

**Files:**
- Modify: `session.py`(SessionKind.HEX + HexSession)、`home.py`(CARDS 第五卡)、`setup_dialogs.py`(HexSetupDialog 双文件即时校验)、`main_window.py`(接线)、`tests/gui/test_text_compare_sources.py`(菜单计数)、`tests/gui/test_table_wiring.py`(若动作矩阵共享)
- Test: `tests/gui/test_hex_wiring.py`

**Interfaces:**
- Produces: `HexSession(colors, params)`(can_reload=True→rerunRequested;can_diff_nav=False;**不进 hex 之外的广播**:set_display_options/set_highlight_enabled 用 hasattr 守卫天然跳过——验收目标 `_update_action_context` 零改动);`HexSetupDialog`(双文件 path_row + 存在性红字禁用)

- [ ] **Step 1: 失败测试**(wiring:五卡存在/菜单 6→7 项/卡→stub 对话框→会话→worker→result/F5 重读/动作矩阵/reload 重读且 reader 重建/recents 推进/text_compare_sources 菜单计数更新 7 项)
- [ ] **Step 2-4: 红→实现→绿**(`_create_hex_session`/`_run_hex_session`/`_hex_task`(static;reader+diff_hex 在 worker 线程)/`_hex_done`/`_hex_failed` 守卫同型;`_rerun_session` HEX 分支;大文件确认沿用 `_table_big_file_confirm` 先例新增 `_hex_big_file_confirm` 200MB)
- [ ] **Step 5: Commit** `feat(gui): 十六进制会话与入口(五卡/菜单/worker接线)`

---

### Task 4: 忽略策略——ignore_eol 规则扩展与三级 UI 映射

**Files:**
- Modify: `src/twinscope/core/rules/ruleset.py`(ignore_eol + normalize_line)、`src/twinscope/gui/session.py`(`_session_rules` 接线)、`src/twinscope/gui/options_dialog.py`(比较策略组)、OPTION_DEFAULTS
- Test: `tests/core/test_ruleset.py` 增补、`tests/gui/test_options.py` 快照同步

**Interfaces:**
- Produces: `RuleSet.ignore_eol: bool = False`;`normalize_line` 顺序:eol(去行尾 \r——linesplit 按 \n 切后 Windows 行尾残留)→ whitespace(all 删全部/折叠去首尾折叠连续)→ case;无任何开关 = 完全 no-op(一期不变量)
- 选项键(零迁移,复用既有):`text/ignore_whitespace`、`text/ignore_all_whitespace`、`text/ignore_case`、`text/ignore_blank_lines`(新默认 False)、`text/ignore_eol`(新默认 False)
- 「文本视图」页「比较策略」组:空白处理 QComboBox(不忽略 → 双 False / 折叠空白 → ignore_whitespace=True+all=False / 删除全部空白 → all=True+whitespace=True)三态映射两 bool;忽略换行符差异 checkbox(text/ignore_eol);忽略空行 checkbox(text/ignore_blank_lines);忽略大小写 checkbox 迁入同组
- `_session_rules`(main_window)接 `ignore_eol`/`ignore_blank_lines`(现只设 whitespace/case——补全四键)

- [ ] **Step 1: 失败测试**:ruleset normalize_line eol 矩阵(ignore_eol=True 时 "abc\r"=="abc";False 时不等)/组合矩阵(whitespace+eol 同时)/选项 combo 三态→两 bool 映射/DEFAULTS 快照/`_session_rules` 四键接线(monkeypatch options 断言 RuleSet 字段)
- [ ] **Step 2-4: 红→实现→绿**(注意:engine.py norm 调用点零改动——normalize_line 内部扩展)
- [ ] **Step 5: Commit** `feat(core): 忽略策略完备(ignore_eol/空行接线/三级空白选项组)`

---

### Task 5: README + 终验收

**Files:**
- Modify: `README.md`、验收命令
- Test: 全套件 + ruff + 冒烟

**Interfaces:** 无新代码接口

- [ ] **Step 1: README**:功能一览加「十六进制比较(偏移/hex/ASCII 网格,差异字节 1/2/4/8 分组高亮,跳转/查找/C 数组复制,尾部增删可视化,分块读取支持大文件)」;文本行补「比较策略:空白三级/换行符差异/大小写/空行」;非目标更新(hex 移出;PE/ELF 解析器、4GB、CLI 已按用户裁决移出分期——非目标列「命令行界面(用户裁决 GUI-only)」);架构段补 core/hexdiff
- [ ] **Step 2: 终验收**:全套件绿(计数)/`ruff check .` 零/offscreen 启动冒烟/launch-arg 六模式冒烟(沿 T8 既有 harness,用 `TWINSCOPE_SETTINGS_DIR` 守卫)/打包冒烟 onedir --icon 构建后清理
- [ ] **Step 3: Commit** `docs: README 三期刷新(十六进制/忽略策略)`(验收结果入 task-6-report)

---

## Self-Review(写作时已执行)

1. **Spec 覆盖**:spec §2/§3→Task 1/2/3;§5→Task 3;§6→Task 4;§7 验收→Task 5;spec §4 视图→Task 2。无缺口。
2. **占位符**:无 TBD;Task 1 Step 3 的"按现实适配"是对 myers 真实签名协议的显式委托(T7 先例)。
3. **类型一致性**:HexDiffResult/HexRowMapping/group_spans/format_c_array 在 T1 定义、T2 消费一致;选项键沿用既有四 bool+两新键,零迁移。
