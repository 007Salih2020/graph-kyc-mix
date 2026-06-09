"""Serialization helpers."""
import json
from datetime import datetime
from uuid import UUID


class KYCJSONEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, UUID):
            return str(obj)
        if isinstance(obj, datetime):
            return obj.isoformat()
        return super().default(obj)


def to_json(obj: dict) -> str:
    return json.dumps(obj, cls=KYCJSONEncoder, indent=2)
