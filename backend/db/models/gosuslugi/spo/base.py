from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

from .. import SPO_SCHEMA


class Base(DeclarativeBase):
    metadata = MetaData(schema=SPO_SCHEMA)
