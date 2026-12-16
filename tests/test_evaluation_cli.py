"""Offline operations must not configure a real model or exporter."""

from pathlib import Path


def test_validation_has_no_model_or_export_initialization(monkeypatch, capsys):
    from evals import __main__ as cli

    def forbidden(*args, **kwargs):
        raise AssertionError("Offline validation cannot initialize live services.")

    monkeypatch.setattr(cli, "configured_chat_model", forbidden)
    monkeypatch.setattr(cli, "configure_evaluation_telemetry", forbidden)
    assert (
        cli.main(
            [
                "validate",
                "--dataset",
                str(Path(__file__).resolve().parents[1] / "evals/extraction.json"),
            ]
        )
        == 0
    )
    assert "15" in capsys.readouterr().out


def test_failed_trace_preflight_has_nonzero_exit(monkeypatch):
    from contextlib import contextmanager

    from evals import __main__ as cli

    class FailedTelemetry:
        @contextmanager
        def span(self, *args, **kwargs):
            yield {"trace_id": "synthetic"}

        def flush(self):
            return False

    monkeypatch.setattr(
        cli, "configure_evaluation_telemetry", lambda _: (FailedTelemetry(), None)
    )
    assert (
        cli.main(
            ["trace-preflight", "--credentials", "unused", "--experiment", "synthetic"]
        )
        == 1
    )
