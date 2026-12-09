from job_hunt.database.models import TraceModel
from job_hunt.database.sqlite_engine import Database
from job_hunt.schemas import Trace


class TraceRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def save(self, trace: Trace) -> None:
        with self.database.session() as session:
            existing = session.get(TraceModel, trace.id)
            values = trace.model_dump(mode="json", exclude={"id"})
            if existing is None:
                session.add(TraceModel(id=trace.id, **values))
            else:
                for key, value in values.items():
                    setattr(existing, key, value)
