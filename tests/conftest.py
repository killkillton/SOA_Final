import contextlib
from dataclasses import fields as dataclass_fields
import importlib
import os
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

ROOT_DIR = Path(__file__).resolve().parent.parent
SERVICE_ROOT_PREFIXES = (
    str((ROOT_DIR / "services").resolve()),
    str((ROOT_DIR / "gateway").resolve()),
)


@compiles(PGUUID, "sqlite")
def _compile_uuid_sqlite(_type, _compiler, **_kw) -> str:
    return "CHAR(36)"


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(_type, _compiler, **_kw) -> str:
    return "JSON"


class FakeRedis:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._store: dict[str, str] = {}
        self._expires: dict[str, float] = {}

    def _purge(self, key: str) -> None:
        exp = self._expires.get(key)
        if exp is not None and time.monotonic() >= exp:
            self._store.pop(key, None)
            self._expires.pop(key, None)

    def ping(self) -> bool:
        return True

    def get(self, key: str) -> str | None:
        with self._lock:
            self._purge(key)
            return self._store.get(key)

    def set(
        self,
        key: str,
        value: str,
        nx: bool = False,
        px: int | None = None,
        ex: int | None = None,
    ) -> bool:
        with self._lock:
            self._purge(key)
            if nx and key in self._store:
                return False
            self._store[key] = str(value)
            if px is not None:
                self._expires[key] = time.monotonic() + (px / 1000.0)
            elif ex is not None:
                self._expires[key] = time.monotonic() + float(ex)
            else:
                self._expires.pop(key, None)
            return True

    def setex(self, key: str, seconds: int, value: str) -> bool:
        return self.set(key, value, ex=int(seconds))

    def delete(self, *keys: str) -> int:
        removed = 0
        with self._lock:
            for key in keys:
                if key in self._store:
                    removed += 1
                self._store.pop(key, None)
                self._expires.pop(key, None)
        return removed

    def incr(self, key: str) -> int:
        with self._lock:
            self._purge(key)
            val = int(self._store.get(key, "0")) + 1
            self._store[key] = str(val)
            return val

    def expire(self, key: str, seconds: int) -> bool:
        with self._lock:
            self._purge(key)
            if key not in self._store:
                return False
            self._expires[key] = time.monotonic() + float(seconds)
            return True

    def ttl(self, key: str) -> int:
        with self._lock:
            self._purge(key)
            if key not in self._store:
                return -2
            exp = self._expires.get(key)
            if exp is None:
                return -1
            return max(0, int(exp - time.monotonic()))

    def eval(self, _script: str, numkeys: int, *keys_and_args: str) -> int:
        if numkeys != 1 or len(keys_and_args) < 2:
            return 0
        key, expected_token = keys_and_args[0], str(keys_and_args[1])
        with self._lock:
            self._purge(key)
            if self._store.get(key) == expected_token:
                self._store.pop(key, None)
                self._expires.pop(key, None)
                return 1
            return 0


def _reset_app_import_state(target_dir: Path) -> None:
    for mod_name in list(sys.modules.keys()):
        if mod_name == "app" or mod_name.startswith("app."):
            del sys.modules[mod_name]

    cleaned_path: list[str] = []
    for entry in sys.path:
        try:
            resolved = str(Path(entry).resolve())
        except Exception:
            resolved = entry
        if any(resolved.startswith(prefix) for prefix in SERVICE_ROOT_PREFIXES):
            continue
        cleaned_path.append(entry)

    sys.path[:] = [str(target_dir.resolve()), *cleaned_path]
    importlib.invalidate_caches()


@pytest.fixture()
def load_service():
    @contextlib.contextmanager
    def _loader(rel_path: str):
        target_dir = ROOT_DIR / rel_path
        _reset_app_import_state(target_dir)

        os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
        os.environ["ENABLE_MQ_CONSUMER"] = "false"
        os.environ["AUTH_DEV_MODE"] = "true"
        os.environ["INTERNAL_API_KEY"] = "dev-internal-key"
        os.environ["WEBHOOK_SECRET"] = "dev-webhook-secret"
        os.environ["PII_ENCRYPTION_KEY"] = "dev-pii-key-32-bytes-minimum-len"

        config_mod = importlib.import_module("app.config")
        settings_obj = config_mod.settings
        for attr, val in (
            ("enable_mq_consumer", False),
            ("database_url", "sqlite+pysqlite:///:memory:"),
            ("auth_dev_mode", True),
            ("internal_api_key", "dev-internal-key"),
            ("webhook_secret", "dev-webhook-secret"),
            ("pii_encryption_key", "dev-pii-key-32-bytes-minimum-len"),
        ):
            if hasattr(settings_obj, attr):
                setattr(settings_obj, attr, val)

        has_db = (target_dir / "app" / "database.py").exists()
        test_engine = None
        test_session_local = None
        db_mod = None
        models_mod = None

        if has_db:
            db_mod = importlib.import_module("app.database")
            test_engine = create_engine(
                "sqlite+pysqlite:///:memory:",
                connect_args={"check_same_thread": False},
                poolclass=StaticPool,
            )
            test_session_local = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)
            db_mod.engine = test_engine
            db_mod.SessionLocal = test_session_local
            models_mod = importlib.import_module("app.models")
            db_mod.Base.metadata.create_all(bind=test_engine)

        main_mod = importlib.import_module("app.main")
        fastapi_app = main_mod.app

        if has_db and db_mod is not None and test_session_local is not None:
            def _override_get_db():
                session = test_session_local()
                try:
                    yield session
                finally:
                    session.close()

            fastapi_app.dependency_overrides[db_mod.get_db] = _override_get_db
            if "app.mq" in sys.modules and hasattr(sys.modules["app.mq"], "SessionLocal"):
                sys.modules["app.mq"].SessionLocal = test_session_local

        fake_redis = FakeRedis()
        if (target_dir / "app" / "redis_client.py").exists():
            redis_mod = importlib.import_module("app.redis_client")
            redis_mod.redis_client = fake_redis
            if hasattr(main_mod, "redis_client"):
                main_mod.redis_client = fake_redis
        if (target_dir / "app" / "rate_limit.py").exists():
            rl_mod = importlib.import_module("app.rate_limit")
            rl_mod.redis_client = fake_redis
            rl_mod.reset_memory_limiter()

        security_mod = sys.modules.get("app.security")
        if security_mod is None and (target_dir / "app" / "security.py").exists():
            security_mod = importlib.import_module("app.security")

        services_mod = sys.modules.get("app.services")
        if services_mod is None and (target_dir / "app" / "services.py").exists():
            services_mod = importlib.import_module("app.services")

        def make_actor(
            role: str = "CUSTOMER",
            user_id: uuid.UUID | None = None,
            email: str = "actor@example.com",
            hotel_id: uuid.UUID | None = None,
            customer_segment: str | None = None,
            student_verified: bool = False,
            is_active: bool = True,
        ):
            if security_mod is None or not hasattr(security_mod, "AuthUser"):
                raise RuntimeError("Service does not define security.AuthUser")
            auth_cls = security_mod.AuthUser
            candidate = {
                "user_id": user_id or uuid.uuid4(),
                "email": email,
                "role": role,
                "hotel_id": hotel_id,
                "customer_segment": customer_segment,
                "student_verified": student_verified,
                "is_active": is_active,
            }
            valid_names = {f.name for f in dataclass_fields(auth_cls)}
            return auth_cls(**{k: v for k, v in candidate.items() if k in valid_names})

        def set_actor(
            role: str = "CUSTOMER",
            user_id: uuid.UUID | None = None,
            email: str = "actor@example.com",
            hotel_id: uuid.UUID | None = None,
            customer_segment: str | None = None,
            student_verified: bool = False,
            is_active: bool = True,
        ):
            actor = make_actor(
                role=role,
                user_id=user_id,
                email=email,
                hotel_id=hotel_id,
                customer_segment=customer_segment,
                student_verified=student_verified,
                is_active=is_active,
            )
            fastapi_app.dependency_overrides[security_mod.get_current_user] = lambda: actor
            if hasattr(security_mod, "get_optional_user"):
                fastapi_app.dependency_overrides[security_mod.get_optional_user] = lambda: actor
            return actor

        def clear_actor() -> None:
            if security_mod is not None:
                fastapi_app.dependency_overrides.pop(security_mod.get_current_user, None)
                if hasattr(security_mod, "get_optional_user"):
                    fastapi_app.dependency_overrides.pop(security_mod.get_optional_user, None)

        try:
            with TestClient(fastapi_app) as client:
                yield SimpleNamespace(
                    app=fastapi_app,
                    client=client,
                    session_factory=test_session_local,
                    engine=test_engine,
                    redis=fake_redis,
                    config=config_mod,
                    models=models_mod,
                    services=services_mod,
                    security=security_mod,
                    clients=sys.modules.get("app.clients"),
                    mq=sys.modules.get("app.mq"),
                    main=main_mod,
                    make_actor=make_actor,
                    set_actor=set_actor,
                    clear_actor=clear_actor,
                )
        finally:
            fastapi_app.dependency_overrides.clear()
            if test_engine is not None:
                test_engine.dispose()

    return _loader
