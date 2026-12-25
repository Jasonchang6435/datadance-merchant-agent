"""Initialize a separate OSS stack once. Only the operator gets the console password."""
from pathlib import Path
import os
import secrets
import string
import uuid


def console_password():
    groups = (string.ascii_lowercase, string.ascii_uppercase, string.digits, "-_")
    while True:
        candidate = secrets.token_urlsafe(24)
        if all(set(candidate).intersection(group) for group in groups):
            return candidate


def init(directory: Path):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    files = ("stack.env", "agent.env", "login.txt")
    if any((directory / file).exists() for file in files):
        raise FileExistsError("Already initialized. Preserve the existing files and Docker volumes.")
    settings = {k: secrets.token_hex(32) for k in
                ("POSTGRES", "CLICKHOUSE", "SALT", "ENCRYPTION", "SESSION", "CACHE", "STORAGE")}
    settings.update(PUBLIC="pk-lf-" + str(uuid.uuid4()), SECRET="sk-lf-" + str(uuid.uuid4()),
                    EMAIL="operator@merchant.test", PASSWORD=console_password())
    stack = "".join(f"LF_{key}={value}\n" for key, value in settings.items())
    agent = ("LANGFUSE_BASE_URL=http://127.0.0.1:19300\n"
             f"LANGFUSE_PUBLIC_KEY={settings['PUBLIC']}\nLANGFUSE_SECRET_KEY={settings['SECRET']}\n")
    login = f"Email    {settings['EMAIL']}\nPassword {settings['PASSWORD']}\n"
    for filename, value in zip(files, (stack, agent, login)):
        fd = os.open(directory / filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as target:
            target.write(value)


if __name__ == "__main__":
    init(Path(__file__).resolve().parents[1] / "secrets/langfuse")
