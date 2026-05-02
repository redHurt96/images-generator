from app.db.types import JobStatus
from app.services.runpod import map_runpod_status


def test_maps_known_states() -> None:
    assert map_runpod_status("IN_QUEUE") == JobStatus.queued
    assert map_runpod_status("IN_PROGRESS") == JobStatus.running
    assert map_runpod_status("COMPLETED") == JobStatus.succeeded
    assert map_runpod_status("FAILED") == JobStatus.failed
    assert map_runpod_status("CANCELLED") == JobStatus.cancelled
    assert map_runpod_status("TIMED_OUT") == JobStatus.failed


def test_unknown_state_defaults_to_running() -> None:
    assert map_runpod_status("MYSTERY") == JobStatus.running


def test_case_insensitive() -> None:
    assert map_runpod_status("in_queue") == JobStatus.queued
