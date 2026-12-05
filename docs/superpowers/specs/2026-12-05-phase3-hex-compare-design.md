# TwinScope Python 版 · 三期设计:十六进制比较 + 文本忽略策略

日期:2026-12-05
状态:范围决策已确认(hex=P0+P1;**CLI 整体移出**——软件以 GUI 运行为主,FR-13 不实现;忽略策略=追加 §7)
前置:二期已交付并合并 main(dff8c37, 524 tests);本设计为五期规划第三期
参照:C++ PRD FR-05(P0+P1 子集)、FR-03-05/07 子集

## 1. 范围(分期表更新)

- **十六进制比较**:P0 网格 + 差异字节高亮;P1 分组着色/跳转/查找/C 数组复制/尾部差异可视化
- **文本忽略策略**(追加):空白三级/EOL/大小写/空行
- **移出分期**:FR-13 tscope-cli、退出码契约、JSON 报告(用户裁决:软件基于 GUI 运行,打包维持单 Twinscope.exe + 启动参数)
- **defer**:FR-05-03 解析器(PE/ELF/PNG/JPEG/ZIP)、>4GB 宣称、正则忽略行(随五期规则导入导出)、stdin 管道

任务划分(计划阶段细化,预计 6 任务):T1 引擎 hexdiff → T2 hex 视图 → T3 会话接线+入口 → T4 忽略策略规则扩展 → T5 选项 UI+广播 → T6 README+验收。

## 2. 十六进制会话与入口

- `SessionKind.HEX` + `HexSession`(colors, params: l/r 路径):`can_reload=True`(重读两文件重比);只读(FR-05 无编辑要求);不参与编辑态/折叠/显示控制广播(独立视图)
- 入口:首页第五卡(「十六进制比较」,CARDS 追加)+ 新建菜单项;setup 双文件 + 即时校验存在性(红字禁用,沿用 TableSetupDialog 模式)
- 大文件护栏:读入走分块(§3),>200MB 沿用既有确认模式;recents 进(真实文件)

## 3. 引擎(core/hexdiff.py,零 Qt)

- **行级 diff 复用现有 Myers**:文件按 16 字节/行切分,行 bytes 元组经 per-call `_RowIds` 式池 intern,走熔断 diff(3000 上限 + 整块替换回退,triple/table 同源);公共前后缀修剪天然覆盖尾部差异
- **尾部差异可视化数据**:added/removed 行标记起止偏移与字节数(「文件尾部追加 N 字节」/「截断 N 字节」)
- **字节级行内差异**:对齐行内逐字节比较(短行按缺字节处理)→ 字节 span;分组粒度(1/2/4/8)按组聚合判定(组内任一字节异 → 组标差异)
- **分块按需读取**:`HexFileReader`(seek+read;块 64KiB;LRU 块缓存)——全文件不驻内存;差异区与视口附近行按需物化;引擎接口对视图暴露「按行号取行」与「整段 diff 结果」两层

## 4. 视图(gui/hex_view.py,自绘)

- 三段网格:偏移列(8 位 hex)+ hex 列(16 字节,分组宽度 2/5/9/17 字符随分组切换)+ ASCII 边栏(不可打印字符→`.`);视口虚拟化(滚动→按需读块),ViewColors 配色
- 差异高亮:差异行背景(hunk_left/right/both 语义)+ 差异字节/组前景强调
- 跳转偏移(Ctrl+G 对话框,字节偏移→行滚动)、查找(hex 串 `DE AD` / ASCII 串,F3/Shift+F3 循环)、复制为 C 数组(`0x41, 0x42, …`,选区或整行)
- 工具栏/菜单:分组切换(1/2/4/8)、全部展开(尾部差异条);尾部差异以折叠条式标注
- 快捷键沿用差异导航(F7/Shift+F7 差异行)

## 5. 会话接线

- `_create_hex_session`/`_run_hex_session`/`_hex_task`(static,worker 分块+diff)/`_hex_done`/`_hex_failed`(gen+成员守卫,同型);`_rerun_session` HEX 分支
- `_update_action_context`:HEX 会话 act_compare/reload 启用,导航(差异行)/编辑/折叠/显示广播禁用;`_update_action_context` 能力位驱动零改动为验收目标(沿用 TABLE 先例)

## 6. 文本忽略策略(§7 呈现内容,规格化)

- 规则语义:`ignore_whitespace: bool` → `whitespace_mode: compare | trailing | all`;新增 `ignore_eol: bool`(CRLF/LF/CR 行尾归一后比较);`ignore_case`/`ignore_blank_lines` 保留
- 引擎 `normalize_line` 分级归一顺序:eol → whitespace(trailing/all)→ case;空行判定在归一后
- 选项「文本视图」页新增「比较策略」组:空白处理 combo(不忽略/忽略行尾空白/忽略所有空白)、忽略换行符差异、忽略空行(接线既有规则);忽略大小写迁移同组
- 作用语义:全局默认 + 会话创建时 RuleSet 快照(既有模式);显示空白字符(二期)与比较忽略互相独立;**作用范围 = 文本比较会话**(TEXT/TEXT_COMPARE;folder content 模式走哈希不经 normalize,不受影响)
- 与 hex 无交互(hex 按字节比较,无文本归一)
- defer:正则忽略行(五期)

## 7. 测试与验收

1. 引擎:切行/熔断整块回退/尾部差异偏移与长度/分组聚合矩阵(1/2/4/8)/字节 span/HexFileReader LRU 命中与块边界/大文件不驻内存(缓存上限断言)
2. 忽略策略:normalize_line 三级矩阵(空白三级 × EOL × case × 空行)/会话快照/选项广播/与显示控制独立性
3. 视图:网格渲染冒烟(偏移/hex/ASCII 对齐)/跳转/查找(hex+ASCII 循环)/C 数组复制格式/分组切换重渲染/尾部差异条/会话接线(五卡、菜单、F5、动作矩阵、worker 守卫)
4. 验收:全套件绿/ruff 全仓零/README 更新(功能一览+非目标更新:hex 已交付移出、CLI 保持移出)/打包冒烟
