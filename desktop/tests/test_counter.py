import pytest

from app.modules.bills import counter as C


def test_bulk_price(db):
    assert C.unit_price(db, "bw_copy", 10) == 10
    assert C.unit_price(db, "bw_copy", 50) == 9


def test_area_prices(home):
    from app.storage.db import ShopDB
    d = ShopDB(home / "v.db")
    d.seed_prices("village")
    assert C.unit_price(d, "passport_set", 1) == 90  # 150 x 0.6


def test_tokens_restart_daily(db):
    a = C.new_job(db, 1, day="2026-12-24")
    b = C.new_job(db, 1, day="2026-12-24")
    c = C.new_job(db, 1, day="2026-12-25")
    assert [C.job(db, x)["token_no"] for x in (a, b, c)] == [1, 2, 1]


def test_ticket_payment_and_change(db):
    j = C.new_job(db, 2)
    C.add_item(db, j, "id_copy", 2)
    C.add_item(db, j, "passport_set", 1)
    assert C.job(db, j)["total"] == 190
    change = C.take_payment(db, j, 200, "cash", 2)
    assert change == 10 and C.due(db, j) == 0
    with pytest.raises(C.CounterError):
        C.take_payment(db, j, 10, "cash", 2)
    C.set_status(db, j, "delivered")


def test_digital_must_match(db):
    j = C.new_job(db, 2)
    C.add_item(db, j, "bw_copy", 5)
    with pytest.raises(C.CounterError):
        C.take_payment(db, j, 100, "jazzcash", 2)


def test_cannot_deliver_with_due(db):
    j = C.new_job(db, 2)
    C.add_item(db, j, "bw_copy", 5)
    with pytest.raises(C.CounterError):
        C.set_status(db, j, "delivered")


def test_udhaar_and_ledger_totals(db):
    school = C.add_customer(db, "City School", kind="school", credit_limit=1000)
    j = C.new_job(db, 2)
    C.add_item(db, j, "bw_copy", 60)          # 60 x 9 = 540
    C.take_payment(db, j, 40, "cash", 2)
    assert C.move_to_udhaar(db, j, school, 2) == 500
    assert C.due(db, j) == 0 and C.balance(db, school) == 500
    C.ledger_payment(db, school, 200, "easypaisa", 2)
    C.ledger_credit(db, school, 100, 2, "past papers")
    C.ledger_adjustment(db, school, -50, 1, "discount")
    assert C.balance(db, school) == 350
    op, rows, close = C.statement(db, school)
    assert op == 0 and close == 350 and [r["running"] for r in rows] == [500, 300, 400, 350]


def test_credit_limit(db):
    c = C.add_customer(db, "Office", kind="office", credit_limit=100)
    j = C.new_job(db, 2)
    C.add_item(db, j, "colour_print", 3)  # 150
    with pytest.raises(C.CounterError):
        C.move_to_udhaar(db, j, c, 2)


def test_cash_close(db):
    db.set("opening_cash", 1000)
    j = C.new_job(db, 2)
    C.add_item(db, j, "colour_print", 4)  # 200
    C.take_payment(db, j, 120, "cash", 2)
    C.take_payment(db, j, 80, "jazzcash", 2)
    c = C.add_customer(db, "Regular")
    j2 = C.new_job(db, 2)
    C.add_item(db, j2, "bw_print", 10)  # 150
    C.move_to_udhaar(db, j2, c, 2)
    C.ledger_payment(db, c, 50, "cash", 2)
    C.add_cash_out(db, 30, "tea", 2)
    s = C.day_summary(db)
    assert (s.jobs, s.billed, s.cash_in, s.digital_in, s.new_udhaar, s.cash_out) == (2, 350, 170, 80, 150, 30)
    assert s.opening == 1000 and s.expected == 1140
    closed = C.close_day(db, 1135, 1)
    assert closed.closed and closed.counted == 1135
    with pytest.raises(C.CounterError):
        C.close_day(db, 1135, 1)


def test_reports_written(db, tmp_path):
    from app.modules.bills import reports
    j = C.new_job(db, 2)
    C.add_item(db, j, "id_copy", 1)
    out = reports.ticket_pdf(db, j, tmp_path / "t.pdf")
    assert out.stat().st_size > 1000 and C.job(db, j)["consent_shown"] == 1
    c = C.add_customer(db, "School")
    C.ledger_credit(db, c, 300, 2)
    assert reports.statement_pdf(db, c, tmp_path / "s.pdf").exists()
    assert reports.cash_close_pdf(db, C.day_summary(db), tmp_path / "c.pdf").exists()


def test_pins(db):
    from app.storage.db import valid_pin_format
    ops = [r for r in db.staff_list() if r["role"] == "operator"][0]
    assert db.verify_pin(ops["id"], "5678") and not db.verify_pin(ops["id"], "1234")
    assert db.verify_owner_pin("1234") and not db.verify_owner_pin("5678")
    assert not valid_pin_format("12") and not valid_pin_format("12a4")
