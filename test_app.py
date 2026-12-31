from fastapi.testclient import TestClient

from app import Base, app, engine

client = TestClient(app)


def setup_function():
    # wipes the test database: never point DATABASE_URL at real data
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


def new(**fields):
    return client.post("/tickets", json={"title": "Wi-Fi down", **fields}).json()


def test_create_update_and_stats():
    ticket = new(priority="high")
    r = client.patch(f"/tickets/{ticket['id']}", json={"status": "resolved"})
    assert r.json()["status"] == "resolved"
    assert r.json()["resolved_at"]
    assert r.json()["comments"][0]["author"] == "System"
    stats = client.get("/stats").json()
    assert (stats["total"], stats["resolved"], stats["overdue"]) == (1, 1, 0)
    assert client.get("/tickets?status=open").json() == []


def test_search_and_filter():
    new(priority="low", description="Library building")
    new(title="Password reset", priority="high")
    assert len(client.get("/tickets?q=library").json()) == 1
    assert len(client.get("/tickets?priority=high").json()) == 1
    assert client.get("/tickets?q=%25").json() == []


def test_comment_and_delete():
    url = f"/tickets/{new()['id']}"
    r = client.post(url + "/comments", json={"author": "Ana", "body": "On it"})
    assert r.status_code == 201 and r.json()["comments"][0]["body"] == "On it"
    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404


def test_rejects_bad_input():
    assert client.post("/tickets", json={"title": "x"}).status_code == 422
    assert client.post("/tickets", json={"title": "     "}).status_code == 422


def test_missing_ticket():
    assert client.patch("/tickets/999", json={"status": "open"}).status_code == 404
