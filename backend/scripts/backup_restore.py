"""Online SQLite backup and verified restore utility for Grocery Management System."""

import argparse
import hashlib
import shutil
import sqlite3
from pathlib import Path


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def backup_sqlite(source_db: Path, backup_path: Path) -> Path:
    """Create a consistent hot backup using SQLite's online backup API."""
    if not source_db.exists():
        raise FileNotFoundError(f"Source database not found: {source_db}")

    backup_path.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(str(source_db))
    dst = sqlite3.connect(str(backup_path))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()

    checksum = sha256_file(backup_path)
    checksum_file = backup_path.with_suffix(backup_path.suffix + ".sha256")
    checksum_file.write_text(f"{checksum}  {backup_path.name}\n", encoding="utf-8")
    return backup_path


def restore_sqlite(backup_path: Path, target_db: Path) -> None:
    """Verify backup integrity and restore it safely to target_db."""
    if not backup_path.exists():
        raise FileNotFoundError(f"Backup file not found: {backup_path}")

    checksum_file = backup_path.with_suffix(backup_path.suffix + ".sha256")
    if checksum_file.exists():
        expected = checksum_file.read_text(encoding="utf-8").split()[0]
        actual = sha256_file(backup_path)
        if expected != actual:
            raise ValueError(f"Backup checksum mismatch: expected {expected}, got {actual}")

    conn = sqlite3.connect(str(backup_path))
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()
        if not integrity or integrity[0] != "ok":
            raise ValueError(f"SQLite integrity check failed: {integrity}")
    finally:
        conn.close()

    target_db.parent.mkdir(parents=True, exist_ok=True)
    tmp_target = target_db.with_suffix(".restore.tmp")
    shutil.copy2(backup_path, tmp_target)
    tmp_target.replace(target_db)


def main() -> None:
    parser = argparse.ArgumentParser(description="SQLite backup & restore tool")
    sub = parser.add_subparsers(dest="command", required=True)

    b_cmd = sub.add_parser("backup", help="Create a verified hot backup")
    b_cmd.add_argument("--db", default="grocery_ai.db", help="Source SQLite DB path")
    b_cmd.add_argument("--out", required=True, help="Destination backup file path")

    r_cmd = sub.add_parser("restore", help="Verify and restore a backup")
    r_cmd.add_argument("--backup", required=True, help="Backup file path")
    r_cmd.add_argument("--db", default="grocery_ai.db", help="Target SQLite DB path")

    args = parser.parse_args()
    if args.command == "backup":
        out = backup_sqlite(Path(args.db), Path(args.out))
        print(f"Backup created: {out}")
    elif args.command == "restore":
        restore_sqlite(Path(args.backup), Path(args.db))
        print(f"Database restored to: {args.db}")


if __name__ == "__main__":
    main()
