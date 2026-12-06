# TwinScope Python 版 · 第五期设计:文件夹同步写操作 + 差异报告导出

日期:2026-12-06
状态:范围已确认(四动作全量/四覆盖策略/folder+text×四格式——用户三问裁决)
前置:main@998b60a(732 tests);参照 C++ PRD FR-10(P1 子集,05 日志导出 P2 不做)、FR-11(01/02/03,04 PDF defer)
分支:`feature/phase5-sync-report`

## 1. 范围

- **同步写操作**(FR-10):文件夹比较会话内,四动作×双方向 + dry-run 预演确认 + 四覆盖策略 + 执行进度/取消/失败汇总
- **报告导出**(FR-11):文件夹(状态清单)与文本(差异内容)两类会话;HTML/纯文本/JSON/CSV 四格式;报告头;文本报告内嵌内容开关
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

操作日志导出(FR-10-05)、PDF(FR-11-04)、回收站删除、表格/图片/hex 报告、同步后自动局部刷新(本期 F5 全扫)
