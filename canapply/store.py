"""Save and count applications. SQLite on your computer, Postgres on a live site."""
from collections import Counter
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    create_engine,
    delete,
    func,
    insert,
    select,
)
from sqlalchemy.exc import IntegrityError

metadata = MetaData()
applications = Table(
    "applications", metadata,
    Column("id", Integer, primary_key=True),
    Column("visitor", String(64), nullable=False),  # A random id from a cookie. No real personal details are kept.
    Column("student", String(80), nullable=False),  # A made-up name.
    Column("job_id", String(80), nullable=False),
    Column("status", String(8), nullable=False),  # The fit when they applied: pass, ask or fail.
    Column("reasons", JSON, nullable=False),  # Why it was not a fit.
    Column("needs", JSON, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("visitor", "job_id", name="one_application_per_job"),
)
SAMPLE = "sample-"


class Store:
    def __init__(self, url: str):
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                url = "postgresql+psycopg://" + url.removeprefix(prefix)
        self.engine = create_engine(url, pool_pre_ping=True)
        metadata.create_all(self.engine)

    def apply(self, visitor: str, student: str, job_id: str, fit: dict, needs: dict) -> bool:
        """Returns False when this student already applied. The database rule decides, so double clicks are safe."""
        reasons = [check["reason"] for check in fit["checks"] if check["status"] == "fail"]
        try:
            with self.engine.begin() as db:
                db.execute(insert(applications).values(
                    visitor=visitor, student=student, job_id=job_id, status=fit["status"], reasons=reasons,
                    needs=needs, created_at=datetime.now(timezone.utc)))
            return True
        except IntegrityError:
            return False

    def withdraw(self, visitor: str, job_id: str) -> bool:
        with self.engine.begin() as db:
            return db.execute(delete(applications).where(
                applications.c.visitor == visitor, applications.c.job_id == job_id)).rowcount > 0

    def of_visitor(self, visitor: str) -> list[dict]:
        query = (select(applications.c.job_id, applications.c.status, applications.c.created_at)
                 .where(applications.c.visitor == visitor).order_by(applications.c.id.desc()))
        with self.engine.connect() as db:
            return [dict(row) for row in db.execute(query).mappings()]

    def clear_samples(self) -> None:
        with self.engine.begin() as db:
            db.execute(delete(applications).where(applications.c.visitor.startswith(SAMPLE)))

    def summary(self) -> dict:
        table = applications.c
        with self.engine.connect() as db:
            counts = db.execute(select(table.job_id, table.status, func.count()).group_by(table.job_id, table.status))
            jobs: dict[str, dict] = {}
            for job_id, status, count in counts:
                job = jobs.setdefault(job_id, {"pass": 0, "ask": 0, "fail": 0})
                job[status] = count
            reasons: dict[str, Counter] = {}
            for job_id, found in db.execute(select(table.job_id, table.reasons).where(table.status == "fail")):
                reasons.setdefault(job_id, Counter()).update(found)
            latest = [dict(row) for row in db.execute(
                select(table.student, table.job_id, table.status, table.created_at)
                .order_by(table.id.desc()).limit(10)).mappings()]
            samples = db.scalar(select(func.count()).where(table.visitor.startswith(SAMPLE)))
        for job_id, job in jobs.items():
            job["total"] = job["pass"] + job["ask"] + job["fail"]
            top = reasons.get(job_id, Counter()).most_common(1)
            job["top_reason"] = {"title": top[0][0], "count": top[0][1]} if top else None
        totals = {key: sum(job[key] for job in jobs.values()) for key in ("total", "pass", "ask", "fail")}
        return {"totals": totals, "jobs": jobs, "latest": latest, "samples": samples}
