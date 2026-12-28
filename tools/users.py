"""
users.py — sign-in accounts (run on the host PC)
================================================
    python tools/users.py add <name>        add an account, or give it a new password
    python tools/users.py remove <name>
    python tools/users.py list

Or double-click users.bat, which asks. Job Manager can stay running. A new password or a removed account signs that
person out everywhere.
"""
import getpass
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))      # the app folder
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import config                                  # noqa: E402
import db as DB                                # noqa: E402
from jobmanager import signin as SIGNIN        # noqa: E402

USAGE = "Use: add <name>, remove <name> or list."


def add(name, ask=getpass.getpass) -> int:
    with DB.connect() as conn:
        had = SIGNIN.clean_name(name).lower() in [u.lower() for u in SIGNIN.users(conn)]
    password = ask(f"Password ({SIGNIN.PASSWORD_MIN} characters or more, not shown): ")
    if ask("Type it again: ") != password:
        print("The two passwords differ. Nothing was changed.")
        return 1
    try:
        with DB.connect() as conn:
            SIGNIN.set_password(conn, name, password)
            conn.commit()
    except ValueError as e:
        print(f"{e} Nothing was changed.")
        return 1
    print(f"Password changed for {SIGNIN.clean_name(name)}." if had else f"Added {SIGNIN.clean_name(name)}.")
    return 0


def remove(name) -> int:
    with DB.connect() as conn:
        gone = SIGNIN.remove(conn, name)
        conn.commit()
    print(f"Removed {SIGNIN.clean_name(name)}." if gone else f"There is no account called {SIGNIN.clean_name(name)}.")
    return 0 if gone else 1


def listing() -> int:
    with DB.connect() as conn:
        names = SIGNIN.users(conn)
    print("\n".join(names) if names else "No accounts yet.")
    return 0


def main(argv=None, ask=getpass.getpass, reply=input) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not DB.exists():                        # opening it would make an empty one
        print(f"No database was found at {config.DB_PATH}. Run this on the host PC, from the Job Manager folder.")
        return 1
    if not argv:
        argv = [reply("add, remove or list: ").strip().lower()]
        if argv[0] in ("add", "remove"):
            argv.append(reply("Name: ").strip())
    if argv == ["list"]:
        return listing()
    if len(argv) == 2 and argv[0] == "add":
        return add(argv[1], ask)
    if len(argv) == 2 and argv[0] == "remove":
        return remove(argv[1])
    print(USAGE)
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Nothing was changed.")
        sys.exit(1)
