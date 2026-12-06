from job_hunt_workflow.database.models import EventLogModel
from job_hunt_workflow.database.sqlite_engine import Database
from job_hunt_workflow.schemas import EventLog


class EventLogRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def save(self, event: EventLog) -> None:
        with self.database.session() as session:
            existing = session.get(EventLogModel, event.id)
            values = event.model_dump(mode="json", exclude={"id"})
            if existing is None:
                session.add(EventLogModel(id=event.id, **values))
            else:
                for key, value in values.items():
                    setattr(existing, key, value)
