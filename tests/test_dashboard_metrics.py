from jinja2 import Environment, FileSystemLoader

from app.agent.costs import dashboard_summary


class FakeMetricsStore:
    def metrics(self):
        return {"total": 5, "total_shipments": 4, "rescue_actions": 3,
                "rescued_shipments": 2, "contacted": 4, "resolved": 3,
                "desk": 1, "stopped": 0, "channel_sends": 0, "median_hours": 1.5}


def test_cost_and_percentage_use_distinct_shipments(monkeypatch):
    monkeypatch.setattr("app.agent.costs.dotenv_values", lambda _: {})
    monkeypatch.setenv("PILOT_FIXED_COST_INR", "100")
    summary = dashboard_summary(FakeMetricsStore().metrics(), 0)
    assert summary["rescue_pct"] == 50
    assert summary["cost"]["per_rescue"] == 50


def test_unknown_cost_is_displayed_as_not_set(monkeypatch):
    monkeypatch.setattr("app.agent.costs.dotenv_values", lambda _: {})
    for name in ("PILOT_FIXED_COST_INR", "LLM_COST_INR_PER_CALL", "TWILIO_COST_INR_PER_MESSAGE"):
        monkeypatch.delenv(name, raising=False)
    metrics = FakeMetricsStore().metrics()
    summary = dashboard_summary(metrics, 0)
    template = Environment(loader=FileSystemLoader("app/web/templates")).get_template("console.html")
    assert "not set" in template.render(metrics=metrics, rows=[], **summary)
