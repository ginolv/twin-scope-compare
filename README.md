# TwinScope 双镜比对(Python 版)

C++ 版 [twin-scope-compare-cpp](../twin-scope-compare-cpp) 的 **PySide6 + Python** 复刻:
多标签会话工作区——**文件夹比较**(只读浏览 + 双击下钻)、**文件/文本比较**(富视图与三源编辑器,
二期加入编辑模式/语法高亮/折叠)、**表格比较**(CSV/TSV)、**图片比较**、**三方文件比较**、
**十六进制比较**(三期加入:字节级网格 + 分块读取),附选项对话框与启动参数。
四期加入:差异概览条(右缘定位)、移动块检测/相似行配对、行内粒度/Tab 空格、
文件夹递归开关/代码页容忍、文件类型页(下钻路由)、颜色定制(三子页取色)。

## 功能一览

| 视图/能力 | 主要能力 |
|---|---|
| **多标签工作区** | 每个会话一个标签页;大卡首页与「文件→新建会话」菜单(文件夹/文件/文本/表格/十六进制/三方/图片);关闭最后会话回首页;文件夹双击文件在新标签下钻,原会话保留 |
| **文件夹比较** | 递归扫描 + 同一/差异/仅左/仅右判定(timestamp/size/binary/content 模式);包含子目录开关(关 = 仅顶层,会话创建时快照,F5 沿用)/忽略代码页差异(仅 content 模式:哈希异时两侧各自探测编码解码后 strip_eol 归一逐行比较;UTF-16 与二进制文件不适用,单文件 16 MB 护栏,超限/解码失败维持不同);过滤入视图菜单(随会话保持);顶部路径条显示左右根地址(拖放换根后即时刷新);目录聚合染色;拖放文件夹重设根目录;F5 重扫;双击下钻按选项「文件类型」页路由:图片扩展名 → 图片比较会话直建,二进制扩展名 → 提示改用十六进制比较(不建会话) |
| **文件比较** | 双真实文件的富视图:填充行对齐 + 中央连接带 + 行级/行内染色;顶部路径条显示左右被比较文件路径;F7/Shift+F7(或 Alt+↓/↑)差异导航;行选择与 Ctrl+C 复制;视口虚拟化渲染;拖放文件换侧重载 |
| **差异概览条** | 富视图双栏右缘各一条(宽 14px):全文件按投影行域比例压缩绘 hunk 色块(左/右/双侧沿用差异配色)+ 当前视口指示框;点击/拖动跳转(视口中心对齐落点行,同步 F7 差异游标);折叠投影行域兼容(落点为折叠条先展开再滚);绘制 O(hunk 数),与文件总行数无关 |
| **移动块 / 相似行配对** | diff 后处理(不改 hunk 结构与差异导航统计):**移动块检测**(默认开)把「删除段 + 新增段行序列完全相等」的段对双侧染 moved 色(BC 蓝),右侧经 move_pairs 双侧段对染色(左右行号撞号安全);**相似行配对**(默认关,BC 同款)在替换块内以 SequenceMatcher ratio ≥ 0.5 贪心配对(单块 > 2000 行整块跳过),配对行按行内差异渲染(以配对行替代位置对齐行评估 span);两开关在选项「文本视图·比较策略」,会话创建时快照 |
| **文本比较** | 每侧来源三选一(文件/粘贴板/空白),对话框默认空白——无需先选文件即可建会话实时输入;双文件 → 富视图;含粘贴板/空白侧 → 双编辑器 300ms 防抖实时 diff;顶部路径条显示两侧来源(文件 = 真实路径,粘贴板 / 空白(临时) 按占位文案,超长 elide 中段 + tooltip 全文,换源即时刷新);空白侧另存为,关闭会话自动清理临时文件;比较策略(选项「文本视图」,会话创建时快照):空白处理三级(不忽略/折叠空白/删除全部空白)、忽略换行符差异、忽略空行、忽略大小写、检测移动的区块(默认开)、匹配相似行的行(默认关) |
| **编辑模式** | F4 进入/退出(富路由文本会话);复制到对侧(工具栏 →/← 或 Ctrl+←/→,按差异映射位置插入,不覆盖对侧原有行);Ctrl+S 保存两侧(探测编码与换行样式保留,混合换行按主流样式归一;读取失败的文件侧拒绝进入编辑/保存);未保存修改三选拦截(保存并继续/放弃/取消,含 tab 与整窗关闭),tab 标题 ● 标记 dirty;Tab 键按选项「Tab 键插入空格」插 n=tab_width 个空格(即时广播;Shift/Ctrl 组合与只读侧走原生行为) |
| **查找/替换** | Ctrl+F / Ctrl+H 非模态查找替换栏(普通/正则表达式 + 大小写开关,F3/Shift+F3 上下循环):富视图按投影行域全文件循环查找(折叠段自动跳过,命中行双侧选中并滚至屏中);编辑器模式在焦点侧查找/替换/全部替换(正则支持 `$n` 捕获组展开,只读侧仅查找);Esc 关栏,切换会话自动收栏,命中/计数报状态栏 |
| **语法高亮** | Pygments:按扩展名检测 12+ 语言(py/js/ts/java/json/xml/yaml/sql/sh/md…);富视图仅对视口可见行懒染色(大文件首屏不卡),编辑器走 QSyntaxHighlighter 文档级增量染色;明暗两套配色,选项可关 |
| **折叠相同段** | 全同段 ≥ N 行(默认 3,选项可调)收拢为折叠条;差异导航/过滤命中自动展开;「全部展开/收起」动作;重算后保持折叠状态 |
| **显示控制** | 空白字符可视化(空格 ·、tab →、行尾 ¶);自动换行(富视图按像素折行、编辑器按宽折行);Tab 宽度 2–8;行内差异粒度 词级/字符级 + 显示行内差异开关(即时广播);随会话即时生效并在选项持久化 |
| **表格比较** | CSV/TSV 双表逐单元格对比:行序对齐(ROW)或主键列对齐(KEY);行种别染色(相同/新增/删除/变更)+ 单元格统计;双表同步滚动;F5 重读;单表超 50 MB 先确认 |
| **十六进制比较** | 双二进制文件字节级对比:三段网格(8 位偏移 / 16 字节 hex 分组列 / ASCII 边栏),差异行背景 + 差异字节前景;字节分组 1/2/4/8 视图菜单切换;Ctrl+G 跳转偏移(十进制 / 0x / …h 十六进制);Ctrl+F 或视图菜单「查找…」输入查询(hex 串 `DE AD` / ASCII 串),F3/Shift+F3 循环;Ctrl+C 复制选区为 C 数组(`0x41, 0x42, …`);尾部追加/截断以标注条可视化,点击跳至差异起点;64 KiB 块 LRU 分块读取,大文件不整体驻内存(任一侧超 200 MB 先确认) |
| **图片比较** | PNG/JPEG/BMP/GIF/WebP/TIFF;并排/差异混合视图;容差 0–255 即时重算;差异计数/包围盒;异尺寸按左上对齐(居中/缩放为引擎预留);超过 100 MP 确认后降采样 |
| **三方文件比较** | 三栏只读视图同步滚动;a(左栏)为基准配对差异;差异导航跨三栏交错推进 |
| **选项** | 选项对话框五类:启动/外观(主题、等宽字体 6–48pt、工具栏样式、语法高亮、折叠阈值、显示控制 + 颜色定制三子页)/文本视图默认(显示项 + 编辑器组:行内差异粒度/显示行内差异/Tab 键插入空格 + 比较策略:空白三级/忽略换行符/忽略空行/忽略大小写/检测移动的区块/匹配相似行的行)/文件夹视图默认(模式/时间容差/包含子目录/忽略代码页差异)/文件类型(图片与二进制扩展名 glob 列表,接管文件夹下钻路由);即时预览,确定持久化,取消回滚 |
| **颜色定制** | 外观页三子 tab(文件夹视图/文件视图/图片比较)覆盖 18 个颜色角色:取色 = 色块按钮弹 QColorDialog + 十六进制直输(经 QColor 校验,非法输入不落盘仅提示);重置单角色 / 全部恢复默认;覆盖色持久化(重启保留,取消回滚);覆盖背景上的文字色按背景亮度自适应(≥128 取深字否则浅字);确定后全开视图即时刷新 |
| **工程** | 明暗主题;工具栏样式切换(仅图标/图标+文字/仅文字);F5 重载、Shift+F5 仅左、Ctrl+F5 仅右;首页与会话内拖放建会话/换源;启动参数 `twinscope a b` / `a b c` 自动建会话;内置规则集(差异判定规则,选项切换不改文件内容);最近路径记忆(对话框下拉与启动恢复);程序化应用图标;PyInstaller 打包 |

## 架构

```
src/twinscope/core   引擎层(纯 Python 标准库 + numpy,禁 Qt 与 pygments——依赖 lint 测试强制)
                     扫描 · Myers diff · 三方 diff(triple.py)· 填充行映射 · 行内差异
                     · diff 后处理(postprocess.py:移动块检测/相似行配对)
                     · 规则 · 编码 · blake2b 哈希 · 图片像素差异(image.py,numpy)
                     · 高亮语言映射(highlight.py,零 pygments 可独立单测)
                     · 表格解析与对齐(table.py,行序/主键)
                     · 十六进制差异(hexdiff.py,行级 Myers/64KiB 块 LRU 分块读取/分组聚合)
src/twinscope/app    应用层:Worker 线程编排(orchestrator)· 文本装载护栏(loader)
                     · 图片解码降采样(image_loader)· 空白侧临时文件(scratch)
                     · 启动参数解析(launch_args)
src/twinscope/gui    界面层(PySide6 Widgets + QAbstractScrollArea 自绘)
                     主窗口/会话抽象 · 文本/表格/图片/三方/十六进制视图 · 空白文本编辑 · 首页
                     · 折叠相同段(folding)· 差异概览条(overview_bar)· 语法高亮(editor_highlighter/配色)
                     · 选项对话框 · 拖放 · 应用图标
tests                单元测试(引擎零 Qt)+ GUI offscreen 冒烟
```

## 环境要求

- Python ≥ 3.11
- 运行时依赖:`PySide6 ≥ 6.6`、`charset-normalizer ≥ 3.3`、`numpy ≥ 1.26`(仅图片比较)、`Pygments ≥ 2.17`(仅语法高亮)

## 安装与运行

```sh
# 方式一:editable 安装(pyproject 声明依赖;dev 附带 pytest/pytest-qt/ruff/pyinstaller)
python -m pip install -e ".[dev]"

# 方式二:requirements 锁定版本,复现当前验证环境
python -m pip install -r requirements.txt          # 生产:仅运行时依赖
python -m pip install -r requirements-dev.txt      # 开发:另含 pytest/pytest-qt/ruff/pyinstaller/ipython
```

## 从源码启动 GUI

```sh
cd twin-scope-compare-py

# 方式一:模块方式直接启动(无需安装入口)
.venv/Scripts/python.exe -m twinscope.gui.main_window

# 方式二:editable 安装后的入口命令(等价,可带 1–3 个路径参数)
python -m pip install -e .
twinscope
```

> Linux/macOS 将 `.venv/Scripts/python.exe` 换成 `.venv/bin/python`;
> 无显示器环境加环境变量 `QT_QPA_PLATFORM=offscreen`。

## 启动参数

位置参数自动建会话(1–3 个,类型须一致);有参数时跳过「恢复上次会话」。

| 启动方式 | 行为 |
|---|---|
| `twinscope a.txt` | 文本比较:a 只读预填左侧,右侧空白可实时输入 |
| `twinscope a.txt b.txt` | 文件比较:双真实文件立即比较 |
| `twinscope a.txt b.txt c.txt` | 三方文件比较:三栏同步滚动,a 为左栏基准 |
| `twinscope dir` | 文件夹 setup:该目录预填一侧,补另一侧后比较 |
| `twinscope dirA dirB` | 文件夹比较:立即扫描 |
| 错误组合(路径不存在 / 超过 3 个 / 文件与文件夹混用) | 弹窗提示,回首页不建会话 |

## 打包 GUI 为可执行程序(PyInstaller)

**推荐:一键脚本 `packaging/build_exe.py`**(在任意目录直接执行,依赖已全收集,产物切换到其他工作目录仍可运行):

```sh
python packaging/build_exe.py                 # 目录模式 → dist/Twinscope/(可执行文件 + 同级 _internal/)
python packaging/build_exe.py onefile --clean # 单文件 → dist/Twinscope-onefile
python packaging/build_exe.py --install /usr/local/bin       # 构建后部署(onedir 部署整目录)
python packaging/build_exe.py onedir --install /usr/lib/twinscope --link /usr/sbin/twinscope
```

脚本会显式收集 `PySide6`/`PySide6-Essentials`(含 Qt 插件与翻译)、`numpy`、`charset-normalizer`、`Pygments` 数据,并带上 `libpython*.so`。

仓库根的 `Makefile` 提供等价快捷方式:`make release`(onedir 正式版)、`make debug`(调试版,保留控制台便于查看报错)、`make test`(offscreen 跑全部测试)、`make clean`(清构建产物与缓存)、`make help`。

**部署注意(常见报错):** 目录模式的产物只在可执行文件所在目录查找 `_internal/` 与 `libpython`——只把 `Twinscope` 拷到 `/usr/sbin` 会报
`Failed to load Python shared library '/usr/sbin/_internal/libpython3.14.so.1.0'`。
必须整目录部署(`exe` 与 `_internal/` 同级),单文件模式则拷一个文件即可;需要 `twinscope` 出现在 PATH 时用符号链接指回真实产物。

打包入口是 `packaging/launch.py`(绝对导入的启动器——PyInstaller 以脚本方式运行入口文件,包内相对导入会失效)。裸命令等价于脚本内部调用的内容:

```sh
.venv/Scripts/python.exe -m pip install -e ".[dev]"   # dev 依赖已含 pyinstaller>=6

# onedir 模式(推荐):产物 dist/Twinscope/Twinscope.exe,整个 dist/Twinscope 目录即绿色版
.venv/Scripts/python.exe -m PyInstaller --noconfirm --windowed --icon assets/twinscope.ico --name Twinscope packaging/launch.py

# onefile 模式:产物 dist/Twinscope-onefile.exe,单文件、启动稍慢
.venv/Scripts/python.exe -m PyInstaller --noconfirm --windowed --onefile --icon assets/twinscope.ico --name Twinscope-onefile packaging/launch.py
```

`--windowed` 隐藏控制台;`--icon assets/twinscope.ico` 提供程序图标(该 ICO 由 `tools/gen_icon.py` 程序化生成,勿手工编辑)。Linux 上把 `--icon` 指向同一个 ICO 同样生效。分发只需拷贝 `dist/Twinscope/` 目录(约 200 MB,含 PySide6 运行时)或单文件产物。构建产生的 `build/`、`dist/`、`*.spec` 已被 gitignore。

## 测试

```sh
python -m pytest                       # 全部测试(引擎无需显示器)
# GUI 冒烟自动运行于 QT_QPA_PLATFORM=offscreen
```

## 注意事项

- **大文件**:文本文件超过 200 MB 会先弹窗确认(三方对比逐侧检查);图片超过 100 MP 亦然(确认后降采样);表格比较单表字节超过 50 MB 亦先确认;十六进制比较任一侧超过 200 MB 亦先确认。扫描与 diff 均在后台线程,可取消。
- **编辑态保存写回真实文件**:F4 编辑文件侧后 Ctrl+S 直接写回磁盘(探测编码保留;换行样式保留,混合换行按主流样式归一,空白侧键入内容原样落盘);粘贴板侧无写回目标(仅提示),空白侧走「另存为」。
- **空白侧临时文件**:文本比较的「空白」侧背后是 `%TEMP%/twinscope-scratch` 下的临时文件,关闭会话(或该侧换源)即自动清理;程序异常退出可能残留,可手动删除整个目录。
- **粘贴板侧是快照**:建会话时对剪贴板取一次快照,之后修改剪贴板不影响已开会话(Shift+F5/Ctrl+F5 重载该侧会重取)。
- **三方对比以 a 为基准**:路径顺序即栏序,a(左栏)= 基准,b(中)、c(右)相对 a 配对差异。
- **有位置参数时跳过「恢复上次会话」**:启动参数路由优先于选项中的「启动时恢复上次会话」。
- **验收冒烟可隔离设置**:设环境变量 `TWINSCOPE_SETTINGS_DIR=<目录>` 后,所有 QSettings(最近路径/主题/选项,含启动时的主题读取)改道 `<目录>/settings.ini`,独立冒烟脚本不再写真实用户配置(Windows 注册表)。
- **文件夹默认比较模式为 binary**:仅比较大小 + 前 64 KiB 快哈希(与 C++ 版一致,大目录秒级);默认模式与时间容差在选项对话框「文件夹视图」中设置,引擎支持 timestamp/size/binary/content 四种模式。
- **二进制文件**:文件夹下钻先按「文件类型」页二进制扩展名路由(命中 → 提示用十六进制比较,不建会话),其余走文本视图时按文件头探测拒入并提示兜底;字节级比较用「十六进制比较」会话(首页第五卡/「文件→新建会话」菜单,双文件 setup)。
- **规则只影响判定**:切换"忽略空白"等选项不修改任何文件内容。忽略策略(空白三级/换行符/空行/大小写)仅作用于文本比较会话(含三方),且在会话创建时快照——改选项只影响之后新建的会话(四期的检测移动的区块/匹配相似行的行/包含子目录/忽略代码页差异同此快照模式);文件夹比较按内容哈希、十六进制比较按字节,均不受忽略策略影响。
- **移动块/相似行是渲染标记**:两者为 diff 后处理,不改变 hunk 结构、行对齐与差异导航统计(移动行 BC 蓝优先于 hunk 色染色,相似配对行按行内差异渲染);相似行配对默认关、移动块检测默认开,均会话创建时快照。
- **颜色覆盖按角色持久化**:颜色定制覆盖色以稳定角色名存 QSettings(`appearance/color/<role>`),不分主题——覆盖应用于当前主题解析后的对应角色,切主题后覆盖仍生效;「重置」清单角色覆盖、「全部恢复默认」清空全部覆盖,取消对话框回滚到打开时快照。
- **非目标(扩展点)**:同步写操作、三方合并写(Diff3)、表格 XLSX/列映射/导出、会话 `.tsc`、报告导出、英文界面、三方文件夹比较、命令行界面(用户裁决 GUI-only,启动参数仅支持 1–3 个路径)、PE/ELF 二进制格式解析、>4 GB 超大文件、对比手段算法选择(四期裁决裁掉:Myers 固定,combo 无实义)、CPU 线程数设置(扫描单线程)、Frhed 式外部编辑器集成、自动重新扫描/保持换行符开关(已有实时防抖与 EOL 保留等价能力)。
- **defer(已知扩展点,四期明确不做)**:快速/二进制比较大小限制(MB)可配、CPU 并行扫描、单词分隔符自定义、布局上下切换、补丁生成。

## 与 C++ 版的对应

| Python | C++ |
|---|---|
| `core/diff/myers.py` + `engine.py` | `src/core/diff/DiffEngine.cpp` + `Myers.cpp` |
| `core/diff/triple.py` | `src/core/merge/Diff3.cpp` + `Diff3.h`(C++ 为合并语义,Python 仅三栏视图对齐) |
| `core/image.py` | `src/core/image/ImageDiff.cpp` + `ImageDiff.h` |
| `core/scan/scanner.py` | `src/core/scan/FolderScanner.cpp` |
| `core/rules/ruleset.py` | `src/core/rules/RuleSet.cpp` + `GlobMatcher.cpp` |
| `core/hexdiff.py` | `src/core/binary/BinaryDiff.cpp` + `BinaryDiff.h` |
| `gui/hex_view.py` | `src/gui/HexCompareWidget.cpp` + `HexCompareWidget.h` |
| `core/text/encoding.py` | `src/core/text/EncodingDetector.cpp`(uchardet → charset-normalizer) |
| `gui/text_view.py` + `gutter.py` | `src/gui/` 自绘文本视图 + `CenterGutter.h` |
| 依赖 lint 测试 | `cmake/DependencyLint.cmake` |

## 许可

仓库暂未附带许可文件;依赖 PySide6(LGPLv3,动态链接)、charset-normalizer、numpy 与 Pygments(BSD),分发前请补齐许可声明。
