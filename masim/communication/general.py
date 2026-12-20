"""Backward-compatible re-export from the implementation module."""

from masim.communication.implementation import (
    GeneralCommunicationChannel,
    build_message_from_info,
)

__all__ = [
    "GeneralCommunicationChannel",
    "build_message_from_info",
]
