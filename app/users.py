import logging
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Any

import bcrypt
from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DATABASE_PATH = Path(os.getenv("DATABASE_PATH", "/tmp/clima-demo.db"))
SESSION_MAX_AGE_SECONDS = int(os.getenv("SESSION_MAX_AGE_SECONDS", "28800"))
logger = logging.getLogger("clima.auth")
router = APIRouter(prefix="/api")
_DUMMY_PASSWORD_HASH = bcrypt.hashpw(secrets.token_bytes(32), bcrypt.gensalt())
_PASSWORD_BYTES_LIMIT = 72


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("El nombre es obligatorio")
        return normalized

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        try:
            validated = validate_email(value.strip(), check_deliverability=False)
        except EmailNotValidError as error:
            raise ValueError("El correo electrónico no es válido") from error
        return validated.normalized.casefold()

    @field_validator("password")
    @classmethod
    def validate_password_bytes(cls, value: str) -> str:
        if len(value.encode("utf-8")) > _PASSWORD_BYTES_LIMIT:
            raise ValueError("La contraseña no puede superar 72 bytes UTF-8")
        return value


class UserLogin(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        try:
            validated = validate_email(value.strip(), check_deliverability=False)
        except EmailNotValidError as error:
            raise ValueError("El correo electrónico no es válido") from error
        return validated.normalized.casefold()

    @field_validator("password")
    @classmethod
    def validate_password_bytes(cls, value: str) -> str:
        if len(value.encode("utf-8")) > _PASSWORD_BYTES_LIMIT:
            raise ValueError("La contraseña no puede superar 72 bytes UTF-8")
        return value


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=100)
    email: str | None = Field(default=None, min_length=3, max_length=254)
    password: str | None = Field(default=None, min_length=12)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("El nombre es obligatorio")
        return normalized

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            validated = validate_email(value.strip(), check_deliverability=False)
        except EmailNotValidError as error:
            raise ValueError("El correo electrónico no es válido") from error
        return validated.normalized.casefold()

    @field_validator("password")
    @classmethod
    def validate_password_bytes(cls, value: str | None) -> str | None:
        if value is not None and len(value.encode("utf-8")) > _PASSWORD_BYTES_LIMIT:
            raise ValueError("La contraseña no puede superar 72 bytes UTF-8")
        return value

    @model_validator(mode="after")
    def require_a_change(self) -> "UserUpdate":
        if not self.model_fields_set:
            raise ValueError("Indica al menos un campo para actualizar")
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Los campos enviados no pueden ser nulos")
        return self


class UserResponse(BaseModel):
    id: int
    name: str
    email: str
    created_at: str


def initialize_users_database() -> None:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH)
    try:
        cursor = connection.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS auth_sessions (
                session_hash TEXT PRIMARY KEY,
                user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                csrf_token TEXT NOT NULL,
                expires_at TEXT NOT NULL
            )
            """
        )
        connection.commit()
    finally:
        connection.close()


def _connect() -> sqlite3.Connection:
    connection = sqlite3.connect(DATABASE_PATH, timeout=5)
    connection.row_factory = sqlite3.Row
    cursor = connection.cursor()
    cursor.execute("PRAGMA foreign_keys = ON")
    return connection


def _public_user(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "created_at": row["created_at"],
    }


def _fetch_user_by_id(user_id: int) -> sqlite3.Row | None:
    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute(
            "SELECT id, name, email, password_hash, created_at FROM users WHERE id = ?",
            (user_id,),
        )
        return cursor.fetchone()
    finally:
        connection.close()


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def _password_matches(password: str, password_hash: str | bytes) -> bool:
    encoded_password = password.encode("utf-8")
    encoded_hash = (
        password_hash.encode("ascii") if isinstance(password_hash, str) else password_hash
    )
    try:
        return bcrypt.checkpw(encoded_password, encoded_hash)
    except ValueError:
        return False


def _session_hash(session_id: str) -> str:
    return sha256(session_id.encode("utf-8")).hexdigest()


def _lookup_session(request: Request) -> sqlite3.Row | None:
    session_id = request.session.get("sid")
    if not isinstance(session_id, str):
        return None

    now = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT session_hash, user_id, csrf_token, expires_at
            FROM auth_sessions
            WHERE session_hash = ? AND expires_at > ?
            """,
            (_session_hash(session_id), now),
        )
        return cursor.fetchone()
    finally:
        connection.close()


def _create_session(user_id: int | None) -> tuple[str, str]:
    session_id = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    expires_at = (now + timedelta(seconds=SESSION_MAX_AGE_SECONDS)).isoformat(
        timespec="microseconds"
    )
    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute(
            "DELETE FROM auth_sessions WHERE expires_at <= ?",
            (now.isoformat(timespec="microseconds"),),
        )
        cursor.execute(
            """
            INSERT INTO auth_sessions (session_hash, user_id, csrf_token, expires_at)
            VALUES (?, ?, ?, ?)
            """,
            (_session_hash(session_id), user_id, csrf_token, expires_at),
        )
        connection.commit()
    finally:
        connection.close()
    return session_id, csrf_token


def _revoke_session(session_id: str | None) -> None:
    if not session_id:
        return
    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute(
            "DELETE FROM auth_sessions WHERE session_hash = ?",
            (_session_hash(session_id),),
        )
        connection.commit()
    finally:
        connection.close()


def require_csrf(
    request: Request,
    csrf_token: Annotated[str | None, Header(alias="X-CSRF-Token")] = None,
) -> None:
    session = _lookup_session(request)
    expected = session["csrf_token"] if session is not None else None
    if not expected or not csrf_token or not secrets.compare_digest(expected, csrf_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Token CSRF inválido o ausente",
        )


def get_current_user(request: Request) -> dict[str, Any]:
    session = _lookup_session(request)
    user_id = session["user_id"] if session is not None else None
    if not isinstance(user_id, int):
        request.session.clear()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Debes iniciar sesión",
            headers={"WWW-Authenticate": "Session"},
        )

    row = _fetch_user_by_id(user_id)
    if row is None:
        request.session.clear()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="La sesión ya no es válida",
            headers={"WWW-Authenticate": "Session"},
        )
    return _public_user(row)


CurrentUser = Annotated[dict[str, Any], Depends(get_current_user)]
CsrfProtected = Annotated[None, Depends(require_csrf)]


@router.get("/auth/csrf")
def csrf_token(request: Request) -> dict[str, str]:
    session = _lookup_session(request)
    if session is None:
        session_id, token = _create_session(user_id=None)
        request.session.clear()
        request.session["sid"] = session_id
        return {"csrf_token": token}
    return {"csrf_token": session["csrf_token"]}


@router.post(
    "/auth/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_user(
    user: UserCreate,
    request: Request,
    _: CsrfProtected,
) -> dict[str, Any]:
    password_hash = _hash_password(user.password)
    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute(
            """
            INSERT INTO users (name, email, password_hash)
            VALUES (?, ?, ?)
            """,
            (user.name, user.email, password_hash),
        )
        connection.commit()
        user_id = cursor.lastrowid
        cursor.execute(
            "SELECT id, name, email, created_at FROM users WHERE id = ?",
            (user_id,),
        )
        row = cursor.fetchone()
    except sqlite3.IntegrityError as error:
        connection.rollback()
        logger.warning(
            "user_registration_failed",
            extra={"event": "user_registration_failed", "reason": "email_conflict"},
        )
        raise HTTPException(status_code=409, detail="El correo ya está registrado") from error
    finally:
        connection.close()

    logger.info(
        "user_registered",
        extra={"event": "user_registered", "user_id": user_id},
    )
    return _public_user(row)


@router.post("/auth/login", response_model=UserResponse)
def login(
    credentials: UserLogin,
    request: Request,
    _: CsrfProtected,
) -> dict[str, Any]:
    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute(
            "SELECT id, name, email, password_hash, created_at FROM users WHERE email = ?",
            (credentials.email,),
        )
        row = cursor.fetchone()
    finally:
        connection.close()

    password_hash = row["password_hash"] if row is not None else _DUMMY_PASSWORD_HASH
    if not _password_matches(credentials.password, password_hash):
        logger.warning(
            "user_login_failed",
            extra={"event": "user_login_failed", "reason": "invalid_credentials"},
        )
        raise HTTPException(status_code=401, detail="Correo o contraseña incorrectos")

    previous_session_id = request.session.get("sid")
    _revoke_session(previous_session_id)
    session_id, _ = _create_session(user_id=row["id"])
    request.session.clear()
    request.session["sid"] = session_id
    logger.info(
        "user_login_succeeded",
        extra={"event": "user_login_succeeded", "user_id": row["id"]},
    )
    return _public_user(row)


@router.get("/auth/me", response_model=UserResponse)
def current_session(user: CurrentUser) -> dict[str, Any]:
    return user


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, _: CsrfProtected) -> Response:
    session = _lookup_session(request)
    user_id = session["user_id"] if session is not None else None
    session_id = request.session.get("sid")
    _revoke_session(session_id)
    request.session.clear()
    if user_id is not None:
        logger.info(
            "user_logged_out",
            extra={"event": "user_logged_out", "user_id": user_id},
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/users", response_model=list[UserResponse])
def list_users(_: CurrentUser) -> list[dict[str, Any]]:
    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute("SELECT id, name, email, created_at FROM users ORDER BY id")
        rows = cursor.fetchall()
        return [_public_user(row) for row in rows]
    finally:
        connection.close()


@router.post(
    "/users",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_user(
    user: UserCreate,
    actor: CurrentUser,
    _: CsrfProtected,
) -> dict[str, Any]:
    password_hash = _hash_password(user.password)
    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            (user.name, user.email, password_hash),
        )
        connection.commit()
        user_id = cursor.lastrowid
        cursor.execute(
            "SELECT id, name, email, created_at FROM users WHERE id = ?",
            (user_id,),
        )
        row = cursor.fetchone()
    except sqlite3.IntegrityError as error:
        connection.rollback()
        raise HTTPException(status_code=409, detail="El correo ya está registrado") from error
    finally:
        connection.close()

    logger.info(
        "user_created",
        extra={
            "event": "user_created",
            "actor_user_id": actor["id"],
            "user_id": user_id,
        },
    )
    return _public_user(row)


@router.get("/users/{user_id}", response_model=UserResponse)
def get_user(user_id: int, _: CurrentUser) -> dict[str, Any]:
    row = _fetch_user_by_id(user_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    return _public_user(row)


@router.put("/users/{user_id}", response_model=UserResponse)
def update_user(
    user_id: int,
    user: UserUpdate,
    actor: CurrentUser,
    _: CsrfProtected,
) -> dict[str, Any]:
    existing = _fetch_user_by_id(user_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    changes = user.model_dump(exclude_unset=True)
    updates: list[str] = []
    values: list[str] = []
    for field in ("name", "email"):
        if field in changes:
            updates.append(f"{field} = ?")
            values.append(changes[field])
    if "password" in changes:
        updates.append("password_hash = ?")
        values.append(_hash_password(changes["password"]))
    values.append(str(user_id))

    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute(
            f"UPDATE users SET {', '.join(updates)} WHERE id = ?",
            tuple(values),
        )
        connection.commit()
        cursor.execute(
            "SELECT id, name, email, created_at FROM users WHERE id = ?",
            (user_id,),
        )
        row = cursor.fetchone()
    except sqlite3.IntegrityError as error:
        connection.rollback()
        raise HTTPException(status_code=409, detail="El correo ya está registrado") from error
    finally:
        connection.close()

    logger.info(
        "user_updated",
        extra={
            "event": "user_updated",
            "actor_user_id": actor["id"],
            "user_id": user_id,
            "updated_fields": sorted(changes),
        },
    )
    return _public_user(row)


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: int,
    actor: CurrentUser,
    _: CsrfProtected,
) -> Response:
    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute("DELETE FROM users WHERE id = ?", (user_id,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Usuario no encontrado")
        connection.commit()
    finally:
        connection.close()

    logger.info(
        "user_deleted",
        extra={
            "event": "user_deleted",
            "actor_user_id": actor["id"],
            "user_id": user_id,
        },
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
