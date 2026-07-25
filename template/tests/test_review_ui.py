from fastapi.testclient import TestClient

from api.main import app


def test_review_ui_serves_shell_and_assets() -> None:
    client = TestClient(app)

    page = client.get("/review/")
    assert page.status_code == 200
    assert "审核工作台" in page.text
    assert client.get("/review/app.js").status_code == 200
    assert client.get("/review/styles.css").status_code == 200
