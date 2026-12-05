# TwinScope Python 版 · 二期设计:文本编辑 + 语法高亮 + 折叠相同段 + 表格对比

日期:2026-12-05
状态:四项范围决策已确认(编辑=模式切换视图 / 高亮=Pygments / 表格=CSV/TSV 子集 / 折叠=真折叠条;积压=并入收尾)
前置:一期已交付并合并 main(83849b7, 326 tests);本设计为五期规划第二期
参照:C++ PRD `twin-scope-compare-cpp/docs/KB261203-product-requirements.md`(FR-03-04/08/09/10、FR-07 子集)

## 1. 范围(7 任务)

1. **Pygments 依赖与高亮引擎**:运行时依赖 3→4;语言检测 + 懒 token 化 + 编辑器 QSyntaxHighlighter 接入
2. **富视图语法染色**:自绘层前景色 span(仅视口可见行)
3. **文本编辑模式**:会话编辑态状态机 + 视图切换 + 未保存拦截
4. **复制到对侧 + 保存**:编辑态 ←→ 复制、保存写回(编码保留)、空白侧另存为
5. **折叠相同段**:富视图真折叠(折叠条 + 映射层折叠态)
6. **表格比较**:CSV/TSV 引擎 + 表格视图 + TABLE 会话与入口
7. **积压收尾**:一期终审 defer 清单 + README + 终验收

非目标(后续期):XLSX/列映射/表格差异导出、查找替换、书签、外部修改自动检测(FR-03-14)、三方合并视图、十六进制。

## 2. 文本编辑模式(FR-03-09/10;决策:模式切换视图)

### 2.1 编辑态状态机

- TEXT / TEXT_COMPARE(富路由会话)新增 `browse ↔ editing` 编辑态;工具栏「编辑」按钮 + **F4** 切换;图片/三方/表格/文件夹不提供(按钮禁用)
- `browse`:现富视图 TextCompareView,只读浏览
- `editing`:切换为 TextEditorView(一期已验证双 QPlainTextEdit 实时 diff 视图)泛化形态——文件侧 `setPlainText(内容)` + `readOnly(False)`(一期为只读预填,本期解锁);300ms 防抖实时重算与 ExtraSelection 染色沿用
- 切换编辑态时不重读文件——两侧文本来源内存副本;回浏览态时若有改动按 §2.3 拦截,放弃则重载磁盘内容刷新富视图

### 2.2 复制到对侧(FR-03-10)

- 仅编辑态提供:工具栏 →/← 按钮 + 快捷键(Ctrl+→ / Ctrl+←)
- 有选区:复制选区文本到对侧**diff 映射的对应位置**(取选区首行在对侧的映射行;该行未映射时取最近已映射邻行的邻近位置);无选区:复制当前行整行(同映射规则)
- 对侧以 QTextCursor 插入;**原生撤销栈覆盖**(撤销恢复原文本与差异状态,AC-03-10);插入后防抖重算照常
- 浏览态富视图不提供(保持只读);尝试时状态栏提示「进入编辑模式(F4)后可复制到对侧」

### 2.3 保存与未保存拦截

- **Ctrl+S / 工具栏保存**:文件侧写回原文件——编码探测结果保留(一期 loader 已存编码)、换行符样式保留;空白侧沿用「另存为…」(已有);粘贴板侧无保存目标 → 状态栏提示「粘贴板侧无保存目标」
- 写回后该侧 dirty 清除、富视图(回浏览态时)重载刷新
- **未保存拦截**:任一侧 dirty 时 ① 关闭该 tab ② F4 切回浏览态 → 确认对话框(保存并继续 / 放弃修改 / 取消);tab 标题加 `●` 前缀标记 dirty
- 撤销栈:QPlainTextEdit 原生(Ctrl+Z/Y);两侧独立

## 3. 语法高亮(FR-03-08;决策:引入 Pygments)

- 运行时依赖 3→4:`Pygments>=2.17`;**仅高亮链路 import**(gui 层;core 不 import——依赖 lint 白名单不变,lint 管 core 不管 gui)
- 语言检测:`core/highlight.py` 检测表**零 pygments 依赖可单测**:扩展名映射表(12 语言:c/cpp/h、java、py、js/ts/tsx/jsx、vue、json、xml、yaml/yml、sql、sh/bash、md;未匹配 → 纯文本);Pygments 仅在取 lexer 时引入(gui 高亮链路)
- 富视图接入:渲染层逐**视口可见行**懒 token 化(`highlight()` 仅对当前视口行集合),token span 前景色叠加现有行级/行内差异染色(前景高亮 + 差异背景可叠加);10MB 文件首屏 ≤400ms 达标由懒化保证
- 编辑器接入:`QSyntaxHighlighter` 子类(文档级增量重染色,Pygments 官方 recipe 模式)
- 配色:明/暗两套 16 色 token→颜色映射表,并入 ViewColors 体系;选项对话框新增「语法高亮」开关(默认开)与主题联动

## 4. 折叠相同段(FR-03-04;决策:真折叠)

- 相同连续段 ≥N 行(默认 3,选项可配 2–20)收拢为单行**折叠条**「⋯ N 行相同 ⋯」;点击折叠条展开该段;工具栏「全部展开 / 全部收起」+ 视图菜单同项
- 映射层:`LineMapping` 增加折叠投影——**行映射保持全量**(导航/复制对侧/行内 span 全按全量行号),折叠仅改变「渲染视口行集合」(全量行 → 可见行序列的过滤 + 折叠条行);滚动/虚拟化按可见行集合工作
- 差异导航(F7)目标行在折叠段内 → 自动展开该段再跳;折叠状态会话内存持,重算 diff 后保持(按行锚重建)
- 编辑态不折叠(编辑器视图无折叠,整文可见)

## 5. 表格比较(FR-07 子集;决策:CSV/TSV + 行/主键对齐)

### 5.1 引擎

- `core/table.py`(纯 stdlib `csv`,零 Qt):`parse_table(path, delimiter, quote, encoding) -> TableData`(行列矩阵 + 表头探测);分隔符 `,`/`\t`/`;` 可选、引号/编码沿用 loader 编码探测
- 对齐:`align_tables(a, b, mode, key_col) -> TableDiffResult`
  - `ROW` 按行序对齐(Myers 行 diff 复用行 id 机制,单元格元组为行单位)
  - `KEY` 按主键列对齐(默认第 1 列,可选;a 有 b 无 → 删除行,a 无 b 有 → 新增行,键冲突取先出现)
  - 单元格级:对齐行内逐列比较 → 每行 differing 列集合;整行新增(绿)/删除(红)/变更(黄)
- 计数:新增/删除/变更行数与变更单元格数

### 5.2 视图与会话

- `gui/table_view.py`:QTableView + 自定义 QAbstractTableModel(单元格背景染色,只读;双栏 QTableView 同步滚动);底部统计栏(新增/删除/变更计数)
- `SessionKind.TABLE`;`TableSession`(can_reload=True——文件侧重读;can_diff_nav=False);Worker 沿用代数守卫;大文件护栏沿用 loader
- 入口:新建菜单「表格比较」+ **首页第四卡**(文件夹/文件/文本/表格);setup:双文件 + 分隔符 + 对齐模式 + 主键列(KEY 模式时)
- 会话内拖放文件 → 该侧重载(沿用);过滤/折叠/编辑不适用

## 6. defer 积压(任务 7 收尾清单,一期终审裁定全部并入)

- 测试 helpers 合并:`_wait_until`(×8)/`FakeWorker`(×2)/`_StubDlg`/`_FakeCombo`(≈6 处)/`_two_files`(×3)→ `tests/gui/helpers.py`
- 依赖 lint 扩展:`src/twinscope/app` 纳入扫描(Qt 禁用 + 三方白名单 + UPWARD 检查)
- ruff 最小配置:`[tool.ruff]` 钉住规则集与基线(现 34 findings,25 可自动修——收尾任务顺手清理)
- 启动参数对话框/critical 移到 `w.show()` 之后;比较按钮编辑器路由给反馈(禁用或状态栏提示)
- 图片视图:TOP_LEFT 假设注释、resizeEvent 重渲染、死信号 `parametersChanged` 清理;`build_app_icon` 别名清理;`test_new_session_menu_four_entries` 改名
- README:功能一览补「内置规则集 / 最近路径记忆」行;新增二期功能(编辑/高亮/折叠/表格);打包文档不变

## 7. 测试与验收

1. `core/table.py`:解析(分隔符/引号/编码/BOM)、两模式对齐矩阵(行序/主键/键冲突/空表/不规则列数)、单元格 diff、计数
2. `core/highlight.py`:扩展名映射矩阵、纯文本回退(零 pygments 依赖可测)
3. 富视图染色:视口懒 token 化(大文件首屏行集合)、前景+差异背景叠加、开关生效
4. 编辑态:状态机切换(F4)、文件侧解锁、dirty 标记、未保存拦截三分支、保存编码/换行保留、粘贴板侧提示
5. 复制对侧:选区/单行、对侧同位插入、撤销恢复、AC-03-10 差异即时刷新
6. 折叠:折叠条渲染/点击展开/全部展开收起/阈值、导航自动展开、重算后状态保持、映射全量不变量
7. 表格:会话创建矩阵(ROW/KEY)、单元格染色、增删行、统计栏、F5 重读、拖放重载
8. 积收尾:ruff 全仓绿(钉住配置)、helpers 合并后全套件绿、lint 扩展后 app/ 违例为零
9. 依赖 lint:pygments 白名单(仅高亮链路 gui 使用,core 禁)

## 8. 约束变更与非目标

- 运行时依赖 3→4:新增 `Pygments>=2.17`(仅高亮链路)
- 性能:语法高亮懒化保证 10MB 首屏;表格比较目标 50MB CSV 秒级(纯 stdlib csv)
- 非目标见 §1;C++ FR-01-07 八卡不照搬(Python 版四卡:文件夹/文件/文本/表格)
