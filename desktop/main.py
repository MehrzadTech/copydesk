"""CopyDesk desktop — entry point.

    python main.py            start the app
    python main.py --demo     start with a throwaway data folder (for trying it out)
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path


def _finish_restore() -> None:
    from app import config
    from app.storage import backup as B
    pending = config.data_dir() / "restore.pending"
    if not pending.exists():
        return
    try:
        path, code = pending.read_text(encoding="utf-8").splitlines()[:2]
        B.restore_backup(Path(path), B.key_from_recovery_code(code), config.shop_db_path())
        config.backup_key_path().write_bytes(B.key_from_recovery_code(code))
    finally:
        pending.unlink(missing_ok=True)


def main() -> int:
    if "--demo" in sys.argv:
        os.environ["COPYDESK_HOME"] = tempfile.mkdtemp(prefix="copydesk-demo-")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from app import config
    from app.ui import theme as T

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(config.APP_NAME)
    app.setOrganizationName(config.PUBLISHER)
    T.load_fonts()
    app.setStyleSheet(T.QSS)
    icon = config.assets_dir() / "icons" / "copydesk.png"
    if icon.exists():
        from PySide6.QtGui import QIcon
        app.setWindowIcon(QIcon(str(icon)))

    _finish_restore()
    from app import support
    support.install_crash_handler()
    from app.ui.context import AppContext
    from app.ui.main_window import MainWindow
    from app.ui.setup_wizard import SetupWizard

    ctx = AppContext()
    try:
        from app import i18n
        i18n.load_from(ctx.db)
        i18n.install(app)
        if not ctx.db.is_set_up():
            if SetupWizard(ctx).exec() != SetupWizard.DialogCode.Accepted:
                return 0
            ctx.refresh_licence()
        win = MainWindow(ctx)
        win.show()
        return app.exec()
    finally:
        ctx.shutdown()  # stop the phone link before its database closes
        ctx.db.close()
        ctx.catalog.close()


if __name__ == "__main__":
    sys.exit(main())
