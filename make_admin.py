import argparse
from contextlib import closing

from database import get_connection


def make_admin(username):
    with closing(get_connection()) as conn, conn:
        result = conn.execute("UPDATE users SET role='admin' WHERE username=?", (username,))
        return result.rowcount == 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Promote an existing prototype user.")
    parser.add_argument("username", nargs="?", default="admin1")
    username = parser.parse_args().username
    if not make_admin(username):
        parser.exit(1, "User not found\n")
    print(f"{username} is now an admin!")
