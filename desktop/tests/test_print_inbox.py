"""Print inbox fills its list without errors, and the network lookup closes its socket."""
import socket
import sys


def test_inbox_fills_and_totals_without_errors(db, issuer, qapp, monkeypatch, tmp_path):
    from app.licence.licence import LicenceService
    from app.ui.context import AppContext
    from app.ui.screens.print_inbox import PrintInboxScreen
    for n in ("a.txt", "b.txt", "c.txt"):
        (tmp_path / n).write_text("x")
    db.set("watch_folders", [])
    ctx = AppContext(db=db, licence=LicenceService(db, keys_path=issuer.keys_path))
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *e: errors.append(e))  # PySide reports slot errors here
    scr = PrintInboxScreen(ctx, lambda *a, **k: None)
    scr.usb.setChecked(False)
    scr.opened = {str(tmp_path / n): 0.0 for n in ("a.txt", "b.txt", "c.txt")}
    scr.rescan()
    assert scr.table.rowCount() == 3
    assert scr.table.item(0, 6).text() == "Rs 15"
    scr.table.cellWidget(0, 4).setValue(2)
    assert scr.table.item(0, 6).text() == "Rs 30"
    from PySide6.QtCore import Qt
    scr.table.item(0, 0).setCheckState(Qt.CheckState.Checked)
    assert scr.total.text() == "Selected: Rs 30"
    assert errors == []


def test_local_ips_closes_its_socket_without_a_network(monkeypatch):
    from app.devices import phone_server
    made = []

    class NoNetwork(socket.socket):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            made.append(self)

        def connect(self, addr):
            raise OSError("no network")

    monkeypatch.setattr(phone_server.socket, "socket", NoNetwork)
    assert phone_server.local_ips()
    assert made and all(s.fileno() == -1 for s in made)
