from __future__ import annotations

import argparse
import hashlib
import secrets
import sys
import uuid
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sqlalchemy import select

from backend import database as db


AVAILABLE_SCOPES = {
    "read:summary",
    "read:todos",
    "read:health",
    "read:routines",
    "read:inbody",
    "read:diary",
    "write:todos",
    "write:meals",
    "write:workouts",
    "write:routines",
    "write:inbody",
    "write:health_weeks",
    "write:weekly_notes",
    "write:diary",
}


def create_or_rotate(name: str, scopes: list[str], expires_days: int | None) -> str:
    if not name.strip() or len(name) > 100:
        raise ValueError("봇 이름은 1~100자여야 합니다.")
    invalid = sorted(set(scopes) - AVAILABLE_SCOPES)
    if invalid:
        raise ValueError("지원하지 않는 scope: " + ", ".join(invalid))
    if not scopes:
        raise ValueError("scope를 하나 이상 지정하세요.")
    secret = "lz_" + secrets.token_urlsafe(36)
    now = db.utc_now_ms()
    expiry = now + expires_days * 24 * 60 * 60 * 1000 if expires_days else None
    with db.SessionLocal.begin() as session:
        record = session.scalar(select(db.BotToken).where(db.BotToken.name == name.strip()))
        if record is None:
            record = db.BotToken(id="bot_" + uuid.uuid4().hex, name=name.strip())
            session.add(record)
        record.token_prefix = secret[:12]
        record.token_hash = hashlib.sha256(secret.encode("utf-8")).hexdigest()
        record.scopes = sorted(set(scopes))
        record.created_at = now
        record.expires_at = expiry
        record.revoked_at = None
        record.last_used_at = None
    return secret


def revoke(name: str) -> bool:
    with db.SessionLocal.begin() as session:
        record = session.scalar(select(db.BotToken).where(db.BotToken.name == name.strip()))
        if record is None or record.revoked_at is not None:
            return False
        record.revoked_at = db.utc_now_ms()
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Create, rotate, or revoke a scoped Laze/Raze bot token.")
    subparsers = parser.add_subparsers(dest="action", required=True)
    create = subparsers.add_parser("create", help="Create a token or rotate the existing token for this bot name")
    create.add_argument("name")
    create.add_argument("--scope", action="append", required=True, dest="scopes")
    create.add_argument("--expires-days", type=int)
    remove = subparsers.add_parser("revoke", help="Revoke the active token for a bot name")
    remove.add_argument("name")
    args = parser.parse_args()

    db.ensure_database_ready()
    if args.action == "create":
        if args.expires_days is not None and args.expires_days < 1:
            parser.error("--expires-days는 1 이상이어야 합니다.")
        print("토큰은 한 번만 표시됩니다. 안전한 비밀 저장소에 보관하세요:\n" + create_or_rotate(args.name, args.scopes, args.expires_days))
    elif not revoke(args.name):
        parser.error("활성 토큰을 찾지 못했습니다.")
    else:
        print(f"{args.name} 토큰을 폐기했습니다.")


if __name__ == "__main__":
    main()
