# TwinScope Python 版 · 一期修订 2:启动参数入口(CLI 位置参数建会话)

日期:2026-12-05
状态:用户提出,拆两任务决策已确认(Task 10B 参数入口 / Task 10C 三方三栏视图)
前置:Task 10A 会话模型统一(TEXT_COMPARE file+blank 能力为其依赖)
性质:`2026-12-05-phase1b-session-model-amendment.md` 之后的第二份一期修订

## 1. 用户诉求(原始)

> main 入口接收入参:`twinscope()` / `twinscope(a)` / `twinscope(a,b)` / `twinscope(a,b,c)`,根据 a,b,c 类型自动创建比较会话;a,b,c 必须类型相同,或者参数为空。
> 1) 类型为文件时:根据提供数量自动创建对比会话,最多接收 3 个(三方文件对比);
> 2) 都是文件夹时:暂只支持最多两方文件夹比较,若少一方则允许在 UI 中直接输入或者通过对话框指定。

## 2. 参数语义(Task 10B)

| 参数 | 行为 |
|---|---|
| 无参数 | 现状:启动进首页 |
| 1 个文件 | 直接创建**文本比较会话**:`(file, blank)`——该侧只读预填,另一侧空白可实时输入(blank 可编辑) |
| 2 个文件 | 直接创建**文件比较会话**(TEXT,双真实文件)并立即比较 |
| 3 个文件 | 10B 阶段:消息框「三方文件对比将在后续版本提供」,回首页;10C 落地后改为创建三方会话 |
| 1 个文件夹 | 打开**文件夹 setup 对话框**,预填该侧(默认左),用户补另一侧 |
| 2 个文件夹 | 直接创建文件夹会话并立即比较 |
| 3 个文件夹 | 消息框「文件夹暂仅支持两方对比」,回首页 |
| 类型混合(文件+文件夹) | 消息框「参数类型必须一致」,回首页 |
| 路径不存在 | 消息框「路径不存在: <path>」,回首页 |

- 参数解析为**纯函数**(`parse_launch_args(paths, isfile, isdir) -> LaunchRequest | LaunchError`),文件系统谓词注入,可单测;GUI 层只消费结果。
- 打包 exe 透传:`Twinscope.exe a b`(PyInstaller windowed 下 `sys.argv` 可用);`packaging/launch.py` 无需改动。
- 错误提示 `QMessageBox.critical`,确认后进入首页(应用不退出)。

## 3. 三方文件对比(Task 10C,设计纲要)

- **core**:`core/diff/triple.py`——以 a 为基准,b/c 分别对 a 做 Myers;行对齐以 base 行为锚(每行 id 来自 base∪b∪c 去重池);输出 `TripleDiffResult`(三栏行映射 + b/c 各自的行内差异 span)。
- **gui**:`TripleTextView` 三栏自绘视图(左 a / 中 b / 右 c),垂直同步滚动,染色语义:与基准不同者高亮(左栏为基准原则上无染色;中/右各自行级+行内);差异导航 F7 依序跳 b-vs-a 与 c-vs-a hunk。
- **会话**:`SessionKind.TRIPLE`(两侧能力位沿用 can_diff_nav;can_reload 支持 file 侧重读);入口:main 3 文件参数 + 「文件→新建会话→三方文件比较」菜单项。
- 非目标:三方合并写操作(四期)、base 选择切换。

## 4. 非目标

- 更多参数(4+)、开关式 CLI 选项、无 GUI 纯 CLI 模式(三期 tscope-cli 另立)、文件夹三方对比。
