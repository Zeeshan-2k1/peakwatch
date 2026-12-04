"""The only IES-specific code in the backend. Replace mock_client.py with an ONIX client to go live."""
from functools import cache

from app.ies.client import IESClient


@cache
def default_client() -> IESClient:
    """The provider client the app uses. To go live, return an ONIX-backed client here instead."""
    from app.ies.mock_client import MockIESClient  # imported here so importing app.ies stays cheap

    return MockIESClient()
