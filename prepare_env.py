"""Generate settings only for this local lab; never overwrite existing credentials."""
import os
import secrets
from pathlib import Path

path = Path(__file__).resolve().with_name(".env")
try:
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
except FileExistsError:
    print("Локальная конфигурация уже существует и не изменена.")
else:
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        file.write("DB_HOST=127.0.0.1\nDB_PORT=55433\nDB_USER=postgres\nDB_NAME=django_db\n")
        file.write(f"DB_PASSWORD={secrets.token_urlsafe(32)}\n")
        file.write(f"DJANGO_SECRET_KEY={secrets.token_urlsafe(50)}\n")
    print("Создана локальная конфигурация .env; она не входит в Git.")
