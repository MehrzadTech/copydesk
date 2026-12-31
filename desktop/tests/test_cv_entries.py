import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from docx import Document
from PySide6.QtWidgets import QApplication, QFormLayout, QPushButton, QWidget
from app.modules import templates as TP
from app.ui.screens.templates_screen import TemplatesScreen


class CVEntries(unittest.TestCase):
    def test_all_templates(self):
        files = list((TP.builtin_dir() / "CVs").glob("cv-*.docx"))
        self.assertEqual(len(files), 12)
        with TemporaryDirectory() as folder:
            for path in files:
                with self.subTest(template=path.stem):
                    t = TP.Template(path.stem, "CVs", path.stem, "docx", path, "builtin")
                    groups = TP.cv_groups(TP.fields(t))
                    self.assertTrue({"Qualification", "Experience"} <= groups.keys())
                    data = {f"{key} {i}": f"[{key}-{i}]" for keys in groups.values()
                            for key in keys for i in range(1, 6)}
                    out = TP.fill(t, data, Path(folder) / path.name)
                    text = "\n".join(p.text for p in TP._docx_texts(Document(out)))
                    self.assertNotIn("{{", text)
                    for value in data.values():
                        self.assertEqual(text.count(value), 1, value)

    def test_add_remove(self):
        app = QApplication.instance() or QApplication([])
        host = QWidget()
        screen = SimpleNamespace(form=QFormLayout(host), boxes={}, entries={}, _show_soon=lambda *_: None)
        TemplatesScreen._entry_section(screen, "Qualification", ["Degree", "Year"])
        rows = screen.entries["Qualification"]
        add = next(b for b in host.findChildren(QPushButton) if "Add" in b.text())
        add.click()
        add.click()
        self.assertEqual(len(rows), 3)
        for i, row in enumerate(rows):
            row[3]["Degree"].setText(str(i))
        with patch("app.ui.screens.templates_screen.T.ask", return_value=True):
            rows[1][2].click()
        self.assertEqual(TemplatesScreen._values(screen)["Degree 2"], "2")
        self.assertEqual(len(rows), 2)
