# TwinScope Python 版 · 一期设计:多标签会话框架 + 空白文本 + 图片对比 + 选项对话框

日期:2026-12-05
状态:已与用户逐节确认
前置:核心 MVP 已交付(`docs/superpowers/specs/2026-12-05-twin-scope-compare-py-design.md`);本设计是五期规划的第一期
参照:C++ PRD `twin-scope-compare-cpp/docs/KB261203-product-requirements.md`(FR-01-01/02/07、FR-03-15、FR-06、FR-14-07)

## 1. 分期规划(用户已确认)

| 阶段 | 内容 |
|---|---|
| **一期(本设计)** | 多标签工作区 + 空白文本对比 + 图片对比 + 选项对话框 + 文件对比(剪贴板侧)+ 过滤项入视图菜单 + 工具栏样式切换 + 应用图标 |
| 二期 | 文本行内编辑/复制到对侧/保存(FR-03-09/10)、语法高亮、折叠相同段、表格对比 |
| 三期 | 十六进制视图、tscope-cli 与退出码契约 |
| 四期 | 同步写操作(事务化+dry-run)、报告导出 |
| 五期 | `.tsc` 会话/收藏/模板、规则导入导出、三方合并、VCS 集成、体验项(快捷键/组件颜色/多语言) |

## 2. 一期范围(七项 + 图标)

1. **多标签工作区**(FR-01-01/02/07):每个会话一个 tab;无会话时显示大卡首页;关闭最后一个会话回首页
2. **空白文本对比**(FR-03-15):scratch 临时文件、可键入粘贴、实时 diff、另存为、关闭清理、不进最近列表
3. **图片对比**(FR-06 基础):并排/差异混合、像素差异图、容差 0–255、计数/比例/包围盒、尺寸对齐(左上/居中/缩放适配)
4. **选项对话框**(FR-14-07 子集):启动/外观/文本视图/文件夹视图四类,即时预览 + 持久化 + 取消回滚
5. **文件对比会话**:两侧来源各自可选「文件 | 剪贴板」,剪贴板文本与文件直接比较
6. **过滤项入视图菜单**:相同/差异/仅左/仅右子菜单(替代工具栏过滤按钮组)
7. **工具栏样式切换**:仅图标 / 图标+文字 / 仅文字(视图菜单快捷项 + 选项对话框)
8. **应用图标**:QPainter 程序化绘制双镜图标,运行时 QIcon + 打包 .ico

## 3. 会话与 Tab 框架(架构核心)

```
MainWindow
├── 中央区: QTabWidget(tabsClosable、可移动)
│    ├── 无会话 tab 时显示大卡首页(五张:文件夹比较/文本比较/空白文本/文件对比/图片比较)
│    └── 每会话一个 tab:SessionView 统一接口(widget、标题、能力声明、关闭清理钩子)
├── 菜单/工具栏动作随当前 tab 类型启用/禁用(上/下差异→文本类;过滤→文件夹)
└── 新建入口:点大卡 → 对应 setup QDialog(复用 _path_row)→ 确定后创建会话 tab
```

- `gui/session.py`:`SessionKind` 枚举(FOLDER/TEXT/BLANK_TEXT/FILE_CLIP/IMAGE)、`SessionView` 基类、会话工厂
- 大卡首页独立为 `gui/home.py`;文件夹/文本的 setup 页从 QStackedWidget 改为 QDialog
- 会话标题 = 类型名 + 序号(如「文本比较 3」)

## 4. 各功能设计

### 4.1 空白文本对比(双 QPlainTextEdit 方案,用户已确认)

- `BlankTextView`:左右两个 `QPlainTextEdit`(等宽字体、ViewColors 配色)+ 中央差异统计 + 每侧「另存为…」
- 实时 diff:`textChanged` → 300ms `QTimer` 防抖 → 同步调用 `DiffEngine.compare(str, str)`(草稿量小,毫秒级)→ `ExtraSelection` 行级染背景(仅左红/仅右绿/变更黄)
- scratch 目录 `$TMP/twinscope-scratch/<pid>-<uuid>/{left,right}.txt`;会话关闭删除目录;失败仅状态栏提示
- 不调用 `push_recent`;光标/输入法/撤销由 Qt 原生提供

### 4.2 文件对比(剪贴板侧)

- setup 对话框:左右来源选择器(文件 | 剪贴板),剪贴板侧显示字符数预览;剪贴板为空/非文本 → 红字提示并禁用确定
- 文件侧复用 `load_text_side` 护栏(200MB/二进制探测);剪贴板侧 `QApplication.clipboard().text()` 直接入内存
- 渲染复用 `TextCompareView`;引擎零改动(`compare(str, str)`)

### 4.3 图片对比(numpy,用户已确认)

- `core/image.py`(**numpy,零 Qt**,依赖 lint 允许 numpy):`diff_images(a, b, tolerance, align_mode) -> ImageDiffResult`(差异计数、比例、包围盒、差异掩码);尺寸不同按 左上/居中/缩放适配(canvas 透明填充)
- `app/image_loader.py`:QImage `convertToFormat(RGBA8888)` → `np.frombuffer` → `(H,W,4)`;支持 PNG/JPEG/BMP/GIF(首帧)/WebP/TIFF;SVG 留扩展
- `gui/image_view.py`:模式「并排 / 差异混合」;容差滑杆 0–255 实时重算;信息栏:两侧尺寸/差异像素数/百分比/包围盒;解码在 Worker 线程(沿用 _generation 守卫)
- 大图:> 100MP 先弹确认,解码后长边 > 10000px 降采样

### 4.4 选项对话框(FR-14-07 一期子集)

- 左侧分类:**启动**(恢复上次会话开关)/ **外观**(主题 system/light/dark、等宽字体族+字号 6–48pt、工具栏样式)/ **文本视图**(默认忽略空白、忽略大小写)/ **文件夹视图**(默认比较模式 binary/content、时间容差秒)
- 全部即时预览(改即生效);「确定」持久化 QSettings;「取消」回滚;视图菜单保留主题/工具栏样式快捷切换
- FR-14-08 组件颜色定制不在本期

### 4.5 菜单与工具栏

- 视图菜单新增:「过滤」子菜单(相同/差异/仅左侧/仅右侧,checkable,联动当前文件夹会话;非文件夹会话禁用)、「工具栏样式」子菜单(仅图标/图标+文字/仅文字)
- 工具栏移除过滤按钮组;保留 新建/比较/上一个差异/下一个差异

### 4.6 应用图标

- 概念:圆角方形深蓝底渐变(#1E2A44→#2C3E5C);左右双圆镜片(左青蓝 #4FC3F7、右琥珀 #FFB74D),镜内三条横向文本行,中位一对异色行(左红 #EF5350/右绿 #66BB6A),中间连接带缝隙
- 实现:`gui/app_icon.py` QPainter 多尺寸程序化绘制 QIcon;`tools/gen_icon.py` 产出 256px PNG 与 `assets/twinscope.ico`;PyInstaller 命令加 `--icon assets/twinscope.ico`

## 5. 数据流与并发

```
图片: 选图 → Worker → QImage 解码(app 层) → core/image.diff_images(numpy)
     → ImageDiffResult → ImageView(掩码→QImage 渲染)
空白: 键入 → 300ms 防抖 → 同步 compare → ExtraSelection 高亮
文件对比: setup → 文件侧 load_text_side / 剪贴板侧 clipboard().text() → compare → TextCompareView
```

所有 Worker 沿用代数守卫与僵尸回收;重活(解码/差异计算)不进 UI 线程。

## 6. 错误处理

| 场景 | 行为 |
|---|---|
| 图片解码失败/格式不支持 | 会话内错误占位页,不崩 |
| 图片 > 100MP | 确认对话框;长边 > 10000px 自动降采样 |
| 剪贴板为空/非文本 | setup 内红字提示,禁用确定 |
| scratch 另存为已存在 | 确认覆盖对话框 |
| scratch 清理失败 | 状态栏提示,不阻塞 |

## 7. 测试

1. `core/image.py` 单元测试(numpy):容差边界、计数、包围盒、三种对齐、通道解释
2. 会话框架冒烟:五种会话创建/切换/关闭、关最后回首页、标题
3. 空白文本:防抖重 diff、高亮、另存为、scratch 清理、不进 recents
4. 文件对比:剪贴板侧、文件侧护栏
5. 选项对话框:即时生效 + 持久化 + 取消回滚
6. 视图菜单过滤联动、工具栏样式切换
7. 依赖 lint:`core/` 禁 Qt 但允许 numpy;numpy 仅图片链路

## 8. 约束变更与非目标

- 运行时依赖 2 → 3:新增 `numpy>=1.26`(仅图片链路 import)
- 非目标(后续期):洋葱皮/闪烁对比、缩放/取色、SVG、语法高亮、文件对比行内编辑、`.tsc`、十六进制/表格/三方合并、快捷键自定义、组件颜色定制
