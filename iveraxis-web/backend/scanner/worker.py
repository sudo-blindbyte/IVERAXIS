"""Scan worker. Run with: python -m scanner.worker
shortcut: the database is the queue (no Redis yet), fine for one worker host, move to Redis Streams when scans need several."""
import logging
import time

from sqlalchemy import select, update

from app.config import SENTRY_DSN
from app.db import SessionLocal
from app.models import Scan, now
from app.plans import refund_credits
from scanner.runner import run_scan

log = logging.getLogger("worker")


def claim(db) -> str | None:
    row = db.scalar(select(Scan).where(Scan.status == "queued").order_by(Scan.created_at).limit(1))
    if not row:
        return None
    res = db.execute(update(Scan).where(Scan.id == row.id, Scan.status == "queued").values(status="running", started_at=now()))
    db.commit()
    return row.id if res.rowcount == 1 else None  # another worker may have taken it


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    if SENTRY_DSN:
        import sentry_sdk
        sentry_sdk.init(dsn=SENTRY_DSN, traces_sample_rate=0.1, send_default_pii=False)

    with SessionLocal() as db:  # assumes one worker, so a running scan at startup belongs to a crashed one
        crashed = db.scalars(select(Scan).where(Scan.status == "running")).all()
        for s in crashed:
            s.status, s.error, s.finished_at = "failed", "The worker restarted during this scan.", now()
            refund_credits(db, s, "Worker restarted")
        db.commit()
    log.info("worker ready")
    while True:
        with SessionLocal() as db:
            sid = claim(db)
            if sid:
                log.info("scan %s", sid)
                try:
                    run_scan(db, sid)
                except Exception:
                    log.exception("scan crashed")
                    db.rollback()
                    s = db.get(Scan, sid)
                    if s:
                        s.status, s.error, s.finished_at = "failed", "The scan stopped unexpectedly.", now()
                        refund_credits(db, s, "Unexpected failure")
                        db.commit()
                continue
        time.sleep(1)


if __name__ == "__main__":
    main()
