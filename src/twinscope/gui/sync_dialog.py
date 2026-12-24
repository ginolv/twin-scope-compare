"""同步预演/执行对话框(phase5 T2):plan_sync 纯读预演 + worker apply_sync 执行。

T1 派发约束落地:
- plan.errors 非空 → 顶部显著警示条「预演清单不完整」+ 路径数(walk 不可读路径 =
  清单缺项,用户执行前必须知情);
- mirror/delete_orphans 且预演含删除 op → 摘要明示「孤儿文件将被删除(无备份)」
  (引擎删除即 os.remove,无回收站语义);
- 单侧目录按磁盘实际内容整树展开为文件级 op(不含视图过滤与比较忽略规则)→
  预演树 tooltip 明示口径(T1 M2);
- plan_sync ValueError(越界 relpath 等安全拒绝)→ QMessageBox 用户可见错误,不进预演。

执行:Worker(QThread)内 apply_sync(on_progress→QProgressBar 按 op 计数;取消按钮→
worker.cancel());执行中 reject/closeEvent = 取消请求(窗口不关,等 worker 收尾);
一次性语义(apply 后计划已陈旧,不再二次执行);executed=True 表示 apply 已启动,
主窗在 exec 返回后据此触发 FolderSession.reload 重扫。
"""
from __future__ import annotations

from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from ..app.orchestrator import Worker
from ..core.sync import SyncAction, SyncPlan, apply_sync, plan_sync

DELETE_COLOR = "#b3261e"  # delete 行红色系;copy 行默认色

STRATEGY_ITEMS = (
    ("overwrite", "覆盖"),
    ("skip", "跳过"),
    ("newer", "较新才覆盖"),
    ("backup", "重命名备份"),
)
DEFAULT_STRATEGY = "overwrite"

KIND_TEXT = {"copy": "复制", "delete": "删除"}

REASON_TEXT = {
    "only_in_source": "仅源侧存在",
    "overwrite": "内容不同,按策略覆盖",
    "newer": "源侧较新",
    "backup": "覆盖前备份目标(→ .bak)",
    "mirror_delete": "镜像删除(无备份)",
    "orphan_delete": "孤儿删除(无备份)",
}

ACTION_SHORT = {
    ("to_right", "copy"): "复制到右侧",
    ("to_left", "copy"): "复制到左侧",
    ("to_right", "mirror"): "镜像到右侧",
    ("to_left", "mirror"): "镜像到左侧",
    ("to_right", "update"): "仅更新到右侧",
    ("to_left", "update"): "仅更新到左侧",
    ("to_right", "delete_orphans"): "删除右侧孤儿",
    ("to_left", "delete_orphans"): "删除左侧孤儿",
}

ACTION_DESC = {
    "copy": "源侧独有/不同的文件复制到目标侧",
    "mirror": "目标侧将变得与源侧完全一致(含删除目标侧多余文件)",
    "update": "仅当源侧文件较新(超出容差)时复制",
    "delete_orphans": "仅删除目标侧独有的文件",
}

# 工具菜单「同步」子菜单 8 项(五期自视图菜单迁入):key → (菜单文案, SyncAction);单一事实源,主窗按此建菜单
SYNC_MENU_ITEMS = (
    ("copy_to_right", ACTION_SHORT[("to_right", "copy")], SyncAction("to_right", "copy")),
    ("copy_to_left", ACTION_SHORT[("to_left", "copy")], SyncAction("to_left", "copy")),
    ("mirror_to_right", ACTION_SHORT[("to_right", "mirror")], SyncAction("to_right", "mirror")),
    ("mirror_to_left", ACTION_SHORT[("to_left", "mirror")], SyncAction("to_left", "mirror")),
    ("update_to_right", ACTION_SHORT[("to_right", "update")], SyncAction("to_right", "update")),
    ("update_to_left", ACTION_SHORT[("to_left", "update")], SyncAction("to_left", "update")),
    ("delete_orphans_right", ACTION_SHORT[("to_right", "delete_orphans")],
     SyncAction("to_right", "delete_orphans")),
    ("delete_orphans_left", ACTION_SHORT[("to_left", "delete_orphans")],
     SyncAction("to_left", "delete_orphans")),
)

EXPAND_TOOLTIP = (
    "预演口径:仅单侧存在的目录按磁盘实际内容整树展开为文件级操作,"
    "不受视图过滤与比较忽略规则(rules)限制 —— 视图中不可见的行也可能被同步。"
)
NO_BACKUP_TEXT = "孤儿文件将被删除(无备份)"


class SyncDialog(QDialog):
    """模态同步对话框:顶部摘要 + 覆盖策略 + 预演清单 → 执行(进度/取消)→ 汇总。"""

    def __init__(self, session, action: SyncAction, parent=None, rows=None) -> None:
        super().__init__(parent)
        self._session = session
        self._action = action
        # 行级注入(五期任务右键复制):None=全量(菜单入口);列表=右键选中行子集,
        # 预演/执行只处理这些行(IGNORED 行在视图层已被 allowed_copy_directions 拦截)
        self._rows_override = list(rows) if rows is not None else None
        self._plan: SyncPlan | None = None
        self._worker = None
        self._running = False
        self._executed = False  # apply 已启动(取消/完成后主窗据此重扫)
        self._invalid = False   # 构造期 plan_sync ValueError(主窗据此跳过 exec 并清理)
        self._last_done = 0
        self.setWindowTitle(f"同步:{ACTION_SHORT[(action.direction, action.mode)]}")
        self.setMinimumWidth(640)
        self._build_ui()
        if not self._replan():
            # ValueError 已提示;Qt 语义下 exec 前的 reject 不阻止 show,真正的
            # 拦截面是 _invalid(主窗 _open_sync_dialog 据此跳过模态并 deleteLater)
            self.reject()

    # ---- UI ----
    def _build_ui(self) -> None:
        v = QVBoxLayout(self)
        self.summary = QLabel(self)
        self.summary.setWordWrap(True)
        v.addWidget(self.summary)

        self.warn_label = QLabel(self)
        self.warn_label.setWordWrap(True)
        self.warn_label.setStyleSheet(
            "background: #fdecea; color: #b3261e; padding: 6px 8px;"
            "border: 1px solid #b3261e;"
        )
        self.warn_label.setVisible(False)
        v.addWidget(self.warn_label)

        row = QHBoxLayout()
        row.addWidget(QLabel("覆盖策略:", self))
        self.strategy_combo = QComboBox(self)
        for key, label in STRATEGY_ITEMS:
            self.strategy_combo.addItem(label, key)
        self.strategy_combo.setCurrentIndex(0)  # 默认覆盖
        self.strategy_combo.currentIndexChanged.connect(self._on_strategy_changed)
        row.addWidget(self.strategy_combo, 1)
        v.addLayout(row)

        self.tree = QTreeWidget(self)
        self.tree.setHeaderLabels(["操作", "路径", "原因"])
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setToolTip(EXPAND_TOOLTIP)
        v.addWidget(self.tree, 1)

        self.progress = QProgressBar(self)
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        v.addWidget(self.progress)

        self.result_label = QLabel("", self)
        self.result_label.setWordWrap(True)
        v.addWidget(self.result_label)

        self.failed_list = QListWidget(self)
        self.failed_list.setVisible(False)
        v.addWidget(self.failed_list, 1)

        btns = QHBoxLayout()
        self.run_btn = QPushButton("执行", self)
        self.run_btn.clicked.connect(self._on_execute)
        self.cancel_btn = QPushButton("取消执行", self)
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._request_cancel)
        close_btn = QPushButton("关闭", self)
        close_btn.clicked.connect(self.reject)
        btns.addWidget(self.run_btn)
        btns.addWidget(self.cancel_btn)
        btns.addStretch(1)
        btns.addWidget(close_btn)
        v.addLayout(btns)

    # ---- 预演 ----
    def _payload(self) -> tuple[str, str, list]:
        """会话 → (left_root, right_root, rows);行来自 FolderSession 扫描结果
        (FolderDiffModel.result),根目录取会话实时值(缺省回退结果快照)。
        构造传入 rows 时优先用注入子集(五期右键行级复制,不重取全量)。"""
        result = None
        fv = getattr(self._session, "folder_view", None)
        model = fv.model() if fv is not None else None
        result = getattr(model, "result", None)
        left = getattr(self._session, "left_root", "") or (result.left_root if result else "")
        right = getattr(self._session, "right_root", "") or (result.right_root if result else "")
        if self._rows_override is not None:
            return left, right, self._rows_override
        rows = list(result.rows) if result is not None else []
        return left, right, rows

    def _tolerance(self) -> float:
        opt = getattr(self._session, "opt", None)
        tol = getattr(opt, "tolerance_sec", None)
        return float(tol) if tol is not None else 2.0  # 0.0 合法,不得 falsy 回退

    def _replan(self) -> bool:
        """按当前策略重算 plan 并刷新;ValueError → 用户可见错误并返回 False。"""
        left, right, rows = self._payload()
        if not left or not right:
            self._plan = None
            self._refresh_from_plan()
            self.summary.setText("会话缺少左右根目录,无法预演")
            return True
        try:
            self._plan = plan_sync(left, right, rows, self._action, self.strategy,
                                   self._tolerance())
        except ValueError as exc:
            self._invalid = True
            self._plan = None
            self._refresh_from_plan()
            self._show_plan_error(str(exc))
            return False
        self._refresh_from_plan()
        return True

    def _show_plan_error(self, msg: str) -> None:
        QMessageBox.critical(self, "同步预演失败", msg)

    def _refresh_from_plan(self) -> None:
        plan = self._plan
        self.tree.clear()
        if plan is None:
            self.summary.setText(
                f"{ACTION_SHORT[(self._action.direction, self._action.mode)]}:"
                f"{ACTION_DESC[self._action.mode]}(无预演)")
            self.warn_label.setVisible(False)
            self.run_btn.setEnabled(False)
            return
        for op in plan.ops:
            it = QTreeWidgetItem([KIND_TEXT.get(op.kind, op.kind), op.dst,
                                  REASON_TEXT.get(op.reason, op.reason)])
            if op.kind == "copy" and op.src:
                it.setToolTip(1, f"{op.src} → {op.dst}")
            if op.kind == "delete":
                red = QBrush(QColor(DELETE_COLOR))
                for c in range(3):
                    it.setForeground(c, red)
            self.tree.addTopLevelItem(it)
        self.tree.resizeColumnToContents(0)
        self.tree.resizeColumnToContents(2)

        self.warn_label.setVisible(bool(plan.errors))
        if plan.errors:
            self.warn_label.setText(
                f"⚠ 预演清单不完整:{len(plan.errors)} 个路径无法读取,"
                "清单可能缺少条目,请核对后再执行")
        self.summary.setText(self._summary_text(plan))
        self.run_btn.setEnabled(bool(plan.ops) and not self._running)

    def _summary_text(self, plan: SyncPlan | None) -> str:
        short = ACTION_SHORT[(self._action.direction, self._action.mode)]
        desc = ACTION_DESC[self._action.mode]
        if plan is None:
            return f"{short}:{desc}"
        n_copy = sum(1 for o in plan.ops if o.kind == "copy")
        n_del = sum(1 for o in plan.ops if o.kind == "delete")
        text = f"{short}:{desc} · 共 {len(plan.ops)} 项(复制 {n_copy} / 删除 {n_del})"
        if n_del:
            text += f" · {NO_BACKUP_TEXT}"
        return text

    # ---- 执行 ----
    def _on_execute(self) -> None:
        if self._running or self._plan is None or not self._plan.ops:
            return
        plan = self._plan  # 局部快照:apply 期间不再读 self._plan
        self._running = True
        self._executed = True
        self._last_done = 0
        self.run_btn.setEnabled(False)
        self.strategy_combo.setEnabled(False)  # 一次性:执行后计划陈旧
        self.cancel_btn.setEnabled(True)
        self.tree.setEnabled(False)
        self.progress.setRange(0, max(1, len(plan.ops)))
        self.progress.setValue(0)
        self.result_label.setText("正在执行…")
        # parent=self:收尾槽丢引用后 C++ 对象仍由对话框持有,运行中的 QThread
        # 不被析构(qFatal 面);finished→deleteLater 沿 main_window._worker_cleanup
        # 先例延迟回收(finished 在 run() 返回后才发,删除必然安全)
        worker = Worker(lambda token, progress: apply_sync(
            plan, token, lambda d, t, op: progress(d, t, f"{op.kind} {op.dst}")),
            parent=self)
        worker.finished.connect(worker.deleteLater)
        worker.progressed.connect(self._on_progress)
        worker.done.connect(self._apply_done)
        worker.failed.connect(self._apply_failed)
        worker.was_cancelled.connect(self._apply_cancelled)
        self._worker = worker
        worker.start()

    def _on_progress(self, done: int, total: int, _msg: str) -> None:
        self._last_done = done
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(done)
        self.result_label.setText(f"正在执行… {done}/{total}")

    def _apply_done(self, result) -> None:
        self._running = False
        self._worker = None
        self.cancel_btn.setEnabled(False)
        self.progress.setValue(self.progress.maximum())
        self.result_label.setText(f"完成 {len(result.done)} 失败 {len(result.failed)}")
        self.failed_list.clear()
        for op, err in result.failed:
            kind = KIND_TEXT.get(op.kind, op.kind)
            self.failed_list.addItem(QListWidgetItem(f"{kind} {op.dst}:{err}"))
        self.failed_list.setVisible(bool(result.failed))

    def _apply_failed(self, msg: str) -> None:
        self._running = False
        self._worker = None
        self.cancel_btn.setEnabled(False)
        self.result_label.setText(f"执行失败:{msg}")

    def _apply_cancelled(self) -> None:
        self._running = False
        self._worker = None
        self.cancel_btn.setEnabled(False)
        self.result_label.setText(
            f"已取消:完成 {self._last_done} 项,部分文件可能已变更")

    # ---- 关闭守卫:执行中关闭 = 取消请求 ----
    def reject(self) -> None:
        if self._running:
            self._request_cancel()
            return
        super().reject()

    def closeEvent(self, ev) -> None:
        if self._running:
            self._request_cancel()
            ev.ignore()
            return
        super().closeEvent(ev)

    def _request_cancel(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
            self.result_label.setText("正在取消…")

    # ---- 读面(测试/主窗用) ----
    @property
    def plan(self) -> SyncPlan | None:
        return self._plan

    @property
    def strategy(self) -> str:
        return str(self.strategy_combo.currentData())

    @property
    def executed(self) -> bool:
        return self._executed

    def _on_strategy_changed(self, _idx: int) -> None:
        if not self._running:
            self._replan()

