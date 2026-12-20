"""Backward-compatible re-export from the descriptive implementation module."""

from masim.communication.json_channel import (
    GeneralCommunicationChannel,
    build_message_from_info,
)

__all__ = [
    "GeneralCommunicationChannel",
    "build_message_from_info",
]
