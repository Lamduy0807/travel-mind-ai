"""Make and manage accounts. There is no open sign-up, because every plan costs money.

uv run python scripts/user.py create you@example.com
uv run python scripts/user.py password you@example.com   # also signs that account out
uv run python scripts/user.py list

The password is typed when asked, never given on the command line.
"""

import argparse
import getpass
import sys

from sqlalchemy.ext.asyncio import create_async_engine

from travelmind.auth import MIN_PASSWORD_CHARS, hash_password, normalise_email
from travelmind.config import Settings
from travelmind.db.records import Records
from travelmind.db.users import EmailTakenError, UserStore
from travelmind.runtime import run


def ask_password() -> str:
    password = getpass.getpass(f"Password (at least {MIN_PASSWORD_CHARS} characters): ")
    if getpass.getpass("Again: ") != password:
        raise ValueError("the two passwords are not the same")
    return password


async def main(args: argparse.Namespace) -> int:
    engine = create_async_engine(Settings().database_url())
    users = UserStore(engine)
    try:
        if args.command == "list":
            print("\n".join(await users.emails()) or "no accounts yet")
            return 0
        email = normalise_email(args.email)
        if "@" not in email or len(email) > 254:
            print("That is not an email address.")
            return 2
        account = await users.by_email(email)
        if (args.command == "create") is (account is not None):
            print("That account already exists." if account else "There is no such account.")
            return 1
        try:
            hashed = hash_password(ask_password())
        except ValueError as error:
            print(f"Nothing changed: {error}.")
            return 1
        if account:
            await users.set_password(account.id, hashed)
            await Records(engine).log("password_changed", account.id)
            print("Password changed.")
        else:
            try:
                user_id = await users.create(email, hashed)
            except EmailTakenError:
                print("That account already exists.")
                return 1
            await Records(engine).log("account_created", user_id)
            print("Account created.")
        return 0
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Make and manage accounts.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("create", "password"):
        commands.add_parser(name).add_argument("email")
    commands.add_parser("list")
    sys.exit(run(main(parser.parse_args())))
