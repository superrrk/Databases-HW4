from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pymysql
from pymysql.cursors import DictCursor

from .AbstractBaseDataService import AbstractBaseDataService

_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_COMPOSITE_KEY_SEPARATOR = "|"
_ENV_LOADED = False


def _load_env_defaults_from_file() -> None:
    """Populate os.environ from a local .env file if present."""
    global _ENV_LOADED
    if _ENV_LOADED:
        return

    candidates = [
        Path.cwd() / ".env",
        Path(__file__).resolve().parents[2] / ".env",
    ]
    env_path = next((path for path in candidates if path.exists()), None)
    if env_path is None:
        _ENV_LOADED = True
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        os.environ.setdefault(key, value)

    _ENV_LOADED = True


class MySQLDataService(AbstractBaseDataService):
    """MySQL-backed implementation of the AbstractBaseDataService contract."""

    def __init__(self, config: dict) -> None:
        merged_config = self._merge_with_env_defaults(config)
        super().__init__(merged_config)

        self._host = str(merged_config["host"])
        self._port = int(merged_config["port"])
        self._user = str(merged_config["user"])
        self._password = str(merged_config["password"])
        self._database = str(merged_config["database"])
        self._table_name = self._validate_identifier(
            str(merged_config["table_name"]), "table_name"
        )
        self._primary_key_fields = self._get_primary_key_fields(merged_config)

    @staticmethod
    def _merge_with_env_defaults(config: dict) -> dict:
        _load_env_defaults_from_file()
        cfg = dict(config or {})

        def _pick_config_or_env(key: str, env_key: str, fallback: str) -> str:
            value = cfg.get(key)
            if value is not None:
                return str(value)
            env_value = os.getenv(env_key)
            if env_value is not None:
                return env_value
            return fallback

        merged = {
            "host": _pick_config_or_env("host", "MYSQL_HOST", "127.0.0.1"),
            "port": _pick_config_or_env("port", "MYSQL_PORT", "3306"),
            "user": _pick_config_or_env("user", "MYSQL_USER", ""),
            "password": _pick_config_or_env("password", "MYSQL_PASSWORD", ""),
            "database": _pick_config_or_env("database", "MYSQL_DATABASE", ""),
            "table_name": cfg.get("table_name"),
        }
        if not merged["table_name"]:
            raise ValueError("MySQLDataService config requires table_name")
        if not merged["database"]:
            raise ValueError(
                "MySQL database name is required (set MYSQL_DATABASE or pass database)"
            )
        return {**cfg, **merged}

    @staticmethod
    def _validate_identifier(name: str, field_name: str) -> str:
        if not _IDENTIFIER_PATTERN.fullmatch(name):
            raise ValueError(f"Invalid SQL identifier for {field_name}: {name!r}")
        return name

    def _get_primary_key_fields(self, config: dict) -> list[str]:
        primary_key_fields = config.get("primary_key_fields")
        if primary_key_fields is None:
            single = config.get("primary_key_field")
            if single is None:
                raise ValueError(
                    "MySQLDataService config requires primary_key_field or primary_key_fields"
                )
            primary_key_fields = [single]

        if isinstance(primary_key_fields, str):
            primary_key_fields = [primary_key_fields]

        if not isinstance(primary_key_fields, list) or not primary_key_fields:
            raise ValueError("primary_key_fields must be a non-empty list or string")

        return [
            self._validate_identifier(str(field_name), "primary_key_fields")
            for field_name in primary_key_fields
        ]

    def _connect(self) -> pymysql.connections.Connection:
        return pymysql.connect(
            host=self._host,
            port=self._port,
            user=self._user,
            password=self._password,
            database=self._database,
            cursorclass=DictCursor,
            autocommit=True,
        )

    @staticmethod
    def _coerce_write_error(exc: Exception) -> ValueError:
        """Map common DB write errors to ValueError for 4xx responses."""
        if isinstance(exc, (pymysql.err.IntegrityError, pymysql.err.DataError)):
            return ValueError(str(exc))
        return ValueError("Database write failed")

    def _normalize_primary_key_values(self, primary_key: str) -> dict[str, str]:
        if len(self._primary_key_fields) == 1:
            return {self._primary_key_fields[0]: str(primary_key)}

        parts = str(primary_key).split(_COMPOSITE_KEY_SEPARATOR)
        if len(parts) != len(self._primary_key_fields):
            key_list = ", ".join(self._primary_key_fields)
            raise ValueError(
                f"Expected composite key format with {len(self._primary_key_fields)} "
                f"parts for [{key_list}]"
            )
        return {
            field_name: value
            for field_name, value in zip(self._primary_key_fields, parts, strict=True)
        }

    def _encode_primary_key_from_payload(self, payload: Mapping[str, Any]) -> str:
        values: list[str] = []
        for field_name in self._primary_key_fields:
            if field_name not in payload or payload[field_name] is None:
                raise ValueError(
                    f"Missing primary key field {field_name!r} in payload for composite key"
                )
            values.append(str(payload[field_name]))
        return _COMPOSITE_KEY_SEPARATOR.join(values)

    def _build_where_clause(self, template: Mapping[str, Any]) -> tuple[str, list[Any]]:
        if not template:
            return "1=1", []

        clauses: list[str] = []
        values: list[Any] = []
        for key, value in template.items():
            safe_key = self._validate_identifier(str(key), "template key")
            clauses.append(f"`{safe_key}` = %s")
            values.append(value)
        return " AND ".join(clauses), values

    def retrieveByPrimaryKey(self, primary_key: str) -> dict:
        key_values = self._normalize_primary_key_values(primary_key)
        where_sql, values = self._build_where_clause(key_values)
        sql = f"SELECT * FROM `{self._table_name}` WHERE {where_sql} LIMIT 1"

        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(sql, values)
                row = cursor.fetchone()
        return dict(row) if row else {}

    def retrieveByTemplate(self, template: dict) -> list[dict]:
        where_sql, values = self._build_where_clause(template)
        sql = f"SELECT * FROM `{self._table_name}` WHERE {where_sql}"

        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(sql, values)
                rows = cursor.fetchall() or []
        return [dict(row) for row in rows]

    def create(self, payload: dict) -> str:
        if not payload:
            raise ValueError("Cannot create a row from an empty payload")

        safe_payload: dict[str, Any] = {}
        for key, value in payload.items():
            safe_key = self._validate_identifier(str(key), "payload key")
            safe_payload[safe_key] = value

        columns = list(safe_payload.keys())
        placeholders = ", ".join(["%s"] * len(columns))
        quoted_columns = ", ".join(f"`{column}`" for column in columns)
        values = [safe_payload[column] for column in columns]
        sql = (
            f"INSERT INTO `{self._table_name}` ({quoted_columns}) "
            f"VALUES ({placeholders})"
        )

        try:
            with self._connect() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(sql, values)
                    generated_id = cursor.lastrowid
        except Exception as exc:
            raise self._coerce_write_error(exc) from exc

        if len(self._primary_key_fields) == 1:
            key_field = self._primary_key_fields[0]
            if key_field in safe_payload and safe_payload[key_field] is not None:
                return str(safe_payload[key_field])
            if generated_id is not None and int(generated_id) != 0:
                return str(generated_id)
            raise ValueError(
                f"Unable to determine primary key value for inserted row in {self._table_name}"
            )

        return self._encode_primary_key_from_payload(safe_payload)

    def updateByPrimaryKey(self, primary_key: str, payload: dict) -> int:
        if not payload:
            return 0

        safe_payload: dict[str, Any] = {}
        for key, value in payload.items():
            safe_key = self._validate_identifier(str(key), "payload key")
            if safe_key not in self._primary_key_fields:
                safe_payload[safe_key] = value

        if not safe_payload:
            return 0

        set_sql = ", ".join(f"`{key}` = %s" for key in safe_payload)
        set_values = list(safe_payload.values())
        key_values = self._normalize_primary_key_values(primary_key)
        where_sql, where_values = self._build_where_clause(key_values)
        sql = f"UPDATE `{self._table_name}` SET {set_sql} WHERE {where_sql}"

        try:
            with self._connect() as connection:
                with connection.cursor() as cursor:
                    affected = cursor.execute(sql, [*set_values, *where_values])
        except Exception as exc:
            raise self._coerce_write_error(exc) from exc
        return int(affected)

    def deleteByPrimaryKey(self, primary_key: str) -> int:
        key_values = self._normalize_primary_key_values(primary_key)
        where_sql, values = self._build_where_clause(key_values)
        sql = f"DELETE FROM `{self._table_name}` WHERE {where_sql}"

        try:
            with self._connect() as connection:
                with connection.cursor() as cursor:
                    affected = cursor.execute(sql, values)
        except Exception as exc:
            raise self._coerce_write_error(exc) from exc
        return int(affected)
