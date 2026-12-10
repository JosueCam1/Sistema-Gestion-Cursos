from os import environ

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase

load_dotenv()


class Base(DeclarativeBase):
    pass


def database_engine():
    return create_engine(environ["DATABASE_URL"], pool_pre_ping=True)
