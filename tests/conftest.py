import pytest


@pytest.fixture(autouse=True)
def no_network_logos(monkeypatch):
    """Tests never fetch logos from the internet."""
    from scoutai import logos
    monkeypatch.setattr(logos, "lookup", lambda website: (None, "network off in tests"))
