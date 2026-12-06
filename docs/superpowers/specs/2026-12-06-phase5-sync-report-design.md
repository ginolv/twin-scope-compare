# TwinScope Python 版 · 第五期设计:文件夹同步写操作 + 差异报告导出(+追加需求)

日期:2026-12-06(追加需求 2026-12-07)
状态:范围已确认(四动作全量/四覆盖策略/folder+text×四格式;追加三项见 §8)
前置:main@998b60a(732 tests);参照 C++ PRD FR-10(P1 子集,05 日志导出 P2 不做)、FR-11(01/02/03,04 PDF defer)、FR-03-12 部分(查找替换)
分支:`feature/phase5-sync-report`

## 1. 范围

- **同步写操作**(FR-10):文件夹比较会话内,四动作×双方向 + dry-run 预演确认 + 四覆盖策略 + 执行进度/取消/失败汇总
- **报告导出**(FR-11):文件夹(状态清单)与文本(差异内容)两类会话;HTML/纯文本/JSON/CSV 四格式;报告头;文本报告内嵌内容开关
- **追加需求**(§8):保存备份 / 路径地址条 / 查找替换(regex+普通)
- **不做**(明确):操作日志导出(P2)、PDF(P3)、其余会话类型报告、stdin/CLI

## 2. 同步引擎(core/sync.py,零 Qt)

- **动作模型**:`SyncAction(direction: "to_right"|"to_left", mode: "copy"|"mirror"|"update"|"delete_orphans")`——四动作×双向=8 组合:
  - copy:源侧文件复制到目标(目标缺失或内容不同;目标孤儿不动)
  - mirror:copy 之上,**删除目标侧孤儿文件**(目标=源的完整镜像)
  - update:仅复制源侧**较新**文件(mtime 严格新于目标;容差用文件夹选项 tolerance_sec)
  - delete_orphans:仅删除目标侧孤儿文件
- **计划/执行分离(AC-10-02)**:`plan_sync(left_root, right_root, rows, action, strategy) -> SyncPlan` 纯读预演(零副作用);`SyncPlan.ops: list[SyncOp(kind: copy|delete, src: str|None, dst: str, reason: str)]` + counts 汇总;`apply_sync(plan, token, on_progress) -> SyncResult(done, failed)` 逐 op 顺序执行,失败收集不中断,token 可取消
- **覆盖策略**(FR-10-04,目标同名且内容不同时):overwrite 覆盖 / skip 跳过 / newer 源较新才覆盖(mtime 比较) / backup 覆盖前重命名目标为 `<name>.bak`(已存在 .bak 则覆盖之)
- **目录语义**:仅单侧有的目录 → copy/mirror 整树复制(递归);delete_orphans 仅删文件,删除后空父目录一并清理(至会话根为止)
- **安全**:plan 阶段目标目录不可写不做预判(执行失败自然收集);AC-10-01 镜像删除必须在预演清单显式列出(镜像 plan 的 delete op 全量呈现)
- 执行用 **send2trash?否**——零新依赖:直接 shutil/os 删除(预演确认承担安全;回收站语义 defer)

## 3. 同步 GUI(folder 视图)

- 视图菜单新增「同步」子菜单,8 项(四模式×双方向,中文文案直白)
- 流程:选动作 → **SyncDialog**:顶部动作摘要+覆盖策略 QComboBox(默认 skip?默认 overwrite——BC 默认询问;简化为策略下拉默认 overwrite)+ **预演清单** QTreeWidget(kind 图标色/路径/reason)→「执行」→ worker 线程 apply(进度条=op 计数,可取消)→ 结果汇总(完成 N 失败 M,失败项列表)→ 关闭后 F5 重扫
- SyncDialog 模态;执行中禁窗口关闭(或关闭=取消请求)

## 4. 报告导出(core/report.py,零 Qt)

- `folder_report(result, fmt) -> str`:状态清单(relpath/状态/大小/mtime),HTML=状态色表格+汇总;CSV/JSON 结构化;纯文本对齐清单
- `text_report(result, fmt, embed: bool) -> str`:差异块列表;`embed=False` 时**不含差异内容**(仅块号/行号统计,FR-11-03 防泄露);HTML 用 `<details>` 可折叠差异块(带颜色语义类)
- **报告头**(FR-11-02):生成时间、左右路径、规则快照名、工具版本、汇总统计(四格式同构)
- 版本号来源:包元数据(importlib.metadata 无安装时回退 "dev")

## 5. 导出 GUI

- 「文件 → 导出报告…」:folder/TEXT/TEXT_COMPARE 会话启用(能力门控沿 _update_action_context;table/image/hex/triple 禁用并提示)
- ExportDialog:格式 QComboBox(HTML/纯文本/JSON/CSV)+文本会话「包含差异内容」checkbox(默认勾)+保存路径(QFileDialog)。写 UTF-8;成功后状态栏确认

## 6. 测试与验收

1. 引擎:plan 矩阵(四动作×仅左/仅右/不同/相同 × 四策略)/mirror 孤儿删除列全/update 容差/dry-run 零副作用(文件树快照不变)/apply 复制删除备份/失败收集(只读目标)/取消
2. 报告:四格式×两会话内容断言/头信息字段/embed=False 不含内容/HTML 可折叠标记
3. GUI:同步菜单 8 项/SyncDialog 预演→执行(stub worker)→汇总/导出对话框四格式写文件
4. 终验收:全套件/ruff/冒烟/打包/README 五期刷新

## 7. defer(记录)

操作日志导出(FR-10-05)、PDF(FR-11-04)、回收站删除、表格/图片/hex 报告、同步后自动局部刷新(本期 F5 全扫)、手动语言选择(高亮)、双非文件来源的查找语言判定

## 8. 追加需求(2026-12-07)

1. **保存备份**:Ctrl+S 写回真实文件前,先备份原文件到其所在目录。选项「文本视图→编辑器」组新增:`editor/backup_on_save`(默认 True)+ `editor/backup_suffix`(默认 `".bak"`;支持 `{timestamp}` 占位 → `%Y%m%d-%H%M%S`,如 `.{timestamp}.bak`);仅 file 侧写回备份(blank 另存为/clipboard 无目标不涉及)
2. **路径地址条**:文件/文本比较视图顶部显示左右两栏被比较对象地址,文件夹视图显示左右根地址,三方视图显示三栏地址——各一 QLabel,长路径 elide+tooltip 全文;非文件来源显示「粘贴板」/「空白(临时)」;会话换源后刷新
3. **查找替换**(FR-03-12 子集):富视图 `Ctrl+F` 非模态查找栏(输入+普通/regex 模式+大小写开关;从当前屏行起按投影行域匹配两侧行文本,循环;命中→跳转+行选区+状态行号);编辑器路由 `Ctrl+F` 查找 + `Ctrl+H` 替换栏(作用焦点侧文档;逐个/全部替换;regex 用 QRegularExpression,普通用字面);hex 已有 HexFindDialog 保持不动
4. **语法高亮语言选择**(FR-03-08 扩展):
   - **映射扩展**(core/highlight.py):新增后缀 C(.c/.h)/C++(.cpp/.cc/.hpp)/C#(.cs)/Java/JS(.js/.mjs/.cjs)/TS(.ts/.tsx)/Vue(.vue)/Go/HTML/XML/JSON/YAML/Shell(.sh/.bash/.zsh)/Python/Perl(.pl/.pm)/PHP/PowerShell(.ps1/.psm1)/Batch(.bat/.cmd)/Ruby(.rb)/Rust(.rs)/SQL/Basic(.bas/.vb/.vbs)/ASP(.asp/.aspx);Pygments lexer 名逐一核对实际可用性,不可用→无高亮并留档
   - **Shebang 自动检测**:扩展名未命中时读文件首行(前 4KB)解析 `#!` 解释器(python/bash/sh/zsh/perl/php/ruby/node/pwsh 等→对应语言);扩展名命中优先,未命中回退 Shebang
   - **会话级手动选择**:视图菜单「语法高亮语言」子菜单:自动(默认,按上述规则)/关闭 + 语言列表(分组);选择即时作用于当前会话(`manual_lang` 覆盖自动检测;仅当前会话不持久)
5. **标签页管理**(FR-01 常规):文件菜单「关闭」组 + 标签右键菜单:关闭当前(Ctrl+W)/关闭其它/关闭全部/关闭左侧/关闭右侧;批量关闭逐个过脏检查(_confirm_discard),用户取消即中止剩余
