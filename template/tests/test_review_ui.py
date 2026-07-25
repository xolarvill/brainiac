from fastapi.testclient import TestClient

from api.main import app


def test_review_ui_serves_shell_and_assets() -> None:
    client = TestClient(app)

    page = client.get("/review/")
    assert page.status_code == 200
    assert "审核工作台" in page.text
    assert client.get("/review/app.js").status_code == 200
    assert client.get("/review/styles.css").status_code == 200


def test_review_api_exposes_structured_items_and_evidence() -> None:
    client = TestClient(app)
    product_id = "example-orthopedic-dog-bed"

    review = client.get(f"/products/{product_id}/review")
    evidence = client.get(f"/products/{product_id}/evidence")

    assert review.status_code == 200
    assert review.json()["summary"]["total"] == 2
    assert review.json()["items"][0]["locations"]
    assert evidence.status_code == 200
    assert len(evidence.json()["unlinked_claims"]) == 3
