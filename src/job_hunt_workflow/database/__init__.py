from collections.abc import Callable
from contextlib import AbstractContextManager

from sqlalchemy.orm import Session

from .sqlite_engine import Database

type SessionContext = Callable[[], AbstractContextManager[Session]]

__all__ = ["Database", "SessionContext"]
