# Web_admin_python/config.py
import os
import pymysql
import pytz
from dotenv import load_dotenv
from flask import current_app

# Load .env automatically for local development
# If .env is not present in production this is harmless
load_dotenv()


class BaseConfig:
    """Common/default settings"""
    SECRET_KEY = os.getenv('SECRET_KEY', None)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SECURE = False
    SESSION_COOKIE_SAMESITE = 'Lax'
    DEBUG = False
    TESTING = False

    # Upload / size defaults
    UPLOAD_FOLDER = os.getenv('UPLOAD_FOLDER', 'uploads')
    MAX_CONTENT_LENGTH = int(os.getenv('MAX_CONTENT_LENGTH', 5 * 1024 * 1024))

    # Database defaults (can be overridden by env or subclass)
    DB_HOST = os.getenv('DB_HOST', 'localhost')
    DB_USER = os.getenv('DB_USER', 'username')
    DB_PASSWORD = os.getenv('DB_PASSWORD', '')
    DB_NAME = os.getenv('DB_NAME', 'database')
    DB_CHARSET = 'utf8mb4'


class DevelopmentConfig(BaseConfig):
    DEBUG = True
    SESSION_COOKIE_SECURE = False


class ProductionConfig(BaseConfig):
    DEBUG = False
    SESSION_COOKIE_SECURE = True
    SECRET_KEY = os.getenv('SECRET_KEY')  # MUST be set in production

    @staticmethod
    def validate():
        if not ProductionConfig.SECRET_KEY:
            raise RuntimeError("SECRET_KEY must be set in production")


def get_config_class(env: str = None):
    """Return the appropriate config class by environment name."""
    env = (env or os.getenv('FLASK_ENV') or os.getenv('APP_ENV') or 'development').lower()
    if env in ('production', 'prod'):
        return ProductionConfig
    return DevelopmentConfig


def get_db_connection():
    """
    Create and return a pymysql connection.
    Prefer values from Flask current_app.config if inside an app context,
    otherwise use environment variables / BaseConfig defaults.
    """
    # Default values
    host = BaseConfig.DB_HOST
    user = BaseConfig.DB_USER
    password = BaseConfig.DB_PASSWORD
    database = BaseConfig.DB_NAME
    charset = BaseConfig.DB_CHARSET

    # If running inside a Flask app context, prefer app.config
    try:
        cfg = current_app.config
        host = cfg.get('DB_HOST', host)
        user = cfg.get('DB_USER', user)
        password = cfg.get('DB_PASSWORD', password)
        database = cfg.get('DB_NAME', database)
        charset = cfg.get('DB_CHARSET', charset)
    except RuntimeError:
        # no Flask app context — fall back to env vars (already loaded via load_dotenv)
        host = os.getenv('DB_HOST', host)
        user = os.getenv('DB_USER', user)
        password = os.getenv('DB_PASSWORD', password)
        database = os.getenv('DB_NAME', database)
        charset = os.getenv('DB_CHARSET', charset)

    try:
        conn = pymysql.connect(
            host=host,
            user=user,
            password=password,
            database=database,
            charset=charset,
            cursorclass=pymysql.cursors.DictCursor
        )
        return conn
    except pymysql.MySQLError as e:
        # Real app: replace prints with logging
        print("Database connection error:", e)
        return None


# Optional helper to apply config to an app (not required but convenient)
def init_app_config(app, env: str = None):
    config_cls = get_config_class(env)
    app.config.from_object(config_cls)
    if config_cls is ProductionConfig:
        ProductionConfig.validate()
