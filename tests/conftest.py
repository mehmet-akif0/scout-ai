import pytest


@pytest.fixture(autouse=True)
def no_network_logos(monkeypatch):
    """Tests never fetch logos from the internet."""
    from scoutai import logos
    monkeypatch.setattr(logos, "find_logo", lambda website: None)
    monkeypatch.setattr(logos.ensure_logo, "__defaults__", (lambda website: None,))
