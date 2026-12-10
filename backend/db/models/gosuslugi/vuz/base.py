from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

from .. import VUZ_SCHEMA


class Base(DeclarativeBase):
    metadata = MetaData(schema=VUZ_SCHEMA)
