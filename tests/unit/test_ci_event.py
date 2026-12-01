import json

from scripts import send_event


def test_ci_event_sends_commit_and_run_metadata(monkeypatch):
    sent = {}

    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    def fake_urlopen(request, timeout):
        sent["url"] = request.full_url
        sent["payload"] = json.loads(request.data)
        sent["timeout"] = timeout
        return Response()

    monkeypatch.setattr(send_event, "urlopen", fake_urlopen)
    monkeypatch.setattr(
        "sys.argv",
        [
            "send_event.py",
            "ci_run",
            "--result",
            "failure",
            "--commit",
            "abc123",
            "--branch",
            "main",
            "--actor",
            "student",
            "--run-id",
            "42",
        ],
    )
    for key, value in {
        "OPENOBSERVE_URL": "https://observe.example",
        "OPENOBSERVE_ORG": "default",
        "OPENOBSERVE_USER": "writer",
        "OPENOBSERVE_PASSWORD": "not-logged",
    }.items():
        monkeypatch.setenv(key, value)

    assert send_event.main() == 0
    event = sent["payload"][0]
    assert sent["url"] == "https://observe.example/api/default/ci_events/_json"
    assert event["result"] == "failure"
    assert event["commit"] == "abc123"
    assert event["branch"] == "main"
    assert event["actor"] == "student"
    assert event["run_id"] == "42"
    assert "timestamp" in event


def test_ci_event_fails_when_openobserve_credentials_are_missing(monkeypatch, capsys):
    for name in (
        "OPENOBSERVE_URL",
        "OPENOBSERVE_ORG",
        "OPENOBSERVE_USER",
        "OPENOBSERVE_PASSWORD",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(
        "sys.argv",
        [
            "send_event.py",
            "ci_run",
            "--result",
            "success",
            "--commit",
            "abc123",
            "--branch",
            "main",
            "--actor",
            "student",
            "--run-id",
            "42",
        ],
    )

    assert send_event.main() == 2
    assert "Missing required OpenObserve configuration" in capsys.readouterr().err
