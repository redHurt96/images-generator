import uuid


def new_job_id() -> uuid.UUID:
    return uuid.uuid4()
