"""Drops and recreates the end-to-end database, so every run starts empty.

Run before `manage.py migrate` with config.settings.e2e. Refuses any name outside the
test_baithak pattern the app user is granted (docker/mysql/01-test-database-grants.sql).
"""

import os

import MySQLdb  # type: ignore[import-untyped]

NAME = os.environ.get("MYSQL_DATABASE", "test_baithak_e2e")
if not NAME.startswith("test_baithak_e2e"):
    raise SystemExit(f"Refusing to drop {NAME!r}: not an end-to-end database.")

connection = MySQLdb.connect(
    host=os.environ.get("MYSQL_HOST", "127.0.0.1"),
    port=int(os.environ.get("MYSQL_PORT", "3306")),
    user=os.environ.get("MYSQL_USER", "baithak"),
    password=os.environ.get("MYSQL_PASSWORD", "baithak"),
)
cursor = connection.cursor()
cursor.execute(f"DROP DATABASE IF EXISTS `{NAME}`")
cursor.execute(f"CREATE DATABASE `{NAME}` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci")
connection.close()
print(f"{NAME} is empty")
