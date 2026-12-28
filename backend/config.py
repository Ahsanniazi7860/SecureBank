"""Application configuration.

All secrets and environment-specific values come from environment variables
(see .env.example). Three configurations exist:

* DevelopmentConfig - localhost, HTTP allowed, demo OTP display enabled.
* ProductionConfig  - HTTPS enforced, HSTS, secure cookies, no demo OTP display.
* TestingConfig     - in-memory SQLite, CSRF/limiter toggles for the test-suite.
"""
import os
import secrets
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _bool(name, default=False):
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


class BaseConfig:
    BRAND_NAME = os.environ.get("BRAND_NAME", "SecureBank")
    BRAND_TAGLINE = "Secure Banking. Smarter Session Protection."
    CONSENT_VERSION = "1.0"          # change this when the privacy notice changes
    BEHAVIOR_RETENTION_DAYS = int(os.environ.get("BEHAVIOR_RETENTION_DAYS", 90))
    # --- Core -----------------------------------------------------------
    SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        "mysql+pymysql://root:@localhost:3306/securebank_ai?charset=utf8mb4",
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 280}

    # --- Sessions & cookies ---------------------------------------------
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=int(os.environ.get("SESSION_LIFETIME_MIN", 30)))
    SESSION_IDLE_TIMEOUT_MIN = int(os.environ.get("SESSION_IDLE_TIMEOUT_MIN", 20))
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    WTF_CSRF_TIME_LIMIT = 3600 * 4

    # --- Rate limiting ----------------------------------------------------
    RATELIMIT_ENABLED = True
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_HEADERS_ENABLED = True
    RATELIMIT_DEFAULT = "400 per hour;120 per minute"
    LOGIN_RATE_LIMIT = os.environ.get("LOGIN_RATE_LIMIT", "5 per minute;30 per hour")
    API_RATE_LIMIT = os.environ.get("API_RATE_LIMIT", "40 per minute")

    # --- Account lockout -----------------------------------------------------
    MAX_FAILED_LOGINS = 5
    LOCKOUT_MINUTES = 15

    # --- Security headers (Flask-Talisman) ------------------------------------
    FORCE_HTTPS = False
    TRUST_PROXY = _bool("TRUST_PROXY", False)

    # --- Behavioural security -----------------------------------------------------
    RISK_MEDIUM_THRESHOLD = float(os.environ.get("RISK_MEDIUM_THRESHOLD", 40))
    RISK_HIGH_THRESHOLD = float(os.environ.get("RISK_HIGH_THRESHOLD", 70))
    RISK_EMA_ALPHA = float(os.environ.get("RISK_EMA_ALPHA", 0.6))
    MIN_EVENTS_FOR_SCORING = int(os.environ.get("MIN_EVENTS_FOR_SCORING", 5))
    BEHAVIOR_BATCH_SECONDS = int(os.environ.get("BEHAVIOR_BATCH_SECONDS", 15))
    VERIFIED_GRACE_SECONDS = 120   # after successful verification, do not re-challenge immediately
    OTP_TTL_SECONDS = 300
    OTP_MAX_ATTEMPTS = 3
    # Demo only: the simulated "SMS" code is returned once in the API response so a
    # presenter can complete verification. Production deployments must set False.
    DEMO_OTP_DISPLAY = _bool("DEMO_OTP_DISPLAY", True)

    # --- Banking (all simulated) ----------------------------------------------------
    HIGH_VALUE_TRANSFER_PKR = 100000       # always needs step-up verification
    INTERBANK_FEE_PKR = 25
    MODEL_PATH = str(BASE_DIR / "backend" / "ml" / "artifacts" / "isolation_forest.joblib")
    METRICS_PATH = str(BASE_DIR / "docs" / "model_metrics.json")


class DevelopmentConfig(BaseConfig):
    DEBUG = True
    ENV_NAME = "development"


class ProductionConfig(BaseConfig):
    DEBUG = False
    ENV_NAME = "production"
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True
    FORCE_HTTPS = True
    DEMO_OTP_DISPLAY = False          # never configurable in production


class TestingConfig(BaseConfig):
    TESTING = True
    ENV_NAME = "testing"
    SQLALCHEMY_DATABASE_URI = os.environ.get("TEST_DATABASE_URL", "sqlite://")
    SQLALCHEMY_ENGINE_OPTIONS = {}
    WTF_CSRF_ENABLED = False
    RATELIMIT_ENABLED = False
    DEMO_OTP_DISPLAY = True
    SECRET_KEY = "testing-secret-key-not-for-production"


CONFIGS = {"development": DevelopmentConfig, "production": ProductionConfig, "testing": TestingConfig}


def get_config(name=None):
    name = (name or os.environ.get("APP_ENV", "development")).strip().lower()
    if name not in CONFIGS:          # a typo must never fall back to the insecure development settings
        raise RuntimeError(f"Unknown APP_ENV '{name}'. Use development, production or testing.")
    return CONFIGS[name]


def validate_production(config):
    """Refuse to start production with unsafe settings."""
    problems = []
    key = os.environ.get("SECRET_KEY", "")
    if len(key) < 32 or "change-me" in key:
        problems.append("SECRET_KEY must be set to a random value of at least 32 characters")
    url = os.environ.get("DATABASE_URL", "")
    if not url or "change-me" in url:
        problems.append("DATABASE_URL must be set with a real password")
    if _bool("SEED_DEMO"):
        problems.append("SEED_DEMO must be 0: demo accounts are not allowed")
    if config["DEMO_OTP_DISPLAY"]:
        problems.append("DEMO_OTP_DISPLAY must be off")
    if problems:
        raise RuntimeError("Unsafe production configuration: " + "; ".join(problems))
