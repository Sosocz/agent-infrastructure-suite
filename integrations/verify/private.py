"""Compatibility imports for the SDK's host-authorized private observation connector."""

from ais_client.private_observation import (
    REPORTS,
    PrivateObserver,
    publish_private_claim,
    read_private_claim,
)

__all__ = ["REPORTS", "PrivateObserver", "publish_private_claim", "read_private_claim"]
