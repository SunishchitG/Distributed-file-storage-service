import os
import shutil
from pathlib import Path
from typing import BinaryIO

import boto3
from dotenv import load_dotenv

load_dotenv()

AWS_ACCESS_KEY_ID = os.getenv("AWS_ACCESS_KEY_ID")
AWS_SECRET_ACCESS_KEY = os.getenv("AWS_SECRET_ACCESS_KEY")
AWS_REGION = os.getenv("AWS_REGION")
S3_BUCKET = os.getenv("AWS_BUCKET_NAME")
STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "auto").lower()
LOCAL_STORAGE_ROOT = Path(os.getenv("LOCAL_STORAGE_ROOT", "uploaded_files")).resolve()

_all_aws_settings_present = all(
    [AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_REGION, S3_BUCKET]
)
USE_S3 = STORAGE_BACKEND == "s3" or (
    STORAGE_BACKEND == "auto" and _all_aws_settings_present
)

if USE_S3:
    if not _all_aws_settings_present:
        raise RuntimeError(
            "S3 backend selected but AWS credentials/bucket settings are missing."
        )
    s3 = boto3.client(
        "s3",
        region_name=AWS_REGION,
        aws_access_key_id=AWS_ACCESS_KEY_ID,
        aws_secret_access_key=AWS_SECRET_ACCESS_KEY,
    )
else:
    s3 = None
    LOCAL_STORAGE_ROOT.mkdir(parents=True, exist_ok=True)


def is_remote_storage() -> bool:
    return USE_S3


def _rewind(file_obj: BinaryIO):
    if hasattr(file_obj, "seek"):
        file_obj.seek(0)


def _ensure_local_path(file_path: str) -> Path:
    destination = (LOCAL_STORAGE_ROOT / file_path).resolve()
    try:
        destination.relative_to(LOCAL_STORAGE_ROOT)
    except ValueError:
        raise ValueError("Invalid file path.")
    return destination


def upload_file_obj(file_obj: BinaryIO, file_path: str):
    _rewind(file_obj)
    if USE_S3 and s3:
        s3.upload_fileobj(file_obj, S3_BUCKET, file_path)
        return

    destination = _ensure_local_path(file_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with open(destination, "wb") as dst:
        shutil.copyfileobj(file_obj, dst)


def download_file_obj(file_path: str) -> bytes:
    if USE_S3 and s3:
        obj = s3.get_object(Bucket=S3_BUCKET, Key=file_path)
        return obj["Body"].read()

    local_path = _ensure_local_path(file_path)
    if not local_path.exists():
        raise FileNotFoundError("File not found on local storage.")
    with open(local_path, "rb") as src:
        return src.read()


def get_local_file_path(file_path: str) -> Path:
    return _ensure_local_path(file_path)


def generate_presigned_url(file_path: str, expiration: int = 3600):
    if not (USE_S3 and s3):
        raise RuntimeError("Presigned URLs are only available for the S3 backend.")
    return s3.generate_presigned_url(
        "get_object",
        Params={"Bucket": S3_BUCKET, "Key": file_path},
        ExpiresIn=expiration,
    )
