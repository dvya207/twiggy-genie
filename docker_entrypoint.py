"""Prepare the persistent database directory, then run the app as twiggy."""

import os
import pwd
import sys
from pathlib import Path


APP_DIR = Path("/app")
DEFAULT_DB_PATH = Path("/var/lib/twiggy/twiggy.sqlite3")


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit("Expected a command after the container entrypoint")

    if os.geteuid() == 0:
        db_path = Path(os.environ.get("TWIGGY_DB_PATH", str(DEFAULT_DB_PATH))).expanduser()
        if not db_path.is_absolute():
            db_path = APP_DIR / db_path
        db_directory = db_path.parent
        db_directory.mkdir(parents=True, exist_ok=True, mode=0o700)

        app_user = pwd.getpwnam("twiggy")
        os.chown(db_directory, app_user.pw_uid, app_user.pw_gid)
        db_directory.chmod(0o700)
        os.setgroups([])
        os.setgid(app_user.pw_gid)
        os.setuid(app_user.pw_uid)

    os.execvp(sys.argv[1], sys.argv[1:])


if __name__ == "__main__":
    main()
