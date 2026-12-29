PERF = {"X-Principal": "perf-01"}
SRE = {"X-Principal": "sre-01"}
CAP = {"X-Principal": "cap-01"}


def test_health_live(client):
    assert client.get("/health/live").json() == {"status": "ok"}


def test_missing_principal_is_unauthenticated(client):
    assert client.post("/v1/benchmarks", json={}).status_code == 401


def test_sre_cannot_run_a_benchmark_but_perf_can(client):
    assert client.post("/v1/benchmarks", json={"session_size": "small"}, headers=SRE).status_code == 403
    r = client.post("/v1/benchmarks", json={"session_size": "small"}, headers=PERF)
    assert r.status_code == 201 and r.json()["knee_lower"] >= 100


def test_invalid_session_size_is_rejected(client):
    assert client.post("/v1/benchmarks", json={"session_size": "huge"}, headers=PERF).status_code == 422


def test_report_endpoint_returns_plain_text_and_404_when_missing(client):
    run = client.post("/v1/benchmarks", json={"session_size": "medium"}, headers=PERF).json()
    text = client.get(f"/v1/benchmarks/{run['id']}/report", headers=CAP)
    assert text.status_code == 200 and "Bottleneck" in text.text
    assert client.get("/v1/benchmarks/missing/report", headers=CAP).status_code == 404


def test_capacity_table_for_planner(client):
    client.post("/v1/benchmarks", json={"session_size": "large"}, headers=PERF)
    rows = client.get("/v1/capacity-table", headers=CAP).json()
    assert rows and rows[0]["session_size"] == "large"


def test_throttling_drill_is_sre_only_and_validates_the_window(client):
    body = {"fault_start_s": 60, "fault_end_s": 240, "horizon_s": 600}
    assert client.post("/v1/fault-drills/throttling", json=body, headers=PERF).status_code == 403
    r = client.post("/v1/fault-drills/throttling", json=body, headers=SRE)
    assert r.status_code == 201 and r.json()["passed"] is True
    bad = client.post("/v1/fault-drills/throttling", json={"fault_start_s": 300, "fault_end_s": 100}, headers=SRE)
    assert bad.status_code == 422


def test_openapi_documents_every_route(client):
    spec = client.get("/openapi.json").json()
    for path in ("/v1/benchmarks", "/v1/benchmarks/{run_id}/report", "/v1/capacity-table", "/v1/fault-drills/throttling"):
        assert path in spec["paths"]
        assert "summary" in next(iter(spec["paths"][path].values()))
