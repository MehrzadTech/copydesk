"""Every screen must fit small counter PCs: nothing off the right edge, and scroll bars for the rest."""
import pytest


@pytest.mark.parametrize("size", [(1366, 728), (1024, 560)])
def test_every_option_can_be_reached(window, qapp, size):
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QAbstractButton, QAbstractSpinBox, QComboBox, QLineEdit
    from app.ui.main_window import NAV
    for key in ["home"] + [k for k, *_ in NAV]:
        window.go(key)
        window.resize(*size)
        for _ in range(4):
            qapp.processEvents()
        assert (window.width(), window.height()) == size, f"{key} forces a bigger window"
        area = window.stack.widget(window.stack.currentIndex())
        assert area.horizontalScrollBar().maximum() == 0, f"{key} is wider than the screen"
        page = window.stack.currentWidget()
        for w in page.findChildren(QAbstractButton) + page.findChildren(QComboBox) \
                + page.findChildren(QLineEdit) + page.findChildren(QAbstractSpinBox):
            if not w.isVisible() or w.width() == 0 or isinstance(w.parent(), (QAbstractSpinBox, QComboBox)):
                continue
            x = w.mapTo(page, QPoint(0, 0)).x()
            assert x >= 0 and x + w.width() <= page.width(), f"{key}: {type(w).__name__} is off the side"
            assert w.height() >= min(w.minimumSizeHint().height(), w.maximumHeight()), f"{key}: {type(w).__name__} is squashed"


def test_print_stays_in_view_on_id_copy(window, qapp):
    """The steps scroll on the left while the preview and Print stay on screen."""
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QPushButton
    window.go("id_copy")
    window.resize(1366, 728)
    for _ in range(4):
        qapp.processEvents()
    page = window.screens["id_copy"]
    assert page.steps.verticalScrollBar().maximum() > 0
    b = next(b for b in page.findChildren(QPushButton) if b.text() == "Print")
    assert b.mapTo(window, QPoint(0, b.height())).y() <= 728


def test_wheel_scrolls_and_never_changes_a_value(window, qapp):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    window.go("id_copy")
    qapp.processEvents()
    page = window.screens["id_copy"]
    page.copies.setValue(5)
    before = page.kind.currentIndex()
    for w in (page.copies, page.kind):
        ev = QWheelEvent(QPointF(5, 5), QPointF(w.mapToGlobal(QPoint(5, 5))), QPoint(0, 0), QPoint(0, -120),
                         Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
        qapp.sendEvent(w, ev)
    assert page.copies.value() == 5 and page.kind.currentIndex() == before


def test_picture_shrinks_in_proportion(qapp):
    from PySide6.QtGui import QPixmap, QResizeEvent
    from app.ui.responsive import PicLabel
    lab = PicLabel(300, 190)
    lab.resize(150, 95)
    lab.setPixmap(QPixmap(300, 190))
    assert (lab.pixmap().width(), lab.pixmap().height()) == (150, 95)
    lab.resize(300, 190)
    lab.resizeEvent(QResizeEvent(lab.size(), lab.size()))
    assert lab.pixmap().width() == 300
    lab.clear()
    assert lab.pixmap().isNull()
