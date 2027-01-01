from datetime import date, timedelta
from io import BytesIO
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

from reportlab.pdfgen.canvas import Canvas
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QPointF
from app.sync import recruitment as R, content as CT
from app.ui.screens.extra import JobsScreen
from app.ui.job_form import JobFormDialog, filled_pdf
from app.ui.preview import PdfPages
from app.ui import theme

SPSC = '''<div class="event-block mb-3"><h3><a href="advertisement/2026/adv.pdf">
Advertisement 01/26<span>&nbsp;Closing dt:31.12.26</span></a></h3></div>'''
FORM = '''<div class="event-block mb-3"><div class="cat-info">Preference form</div>
<h3><a href="doc/preferences.pdf">Departmental examination</a></h3></div>'''
PPSC = '''<a href='Adds/ad16.pdf'>16/2026</a><table id="ctl_content_tbl_Jobs"><tr>
<td>1</td><td>16/2026</td><td>49J2026</td><td><a href="javascript:void(0)">Clerk</a></td>
<td>600</td><td>Land &amp; Revenue</td><td>01-01-2027</td><td>10-01-2027</td></tr></table>'''


class Sources(unittest.TestCase):
    def test_mapping_and_urls(self):
        job, = R.parse("PPSC", PPSC)
        self.assertEqual(job["department"], "Land & Revenue")
        self.assertEqual(job["last_date"], "2027-01-10")
        self.assertIn("49J2026", CT.share_text(job))
        self.assertIn("https://www.ppsc.gop.pk/Adds/ad16.pdf", CT.share_text(job))
        self.assertFalse(R.parse("PPSC", PPSC.replace("16/2026</a>", "15/2026</a>"))[0]["files"])
        self.assertEqual(R.parse("SPSC", SPSC + SPSC)[0]["last_date"], "2026-12-31")
        self.assertEqual(len(R.parse("SPSC", SPSC + SPSC)), 1)
        for url in ["https://other.example/file.pdf", "http://spsc.gov.pk/doc/a.pdf", "doc/a.exe"]:
            with self.assertRaises(ValueError):
                R.parse("SPSC forms", FORM.replace("doc/preferences.pdf", url))

    def test_bad_page_keeps_saved_source(self):
        pages = dict(zip(R.SOURCES.values(), [SPSC, FORM, PPSC]))
        read = lambda url: pages[url].encode()
        old, failed = R.fetch({}, read)
        self.assertFalse(failed)
        pages[R.SOURCES["SPSC"]] = "maintenance"
        pages[R.SOURCES["PPSC"]] = PPSC.replace("49J2026", "50J2026")
        new, failed = R.fetch(old, read)
        self.assertEqual(failed, ["SPSC"])
        self.assertEqual(new["SPSC"], old["SPSC"])
        self.assertTrue(new["PPSC"]["jobs"][0]["is_new"])

    def test_invalid_pdf_not_cached(self):
        f = R.parse("SPSC forms", FORM)[0]["files"][0]
        with tempfile.TemporaryDirectory() as folder, patch.object(CT, "jobs_dir", return_value=Path(folder)):
            with patch.object(R, "read", return_value=b"<html>Unavailable</html>"):
                with self.assertRaises(ValueError):
                    CT.download(None, f)
            self.assertFalse(CT.ready(f))


class JobsUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme.load_fonts()

    def test_edit_preview_download_print(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(CT, "jobs_dir", return_value=Path(folder)), \
                patch.dict(os.environ, {"COPYDESK_CLOUD_URL": "http://127.0.0.1:9"}):
            job, = R.parse("SPSC forms", FORM)
            past, = R.parse("SPSC", SPSC)
            past["last_date"] = (date.today() - timedelta(days=1)).isoformat()
            db = {R.CACHE: {"SPSC forms": {"jobs": [job]}, "SPSC": {"jobs": [past]}}}
            ctx = SimpleNamespace(db=db, token_folder=lambda: Path(folder), register=lambda *_: None)
            go = []
            path = CT.local_file(job["files"][0])
            pdf = Canvas(str(path))
            pdf.drawString(20, 700, "Original")
            pdf.showPage()
            pdf.drawString(20, 700, "Second")
            pdf.save()
            source = path.read_bytes()
            w = JobsScreen(ctx, lambda key, path: go.append((key, path)))
            self.assertEqual(w.table.rowCount(), 1)
            w.closed.setChecked(True)
            self.assertEqual(w.table.rowCount(), 2)
            w.source.setCurrentText("SPSC forms")
            w.table.selectRow(0)
            self.assertTrue(w.edit_btn.isEnabled())
            def fill(editor):
                editor.number.setValue(2)
                editor.entry.setText("CopyDeskTest")
                editor._place(QPointF(100, 140))
                editor._undo()
                editor._place(QPointF(150, 170))
                editor.result_pdf = filled_pdf(editor.source, editor.marks)
                return True
            with patch.object(JobFormDialog, "exec", fill), patch.object(theme, "ask", return_value=False), \
                    patch.object(theme, "warn", side_effect=AssertionError):
                w._edit_file()
            w._to_inbox()
            key, copy = go[0]
            self.assertEqual(key, "print_inbox")
            self.assertNotEqual(copy, path)
            self.assertEqual(path.read_bytes(), source)
            pages = PdfPages(copy.read_bytes())
            self.assertEqual(pages.count, 2)
            if self.app.platformName() == "windows":
                self.assertIn("CopyDeskTest", pages.doc.getAllText(1).text())
            with patch("app.ui.screens.extra.QFileDialog.getSaveFileName", return_value=(str(Path(folder)/"out.pdf"), "")):
                w._save_as()
            self.assertEqual((Path(folder)/"out.pdf").read_bytes(), copy.read_bytes())
            w.files.setCurrentRow(0)
            w._to_inbox()
            self.assertEqual(go[-1][1], path)
            from app.ui.screens.print_inbox import PrintInboxScreen
            with patch.object(PrintInboxScreen, "_folders", return_value=[]), \
                    patch.object(PrintInboxScreen, "_price", return_value=10), \
                    patch.object(PrintInboxScreen, "_load_presets"):
                inbox = PrintInboxScreen(SimpleNamespace(db=db, phone_doc=Mock()), Mock())
                inbox.receive(path)
                inbox.receive(copy)
                self.assertEqual([item[1] for item in inbox._rows()], [copy])
                self.assertEqual(inbox._current_path(), str(copy))
                inbox.showing.stop()
                inbox.close()
            w.close()

