from sqlalchemy.orm import Session

from job_hunt.database.models import TraceModel
from job_hunt.schemas import Trace


class TraceRepository:
    def __init__(self, db_session: Session) -> None:
        self._db_session = db_session

    def save(self, trace: Trace) -> None:
        existing = self._db_session.get(TraceModel, trace.id)
        values = trace.model_dump(mode="json", exclude={"id"})
        if existing is None:
            self._db_session.add(TraceModel(id=trace.id, **values))
        else:
            for key, value in values.items():
                setattr(existing, key, value)
