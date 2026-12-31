import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import DateTime, ForeignKey, String, Text, create_engine, or_, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship

URL = os.getenv("DATABASE_URL", "sqlite:///tickets.db")
engine = create_engine(URL)

Priority = Literal["low", "medium", "high"]
Status = Literal["open", "in_progress", "resolved"]
Category = Literal["network", "account", "hardware", "software", "other"]

# Target resolution time per priority, in hours
SLA_HOURS = {"high": 4, "medium": 24, "low": 72}


def now():
    return datetime.now(timezone.utc)


def utc(value: datetime | None):
    """SQLite drops the timezone, so restore it before sending."""
    if value and value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value


class Base(DeclarativeBase):
    pass


class Ticket(Base):
    __tablename__ = "tickets"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    requester: Mapped[str] = mapped_column(String(60), default="")
    assignee: Mapped[str] = mapped_column(String(60), default="")
    category: Mapped[str] = mapped_column(String(20), default="other")
    priority: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    comments: Mapped[list["Comment"]] = relationship(
        cascade="all, delete-orphan", order_by="Comment.id")


class Comment(Base):
    __tablename__ = "comments"
    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"))
    author: Mapped[str] = mapped_column(String(60))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


Base.metadata.create_all(engine)
app = FastAPI(title="Helpdesk Ticket API", version="2.0")


def db():
    with Session(engine) as session:
        yield session


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class NewTicket(Input):
    title: str = Field(min_length=3, max_length=120)
    description: str = Field("", max_length=2000)
    requester: str = Field("", max_length=60)
    category: Category = "other"
    priority: Priority = "medium"


class Update(Input):
    status: Status | None = None
    priority: Priority | None = None
    assignee: str | None = Field(None, max_length=60)


class NewComment(Input):
    author: str = Field(min_length=1, max_length=60)
    body: str = Field(min_length=1, max_length=2000)


def out(t: Ticket):
    due = utc(t.created_at) + timedelta(hours=SLA_HOURS[t.priority])
    finished = utc(t.resolved_at) or now()
    return {
        "id": t.id, "title": t.title, "description": t.description,
        "requester": t.requester, "assignee": t.assignee,
        "category": t.category, "priority": t.priority, "status": t.status,
        "created_at": utc(t.created_at), "resolved_at": utc(t.resolved_at),
        "due_at": due, "overdue": finished > due,
        "comments": [
            {"id": c.id, "author": c.author, "body": c.body,
             "created_at": utc(c.created_at)}
            for c in t.comments
        ],
    }


def find(s: Session, ticket_id: int) -> Ticket:
    ticket = s.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(404, "Ticket not found")
    return ticket


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(Path(__file__).with_name("index.html"))


@app.get("/health")
def health():
    return {"app": "helpdesk", "status": "ok"}


@app.post("/tickets", status_code=201)
def create(data: NewTicket, s: Session = Depends(db)):
    ticket = Ticket(**data.model_dump())
    s.add(ticket)
    s.commit()
    return out(ticket)


@app.get("/tickets")
def list_tickets(status: Status | None = None, priority: Priority | None = None,
                 q: str | None = None, s: Session = Depends(db)):
    query = select(Ticket).order_by(Ticket.id.desc())
    if status:
        query = query.where(Ticket.status == status)
    if priority:
        query = query.where(Ticket.priority == priority)
    if q:
        query = query.where(or_(Ticket.title.icontains(q, autoescape=True),
                                Ticket.description.icontains(q, autoescape=True)))
    return [out(t) for t in s.scalars(query)]


@app.get("/tickets/{ticket_id}")
def read(ticket_id: int, s: Session = Depends(db)):
    return out(find(s, ticket_id))


@app.patch("/tickets/{ticket_id}")
def update(ticket_id: int, data: Update, s: Session = Depends(db)):
    ticket = find(s, ticket_id)
    for field, value in data.model_dump(exclude_none=True).items():
        old = getattr(ticket, field)
        if old == value:
            continue
        setattr(ticket, field, value)
        ticket.comments.append(Comment(
            author="System",
            body=f"{field.title()}: {old or 'none'} -> {value or 'none'}"))
        if field == "status":
            ticket.resolved_at = now() if value == "resolved" else None
    s.commit()
    return out(ticket)


@app.delete("/tickets/{ticket_id}", status_code=204)
def delete(ticket_id: int, s: Session = Depends(db)):
    s.delete(find(s, ticket_id))
    s.commit()
    return Response(status_code=204)


@app.post("/tickets/{ticket_id}/comments", status_code=201)
def comment(ticket_id: int, data: NewComment, s: Session = Depends(db)):
    ticket = find(s, ticket_id)
    ticket.comments.append(Comment(**data.model_dump()))
    s.commit()
    return out(ticket)


@app.get("/stats")
def stats(s: Session = Depends(db)):
    tickets = [out(t) for t in s.scalars(select(Ticket))]
    hours = [(t["resolved_at"] - t["created_at"]).total_seconds() / 3600
             for t in tickets if t["resolved_at"]]
    return {
        "total": len(tickets),
        **{k: sum(t["status"] == k for t in tickets)
           for k in ("open", "in_progress", "resolved")},
        "overdue": sum(t["overdue"] and t["status"] != "resolved" for t in tickets),
        "avg_resolution_hours": round(sum(hours) / len(hours), 1) if hours else None,
    }
