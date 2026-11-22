"""Application configuration.

All sensitive values come from environment variables (or a local .env file in
development). Nothing secret is hard-coded here.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _normalise_db_url(url: str) -> str:
    # Some tools emit postgres:// which SQLAlchemy 2 no longer accepts.
    if url.startswith("postgres://"):
        url = "postgresql+psycopg2://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY") or "dev-only-insecure-key"
    SQLALCHEMY_DATABASE_URI = _normalise_db_url(
        os.environ.get("DATABASE_URL") or f"sqlite:///{BASE_DIR / 'instance' / 'expense_tracker.db'}"
    )
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 280}
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    AWS_REGION = os.environ.get("AWS_REGION", "ap-south-1")
    S3_BUCKET_NAME = os.environ.get("S3_BUCKET_NAME", "")
    SNS_TOPIC_ARN = os.environ.get("SNS_TOPIC_ARN", "")
    PRESIGNED_URL_EXPIRY = int(os.environ.get("PRESIGNED_URL_EXPIRY", "300"))

    LOCAL_UPLOAD_DIR = os.environ.get("LOCAL_UPLOAD_DIR", str(BASE_DIR / "instance" / "uploads"))
    MAX_RECEIPT_MB = int(os.environ.get("MAX_RECEIPT_MB", "5"))
    # Request body limit: receipt + form fields.
    MAX_CONTENT_LENGTH = (MAX_RECEIPT_MB + 1) * 1024 * 1024

    CURRENCY_SYMBOL = os.environ.get("CURRENCY_SYMBOL", "₹")
    BUDGET_WARNING_PERCENT = int(os.environ.get("BUDGET_WARNING_PERCENT", "80"))

    AUTO_CREATE_DB = os.environ.get("AUTO_CREATE_DB", "true").lower() == "true"
    WTF_CSRF_TIME_LIMIT = None  # token valid for the session lifetime

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"

    # Number of reverse proxies in front of Gunicorn (ALB + Nginx = 2).
    PROXY_COUNT = int(os.environ.get("PROXY_COUNT", "0"))


class DevelopmentConfig(Config):
    DEBUG = True


class TestingConfig(Config):
    TESTING = True
    SECRET_KEY = "test-secret-key"
    # Set TEST_DATABASE_URL to run the suite against PostgreSQL (same engine as RDS).
    SQLALCHEMY_DATABASE_URI = _normalise_db_url(os.environ.get("TEST_DATABASE_URL", "sqlite:///:memory:"))
    SQLALCHEMY_ENGINE_OPTIONS = {}
    WTF_CSRF_ENABLED = False
    S3_BUCKET_NAME = ""
    SNS_TOPIC_ARN = ""


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true"
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE
    PROXY_COUNT = int(os.environ.get("PROXY_COUNT", "2"))

    @classmethod
    def validate(cls):
        missing = [k for k in ("SECRET_KEY", "DATABASE_URL") if not os.environ.get(k)]
        if missing:
            raise RuntimeError(f"Missing required production environment variables: {', '.join(missing)}")


def apply_runtime_env(app_config: dict, config_name: str) -> None:
    """Re-read environment variables when the app is created.

    Class attributes above are evaluated once at import time; this makes sure
    values set later (e.g. by systemd, Docker or tests) are always honoured.
    """
    if config_name == "testing":
        return
    env = os.environ
    if env.get("SECRET_KEY"):
        app_config["SECRET_KEY"] = env["SECRET_KEY"]
    if env.get("DATABASE_URL"):
        app_config["SQLALCHEMY_DATABASE_URI"] = _normalise_db_url(env["DATABASE_URL"])
    for key in ("AWS_REGION", "S3_BUCKET_NAME", "SNS_TOPIC_ARN", "LOCAL_UPLOAD_DIR", "CURRENCY_SYMBOL"):
        if key in env:
            app_config[key] = env[key]


config_by_name = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
