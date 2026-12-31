# Helpdesk Ticket System

IT support ticket tracker: FastAPI, SQLAlchemy, PostgreSQL and a plain JavaScript front end.

## Features

- Kanban board with drag and drop
- Priority-based SLA deadlines (high 4h, medium 24h, low 72h) and overdue flags
- Assignees, comments and automatic change history
- Search, filters, live statistics, CSV export
- Dark mode, mobile layout

## Run

    docker compose up --build

App: http://localhost:8000, API docs: http://localhost:8000/docs

Opened without the API (e.g. static hosting), the page runs in a labelled demo mode
that stores data in the browser.

## Test

    pip install -r requirements.txt
    pytest

Tests use SQLite by default and wipe the database named in DATABASE_URL.

## Upgrading from v1

The database schema changed and there are no migrations. Delete `tickets.db`
(or run `docker compose down -v`) before starting. This erases existing tickets.

## Limitations

No authentication: run locally only, do not expose it publicly.
