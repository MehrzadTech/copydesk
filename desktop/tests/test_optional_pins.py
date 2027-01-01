import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from app.storage.db import ShopDB
from app.ui.main_window import SignInPage
from app.ui.setup_wizard import SetupWizard
from app.ui.screens.settings import SettingsScreen


class OptionalPins(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = ShopDB(Path(tmp.name) / "shop.db")
        self.addCleanup(self.db.close)

    def test_sign_in(self):
        signed = []
        ctx = SimpleNamespace(db=self.db, sign_in=signed.append)
        page = SignInPage(ctx, lambda: None)
        for role in ("owner", "operator"):
            sid = self.db.add_staff(role, role, "")
            page.reload()
            page.group.buttons()[-1].click()
            self.assertTrue(page.pad.isHidden())
            page.sign_in.click()
            self.assertEqual(signed[-1]["id"], sid)
            self.assertIsNone(self.db.verify_pin(sid, "1234"))
            self.assertIsNone(self.db.verify_owner_pin(""))
            with self.assertRaises(ValueError):
                self.db.set_pin(sid, "123")
            self.db.set_pin(sid, "123456")
            page.reload()
            page.group.buttons()[-1].click()
            self.assertTrue(page.sign_in.isHidden())
            self.assertIsNone(self.db.verify_pin(sid, ""))
            self.assertIsNone(self.db.verify_pin(sid, "4321"))
            page.pad.submitted.emit("123456")
            self.assertEqual(signed[-1]["id"], sid)
            self.assertEqual(bool(self.db.verify_owner_pin("123456")), role == "owner")
            self.db.set_pin(sid, "")
            self.assertTrue(self.db.verify_pin(sid, ""))
            self.db.exec("UPDATE staff SET active=0 WHERE id=?", (sid,))
            self.assertIsNone(self.db.verify_pin(sid, ""))

    def test_setup(self):
        ctx = SimpleNamespace(db=self.db, licence=SimpleNamespace(machine="test"))
        with patch("app.ui.setup_wizard.precheck", return_value=[]), patch.object(SetupWizard, "_show_licence"):
            w = SetupWizard(ctx)
        w._go(4)
        w.owner.setText("Owner")
        w.op_name.setText("Operator")
        w.op_pin.setText("abc")
        w._add_op()
        self.assertFalse(w._ops)
        w.op_pin.clear()
        w._add_op()
        self.assertEqual(w._ops, [("Operator", "")])
        w.pin2.setText("1234")
        w._next()
        self.assertEqual(w.stack.currentIndex(), 4)
        w.pin2.clear()
        w._next()
        self.assertEqual(w.stack.currentIndex(), 5)

    def test_settings(self):
        with patch("app.ui.screens.settings.QInputDialog.getText", return_value=("", True)), patch("app.ui.screens.settings.T.ask") as ask:
            ask.return_value = False
            self.assertIsNone(SettingsScreen._ask_pin(None, "Owner"))
            ask.return_value = True
            self.assertEqual(SettingsScreen._ask_pin(None, "Owner"), "")
