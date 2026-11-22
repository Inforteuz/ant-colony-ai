"""Generate a password hash locally, without passing passwords in argv/history."""
import getpass

from ant_colony.web_security import hash_password


def main():
    password = getpass.getpass("Administrator password (at least 12 characters): ")
    if password != getpass.getpass("Repeat password: "):
        raise SystemExit("Passwords do not match")
    try:
        encoded = hash_password(password)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    print("Save this line in your private .env file, then restart the server:")
    print(f"ANT_ADMIN_PASSWORD_HASH='{encoded}'")


if __name__ == "__main__":
    main()
