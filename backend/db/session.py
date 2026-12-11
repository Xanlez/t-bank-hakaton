"""Create PostgreSQL engines and provide request-scoped sessions."""

import os
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from .schema import prepare_database as prepare_database


def create_database_engine(database_url: str | None = None) -> Engine:
    url = make_url(database_url or os.environ["DATABASE_URL"])
    socket_dir = os.environ.get("LEGACY_DATABASE_PROXY_SOCKET_DIR")
    if socket_dir and (url.host, url.port) == ("172.23.0.1", 15432) and "host" not in url.query:
        url = url.set(host=socket_dir)
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")
    return create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 3})


def database_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


DatabaseSession = Annotated[Session, Depends(database_session)]
