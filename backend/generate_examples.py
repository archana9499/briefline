from pathlib import Path

from fastapi.testclient import TestClient

from main import app
from demo import segment_count
from documents import sample_pdf

def generate():
    directory = Path(__file__).resolve().parent.parent / "output" / "pdf"
    directory.mkdir(parents=True, exist_ok=True)
    data = sample_pdf()
    (directory / "synthetic-company-guidelines.pdf").write_bytes(data)
    client = TestClient(app)
    response = client.post("/api/meetings", data=dict(project="Warehouse Management System",
        client="Northstar Components", objective="Clarify receiving, stock visibility and reconciliation.",
        industry="Manufacturing", mode="demo", consent="true", participants="Analyst, Warehouse lead", sample="true"))
    response.raise_for_status()
    meeting = response.json()
    path = "/api/meetings/" + meeting["meeting"]["id"]
    headers = {"Authorization": "Bearer " + meeting["token"]}
    try:
        for endpoint in ["/state/start"] + ["/demo"] * segment_count("Manufacturing") + ["/state/end", "/analyse"]:
            client.post(path + endpoint, headers=headers).raise_for_status()
        pdf = client.get(path + "/brd", headers=headers)
        pdf.raise_for_status()
        (directory / "example-warehouse-brd.pdf").write_bytes(pdf.content)
    finally:
        client.delete(path, headers=headers).raise_for_status()

if __name__ == "__main__":
    generate()
