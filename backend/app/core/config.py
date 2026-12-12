import os


def default_auto_create_schema(database_url: str) -> bool:
    """Create tables at startup only for SQLite (development and tests). Other databases use Alembic migrations."""
    return database_url.startswith("sqlite")


def parse_auto_create_schema(value: str | None, database_url: str) -> bool:
    """AUTO_CREATE_SCHEMA override: unset/empty -> default for the database; unknown values are an error."""
    if not value:
        return default_auto_create_schema(database_url)
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"AUTO_CREATE_SCHEMA must be true or false, not {value!r}")



class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./trinetra.db")
    jwt_secret: str = os.getenv("JWT_SECRET", "change-me-in-development")
    jwt_algorithm: str = os.getenv("JWT_ALGORITHM", "HS256")
    access_token_expire_minutes: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60"))
    api_v1_prefix: str = os.getenv("API_V1_PREFIX", "/api/v1")
    # Product version (SemVer, docs/architecture/compatibility-and-versioning.md). 0.x until the first release.
    product_version: str = os.getenv("TRINETRA_VERSION", "0.1.0")
    # AUTO_CREATE_SCHEMA=true|false overrides the default (SQLite only). Production runs `alembic upgrade head`.
    auto_create_schema: bool = parse_auto_create_schema(os.getenv("AUTO_CREATE_SCHEMA"), database_url)


settings = Settings()
