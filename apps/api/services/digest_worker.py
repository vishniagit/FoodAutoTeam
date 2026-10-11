"""Digest scheduling commits independently of delivery and operational scans."""
from sqlalchemy.orm import Session
from .digests import scan_digests


def digest_tick(engine):
    with Session(engine) as db:
        result = scan_digests(db)
        db.commit()
        return result
