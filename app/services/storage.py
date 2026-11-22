"""Receipt storage.

Production: Amazon S3 (private bucket, SSE encryption, presigned GET URLs).
Development: local `instance/uploads` folder when S3_BUCKET_NAME is empty.

Only the object key is stored in the database, never the file itself.
Keys look like: receipts/user_<id>/<yyyy>/<mm>/<uuid>.<ext>
"""
import os
import uuid
from dataclasses import dataclass
from datetime import date

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from flask import current_app
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from ..constants import ALLOWED_RECEIPT_EXTENSIONS

CONTENT_TYPES = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "pdf": "application/pdf"}

# File signatures ("magic bytes") - the extension alone is not trusted.
SIGNATURES = {
    "jpg": [b"\xff\xd8\xff"],
    "jpeg": [b"\xff\xd8\xff"],
    "png": [b"\x89PNG\r\n\x1a\n"],
    "pdf": [b"%PDF-"],
}


class ReceiptError(ValueError):
    pass


class StorageError(RuntimeError):
    pass


@dataclass
class StoredReceipt:
    key: str
    original_filename: str


def validate_receipt(file: FileStorage) -> str:
    """Return the normalised extension or raise ReceiptError."""
    filename = secure_filename(file.filename or "")
    if not filename or "." not in filename:
        raise ReceiptError("Receipt must have a file name ending in .jpg, .jpeg, .png or .pdf.")
    ext = filename.rsplit(".", 1)[1].lower()
    if ext not in ALLOWED_RECEIPT_EXTENSIONS:
        raise ReceiptError("Only JPG, JPEG, PNG and PDF receipts are allowed.")

    head = file.stream.read(16)
    file.stream.seek(0, os.SEEK_END)
    size = file.stream.tell()
    file.stream.seek(0)

    max_bytes = current_app.config["MAX_RECEIPT_MB"] * 1024 * 1024
    if size == 0:
        raise ReceiptError("The receipt file is empty.")
    if size > max_bytes:
        raise ReceiptError(f"Receipts must be {current_app.config['MAX_RECEIPT_MB']} MB or smaller.")
    if not any(head.startswith(sig) for sig in SIGNATURES[ext]):
        raise ReceiptError("The file content doesn't match its extension. Upload a real JPG, PNG or PDF.")
    return ext


def _s3():
    return boto3.client("s3", region_name=current_app.config["AWS_REGION"])


def _use_s3() -> bool:
    return bool(current_app.config["S3_BUCKET_NAME"])


def _local_path(key: str) -> str:
    base = os.path.realpath(current_app.config["LOCAL_UPLOAD_DIR"])
    path = os.path.realpath(os.path.join(base, key))
    if not path.startswith(base + os.sep):
        raise StorageError("Invalid receipt path")
    return path


def save_receipt(file: FileStorage, user_id: int) -> StoredReceipt:
    ext = validate_receipt(file)
    today = date.today()
    key = f"receipts/user_{user_id}/{today:%Y}/{today:%m}/{uuid.uuid4().hex}.{ext}"
    original = secure_filename(file.filename)[:255]

    if _use_s3():
        try:
            _s3().upload_fileobj(
                file.stream,
                current_app.config["S3_BUCKET_NAME"],
                key,
                ExtraArgs={
                    "ContentType": CONTENT_TYPES[ext],
                    "ServerSideEncryption": "AES256",
                    "Metadata": {"user-id": str(user_id)},
                },
            )
        except (BotoCoreError, ClientError) as exc:
            current_app.logger.error("S3 upload failed user_id=%s error=%s", user_id, exc.__class__.__name__)
            raise StorageError("Could not upload the receipt right now. Please try again.") from exc
    else:
        path = _local_path(key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        file.save(path)

    current_app.logger.info("Receipt stored user_id=%s backend=%s", user_id, "s3" if _use_s3() else "local")
    return StoredReceipt(key=key, original_filename=original)


def delete_receipt(key: str | None) -> None:
    if not key:
        return
    try:
        if _use_s3():
            _s3().delete_object(Bucket=current_app.config["S3_BUCKET_NAME"], Key=key)
        else:
            path = _local_path(key)
            if os.path.exists(path):
                os.remove(path)
    except (BotoCoreError, ClientError, OSError, StorageError) as exc:
        # Not fatal for the user; log for cleanup.
        current_app.logger.warning("Receipt delete failed key_prefix=%s error=%s", key.split("/")[1],
                                   exc.__class__.__name__)


def presigned_url(key: str, download_name: str | None = None) -> str:
    params = {"Bucket": current_app.config["S3_BUCKET_NAME"], "Key": key}
    if download_name:
        params["ResponseContentDisposition"] = f'inline; filename="{secure_filename(download_name)}"'
    return _s3().generate_presigned_url(
        "get_object", Params=params, ExpiresIn=current_app.config["PRESIGNED_URL_EXPIRY"]
    )


def local_file(key: str) -> tuple[str, str]:
    path = _local_path(key)
    ext = key.rsplit(".", 1)[-1].lower()
    return path, CONTENT_TYPES.get(ext, "application/octet-stream")


def uses_s3() -> bool:
    return _use_s3()
