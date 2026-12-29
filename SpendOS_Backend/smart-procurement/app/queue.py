"""Names SpendOS uses in Redis.

They are prefixed because the instance may be shared with another app. A Redis
database number separates keys, but pub/sub channels are global to the instance.
"""

QUEUE_NAME = "spendos:queue"


def task_channel(task_id: str) -> str:
    """Pub/sub channel that carries status updates for one task."""
    return f"spendos:task_updates:{task_id}"
