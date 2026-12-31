"""Time saved: what CopyDesk did for the shop and about how much counter time that saved, with the sums shown."""
from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QGridLayout, QHBoxLayout,
                               QVBoxLayout, QWidget)

from ... import export as X
from ...i18n import tr
from ...modules import savings as S
from .. import theme as T
from ..responsive import WrapRow
from .extra import _headers_of, _row, _rows_of, _table

PERIODS = [("all", "Since you started"), ("month", "This month"), ("last", "Last month"), ("week", "Last 7 days")]


def period(key: str, today: date | None = None) -> tuple[str, str]:
    today = today or date.today()
    first = today.replace(day=1)
    if key == "month":
        return first.isoformat(), today.isoformat()
    if key == "last":
        end = first - timedelta(days=1)
        return end.replace(day=1).isoformat(), end.isoformat()
    if key == "week":
        return (today - timedelta(days=6)).isoformat(), today.isoformat()
    return "0000-01-01", "9999-12-31"


class SavingsScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        top = WrapRow()
        top.addWidget(T.page_header("Time saved", "About how much counter time CopyDesk saved, from the jobs on this PC."), 1, 420)
        self.when = QComboBox()
        for k, v in PERIODS:
            self.when.addItem(tr(v), k)
        self.when.currentIndexChanged.connect(self.refresh)
        top.addWidget(self.when)
        top.addWidget(T.button("Change minutes…", "", self._minutes, "Set how long each job takes in your shop"))
        top.addWidget(T.button("Save as…", "", self._export, "Excel, Word or PDF"))
        root.addLayout(top)

        c1, l1 = T.card()
        row = WrapRow(spacing=14)
        self.big = T.label("", "Big", wrap=True)
        self.big.setStyleSheet(f"color: {T.OK};")
        row.addWidget(self.big, 1, 420)
        self.buy = T.button("Keep CopyDesk", "primary", lambda: go("settings", tab=6), "Licence and packages")
        row.addWidget(self.buy)
        l1.addLayout(row)
        self.sub = T.label("", "", wrap=True)
        l1.addWidget(self.sub)
        root.addWidget(c1)

        c2, l2 = T.card(title="How this was worked out")
        self.t = _table(["Work", "How many", "By hand (minutes)", "With CopyDesk (minutes)", "Time saved"], 0)
        self.t.setMinimumHeight(240)
        l2.addWidget(self.t, 1)
        l2.addWidget(T.label("The jobs are the real count from your bills. The minutes for each job are estimates: change them to "
                             "match your shop. Several copies of one job count once, and photocopies, lamination and binding "
                             "are not counted.", "Muted", wrap=True))
        root.addWidget(c2, 1)

    def showEvent(self, e):
        self.refresh()
        super().showEvent(e)

    def refresh(self):
        r = S.report(self.ctx.db, *period(self.when.currentData()))
        self.t.setRowCount(0)
        for x in sorted((x for x in r.lines if x.jobs), key=lambda x: -x.saved):
            _row(self.t, [tr(x.name), x.jobs, f"{x.hand:g}", f"{x.app:g}", S.time_text(x.saved)], x.key)
        if r.jobs:
            self.big.setText(tr("About {t} saved").format(t=S.time_text(r.minutes)))
            text = tr("Jobs: {n}. Days: {d}. Saved each day: about {t}.").format(
                n=r.jobs, d=r.days, t=S.time_text(r.minutes / max(1, r.days)))
        else:
            self.big.setText(tr("Nothing to show yet"))
            text = tr("Make ID copies, photos, forms or prints with CopyDesk and the time saved adds up here.")
        self.sub.setText(text)
        self.buy.setVisible((self.ctx.status.body or {}).get("plan") == "trial")

    def _minutes(self):
        if self.ctx.owner_ok(self, "The owner sets the minutes.") is None:
            return
        if MinutesDialog(self.ctx, self).exec():
            self.refresh()

    def _export(self):
        if not self.t.rowCount():
            T.warn(self, "Nothing to save yet.")
            return
        shop = self.ctx.db.shop()
        X.ask_and_save_table(self, f"{shop['name'] if shop else 'CopyDesk'}: {tr('Time saved')}", _headers_of(self.t), _rows_of(self.t),
                             f"{self.when.currentText()}. {self.big.text()}. {self.sub.text()}", f"time-saved-{date.today()}.xlsx")


class MinutesDialog(QDialog):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Minutes for each job")
        lay = QVBoxLayout(self)
        lay.addWidget(T.label("How long does one job take in your shop? Time a few with a watch for a true answer.", "Muted", wrap=True))
        g = QGridLayout()
        for c, h in enumerate(("Work", "By hand", "With CopyDesk")):
            g.addWidget(T.label(h, "H2"), 0, c)
        self.boxes = {}
        now = S.minutes(ctx.db)
        for i, k in enumerate(S.KINDS, 1):
            g.addWidget(T.label(k.name), i, 0)
            pair = []
            for c, v in enumerate(now[k.key], 1):
                b = QDoubleSpinBox()
                b.setRange(0, 240)
                b.setDecimals(1)
                b.setSingleStep(0.5)
                b.setValue(v)
                g.addWidget(b, i, c)
                pair.append(b)
            self.boxes[k.key] = pair
        g.setColumnStretch(0, 1)
        lay.addLayout(g)
        row = QHBoxLayout()
        row.addWidget(T.button("Back to standard", "ghost", self._standard))
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        bb.addButton(tr("Save"), QDialogButtonBox.ButtonRole.AcceptRole).clicked.connect(self._save)
        bb.rejected.connect(self.reject)
        row.addWidget(bb, 1)
        lay.addLayout(row)

    def _standard(self):
        for k in S.KINDS:
            for b, v in zip(self.boxes[k.key], (k.hand, k.app)):
                b.setValue(v)

    def _save(self):
        S.set_minutes(self.ctx.db, {k: (h.value(), a.value()) for k, (h, a) in self.boxes.items()})
        self.ctx.db.audit("settings_change", self.ctx.staff_id, "time saved: minutes for each job")
        self.accept()
