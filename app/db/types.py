import enum


class JobStatus(str, enum.Enum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"


TERMINAL_STATUSES = {JobStatus.succeeded, JobStatus.failed, JobStatus.cancelled}


class WebhookStatus(str, enum.Enum):
    not_requested = "not_requested"
    pending = "pending"
    delivered = "delivered"
    exhausted = "exhausted"
