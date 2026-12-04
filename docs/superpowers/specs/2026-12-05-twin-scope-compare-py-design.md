# TwinScope Python 版(PySide6)核心 MVP 设计文档

日期:2026-12-05
状态:已与用户逐节确认
参照:`twin-scope-compare-cpp`(README.md + docs/KB261203-*.md)——本项目是同一产品的 Qt 6 + Python 实现

## 1. 目标与范围

在 `twin-scope-compare-py` 目录用 **PySide6 + Python** 复刻 C++ 版 TwinScope 的核心能力,产出纯 GUI 应用。

**MVP 包含**:

- **文件夹比较视图**:递归扫描 + 同一/差异/仅左/仅右判定 + 树形浏览 + 双击下钻 + 过滤(只比较与浏览,不含任何写操作)
- **文本比较视图**:自绘只读双视图,填充行对齐 + 中央连接带 + 差异染色 + 行内惰性 diff + 大文件虚拟化渲染
- 「打开最近」(QSettings 实现)

**明确非目标**(留扩展点,不实现):同步写操作、Diff3 三方合并、表格/图片/十六进制视图、会话 `.tsc` 格式、报告导出、英文 i18n、语法高亮、行内编辑、块级折叠、CLI。

## 2. 技术选型

| 项 | 选择 | 理由 |
|---|---|---|
| Qt 绑定 | PySide6 ≥ 6.6 | Qt 官方,LGPL,与 C++ 版 API 对应度最高 |
| Python | ≥ 3.11 | dataclass / match 等现代特性 |
| 编码探测 | charset-normalizer | 替代 C++ 的 uchardet,纯 Python |
| 哈希 | hashlib(blake2b) | 替代 xxHash,标准库零依赖 |
| 测试 | pytest | core 无需 Qt 事件循环,毫秒级运行 |
| 打包 | pyproject.toml + src 布局 | 入口 `twinscope = twinscope.gui.main:main` |

运行时第三方依赖**仅两个**:PySide6、charset-normalizer(pytest 为开发依赖,不入运行时)。

## 3. 架构

镜像 C++ 四层结构,但 core 层比 C++ 更严格——**零 Qt 依赖,纯 Python 标准库**:

```
twin-scope-compare-py/
├── pyproject.toml
├── src/twinscope/
│   ├── core/                   # 引擎层:纯标准库,禁 import 任何 Qt 模块
│   │   ├── types.py            # EntryStatus/CompareMode/Hunk/RowMapping/Options/Results(dataclass)
│   │   ├── text/linesplit.py   # 保 EOL 切行(\r\n、末行无换行)
│   │   ├── text/encoding.py    # BOM → charset-normalizer → utf-8 → gbk → latin-1 回退链
│   │   ├── diff/myers.py       # Myers O(ND) + 公共前后缀裁剪 + D 熔断;行→int id 压缩
│   │   ├── diff/engine.py      # DiffEngine.compare → TextDiffResult;行内 span 惰性计算+缓存
│   │   ├── rules/ruleset.py    # RuleSet(内置 default/text/source-code/binary)+ glob→regex
│   │   ├── scan/scanner.py     # FolderScanner:双侧递归 + 相对路径归并对齐 + classifyEntry
│   │   └── hashring.py         # blake2b 分块哈希
│   ├── app/
│   │   └── orchestrator.py     # QThread worker:后台跑 core,进度/取消/结果经信号回 UI 线程
│   └── gui/                    # PySide6 Widgets
│       ├── main_window.py      # 大卡首页 + 路径栏 + QStackedWidget 视图区
│       ├── folder_view.py      # QTreeView + QAbstractItemModel,染色/过滤/下钻
│       ├── text_view.py        # TextCompareView + DiffTextView(QAbstractScrollArea 自绘)
│       ├── gutter.py           # 中央连接带
│       └── theme.py            # 明/暗主题(调色板 + QSS),默认跟随系统
└── tests/
    ├── core/                   # 纯 pytest 单元测试
    ├── gui/                    # QT_QPA_PLATFORM=offscreen 冒烟
    └── test_dependency_lint.py # AST 扫描 core/ 禁 Qt 导入
```

依赖方向:`gui → app → core`,`core` 不反向依赖、不依赖 Qt;由 `test_dependency_lint.py` 强制(对应 C++ 的 `DependencyLint.cmake`)。

## 4. 引擎层设计(对照 C++ tscore)

### 4.1 文本 diff

- **行压缩**:读入后按 `RuleSet` 归一化(忽略空白/大小写选项),dict 缓存将每行分配整数 id;Myers 在整数序列上运行,规避 Python 字符串比较开销(对应 C++ 的 32bit 行哈希技巧)。
- **Myers O(ND)**:公共前后缀裁剪 + `maxEditDistance` 熔断(默认自适应);超熔断则标记为"过大差异块"整块替换。MVP 不实现 Histogram / 锚点分段(留扩展点)。
- **产出 `TextDiffResult`**(对齐 C++ `DiffEngine.h`):`hunks`、`mapping`(填充行对齐的逐屏行映射)、`identical`、`sameLines/diffLines`、`hunkIndexAtRow(row)`、`rowForHunk(i)`。
- **行内 diff**:`inline_spans(left_line, right_line, granularity)` 词/字符级,仅对视口内 Replace 对齐行惰性计算并缓存(对应 `InlineDiffCache`)。
- **填充行映射不变量**:任意输入下 `len(mapping)` 即总屏行数,左右视图共用——这是滚动 1:1 联动与自绘渲染的基础。

### 4.2 切行与编码

- `split_lines(text)`:保 EOL 切行;`\r\n`/`\n`/`\r` 均可;末行无换行符也成行。
- 编码链:BOM(UTF-8/UTF-16)→ charset-normalizer 探测 → 依次尝试 utf-8 → gbk → latin-1(latin-1 永不失败,保证不崩)。

### 4.3 文件夹扫描

- 双侧 `os.scandir` 递归枚举 → 按相对路径归并对齐 → `classifyEntry(l, r, options)`:
  - 模式 `timestamp`(容差默认 2 s)/ `size` / `binary`(大小 + 分块 blake2b)/ `content`(全量哈希)
- `FolderDiffResult.rows`:对齐行(含目录聚合染色——子树含差异则目录行标"含差异")。
- 过滤规则:`RuleSet` 的 include glob / exclude dir glob 只影响判定与扫描范围,不改任何文件。

## 5. GUI 层设计

### 5.1 主窗口

大卡首页(文件夹比较 / 文本比较两卡)→ 选路径 → 比较按钮 → `QStackedWidget` 切到对应视图。菜单/工具栏:新建、比较、上一个/下一个差异、过滤、主题切换。`QSettings` 记忆最近路径与窗口几何。

### 5.2 文件夹视图

单 `QTreeView` + 自定义 `QAbstractItemModel`(数据源 `FolderDiffResult.rows`):列 = 名称 / 左侧 / 右侧 / 结果 / 大小 / 修改时间;按 `EntryStatus` 染色;过滤按钮组(仅左/仅右/差异/相同,仅前端重筛);**双击文件行下钻文本比较**。目录行聚合染色。

### 5.3 文本视图(自绘只读)

`TextCompareView = DiffTextView(左) + CenterGutter + DiffTextView(右)`:

- `DiffTextView(QAbstractScrollArea)`:`paintEvent` 只画视口内可见行——行号栏 + 文本;整行块背景染色(仅左红 / 仅右绿 / 变更黄);行内 span 精细染色。
- **滚动同步**:填充行对齐使左右总屏行数相同,共享同一垂直滚动值即 1:1 联动。
- **连接带**:hunk 之间画连接线,点击跳转对齐。
- **只读选择 + Ctrl+C 复制**(不做编辑/光标/输入法)。
- **键盘**:↑↓ 滚动,F7 / Shift+F7(及 Alt+↓/↑)跳差异,Home/End/PgUp/PgDn。
- 等宽字体(Cascadia Mono → Consolas → 系统回退),按字体 metrics 渲染。

### 5.4 主题

明/暗两套(调色板 + QSS),默认跟随系统,可手动切换。

## 6. 数据流与并发

```
选路径 → CompareWorker(QThread) → FolderScanner.compare → FolderDiffResult
       → 信号回 UI 线程 → FolderView.setModel
       → 双击文件行 → TextWorker → DiffEngine.compare → TextDiffResult → TextCompareView
```

- 所有 core 调用在后台线程;UI 线程零阻塞。
- `CancellationToken` 贯穿扫描与 diff 循环;进度可取消。

## 7. 错误处理

| 场景 | 行为 |
|---|---|
| 根路径不存在 / 无权限 | 路径栏红框 + 状态栏提示,不弹模态窗 |
| 扫描中单文件失败 | 该条目标记「错误」状态,不中断整体 |
| 编码探测失败 | utf-8 → gbk → latin-1 回退,latin-1 兜底 |
| 文本文件 > 200 MB | 弹窗确认后继续或取消 |
| 下钻打开二进制文件 | 文件头探测,提示"二进制文件,文本视图不可用"(MVP 无十六进制视图) |

## 8. 测试与验收

1. **core 单元测试**(纯 pytest):diff 金标准用例(相同/增/删/改/混合/空文件/大重复块/熔断)、切行、glob 规则、`classifyEntry` 四模式、编码链、填充行映射不变量。
2. **GUI 冒烟**(`QT_QPA_PLATFORM=offscreen`):临时目录夹具跑真实文件夹比较断言行数与状态;真实文本比较断言 hunk 数与映射;主窗口创建/视图切换。
3. **依赖 lint 测试**:AST 扫描 `core/` 禁止导入 `PySide6`/`PyQt`。
4. **验收命令**:`pytest` 全绿;offscreen 冒烟退出码 0。

## 9. 里程碑建议(供实现计划参考)

1. 项目骨架 + 依赖 lint + 切行/编码
2. Myers diff 引擎 + 填充行映射 + 单元测试
3. FolderScanner + classifyEntry + 单元测试
4. orchestrator + 主窗口 + 文件夹视图
5. 自绘文本视图 + 连接带 + 差异导航
6. 主题 + 冒烟 + 打磨
