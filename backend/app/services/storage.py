import os
import re
import uuid
from pathlib import Path

from ..config import get_settings


def _safe(key: str) -> str:
    if not re.fullmatch(r"[0-9a-f\-]{36}/[0-9a-f\-]{36}\.(pdf|docx)", key):
        raise ValueError("bad storage key")
    return key


def put(key: str, data: bytes) -> None:
    s = get_settings()
    _safe(key)
    if s.storage_backend == "s3":
        _s3().put_object(Bucket=s.s3_bucket, Key=key, Body=data)
        return
    p = Path(s.storage_local_dir) / key
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    os.chmod(p, 0o600)


def get(key: str) -> bytes:
    s = get_settings()
    _safe(key)
    if s.storage_backend == "s3":
        return _s3().get_object(Bucket=s.s3_bucket, Key=key)["Body"].read()
    return (Path(s.storage_local_dir) / key).read_bytes()


def _s3():
    import boto3
    s = get_settings()
    return boto3.client("s3", endpoint_url=s.s3_endpoint_url, aws_access_key_id=s.s3_access_key,
                        aws_secret_access_key=s.s3_secret_key)


def new_key(owner: uuid.UUID, ext: str) -> str:
    return f"{owner}/{uuid.uuid4()}.{ext}"
