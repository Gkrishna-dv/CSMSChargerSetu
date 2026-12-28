from collections.abc import AsyncGenerator
import json
import ssl

from sqlalchemy import event
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from .config import settings


class Base(DeclarativeBase):
    pass


def async_database_settings(raw_url: str) -> tuple[str, dict]:
    """Normalize sync/hosted DATABASE_URL strings for SQLAlchemy asyncio drivers."""
    url = make_url(raw_url)
    connect_args: dict = {}

    if url.drivername in {'postgres', 'postgresql', 'postgresql+psycopg2', 'postgresql+psycopg'}:
        query = dict(url.query)
        sslmode = query.pop('sslmode', None)
        if sslmode is not None:
            mode = (sslmode[0] if isinstance(sslmode, tuple) else str(sslmode)).strip().lower()
            if mode in {'disable', 'false', '0'}:
                connect_args['ssl'] = False
            elif mode in {'require', 'verify-ca', 'verify-full'}:
                tls = ssl.create_default_context()
                if mode == 'require':
                    tls.check_hostname = False
                    tls.verify_mode = ssl.CERT_NONE
                connect_args['ssl'] = tls
        url = url.set(drivername='postgresql+asyncpg', query=query)
    elif url.drivername in {'mysql', 'mysql+pymysql', 'mysql+mysqldb', 'mysql+mysqlconnector'}:
        query = dict(url.query)
        ssl_option = query.pop('ssl', None)
        if ssl_option is not None:
            value = ssl_option[0] if isinstance(ssl_option, tuple) else ssl_option
            try:
                parsed = json.loads(value)
            except (TypeError, json.JSONDecodeError):
                parsed = str(value).strip().lower() not in {'0', 'false', 'no', 'off', ''}
            if isinstance(parsed, dict) and set(parsed) == {'rejectUnauthorized'} and isinstance(parsed['rejectUnauthorized'], bool):
                tls = ssl.create_default_context()
                if not parsed['rejectUnauthorized']:
                    tls.check_hostname = False
                    tls.verify_mode = ssl.CERT_NONE
                connect_args['ssl'] = tls
            elif isinstance(parsed, bool):
                connect_args['ssl'] = parsed
            else:
                raise ValueError('Unsupported DATABASE_URL SSL query format.')
        url = url.set(drivername='mysql+asyncmy', query=query)
    return url.render_as_string(hide_password=False), connect_args


def _configure_sqlite(target_engine) -> None:
    if not target_engine.url.drivername.startswith('sqlite'):
        return

    @event.listens_for(target_engine.sync_engine, 'connect')
    def _set_sqlite_pragma(dbapi_connection, _connection_record):  # pragma: no cover
        cursor = dbapi_connection.cursor()
        cursor.execute('PRAGMA foreign_keys=ON')
        cursor.close()


_database_url, _connect_args = async_database_settings(settings.database_url)
engine = create_async_engine(_database_url, connect_args=_connect_args, echo=False, future=True, pool_pre_ping=True)
_configure_sqlite(engine)
SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as session:
        yield session
