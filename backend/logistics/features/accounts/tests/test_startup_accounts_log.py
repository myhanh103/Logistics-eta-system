import logging

from logistics import main as ext_main
from logistics.features.accounts import service as accounts


def test_logs_db_path_and_warns_when_no_users(db, caplog):
    with caplog.at_level(logging.INFO, logger="logistics"):
        ext_main.log_accounts_status(db)
    text = caplog.text
    assert db.path in text
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "EXT_ADMIN_USER" in warnings[0].getMessage() and "EXT_ADMIN_PASSWORD" in warnings[0].getMessage()


def test_no_warning_when_users_exist(db, caplog):
    accounts.create_user(db, username="boss", password="matkhau-dai-123", role="admin", full_name="Boss")
    with caplog.at_level(logging.INFO, logger="logistics"):
        ext_main.log_accounts_status(db)
    assert db.path in caplog.text
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]
