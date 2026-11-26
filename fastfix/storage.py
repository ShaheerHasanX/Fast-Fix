from io import BytesIO
import logging
import os
import re
from uuid import uuid4

from PIL import Image, ImageOps, UnidentifiedImageError
from starlette.responses import FileResponse, RedirectResponse


MAX_PHOTO = 3 * 1024 * 1024
KEY_PATTERN = re.compile(r"[a-f0-9]{32}\.jpg")
PHOTO_HEADERS = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
logger = logging.getLogger(__name__)


class InvalidPhoto(ValueError):
    pass


class StorageUnavailable(RuntimeError):
    pass


def normalize_photo(stream):
    if stream is None:
        raise InvalidPhoto("Attach a photo to continue.")
    raw = stream.read(MAX_PHOTO + 1)
    if not raw:
        raise InvalidPhoto("Attach a photo to continue.")
    if len(raw) > MAX_PHOTO:
        raise InvalidPhoto("Choose a photo under 3 MB.")
    try:
        with Image.open(BytesIO(raw)) as original:
            if original.format not in {"JPEG", "PNG", "WEBP"}:
                raise InvalidPhoto("Choose a JPEG, PNG, or WebP photo.")
            if original.width * original.height > 24_000_000:
                raise InvalidPhoto("Choose a photo smaller than 24 megapixels.")
            photo = ImageOps.exif_transpose(original)
            photo.thumbnail((1600, 1600))
            photo = photo.convert("RGB")
            photo.info.clear()
            output = BytesIO()
            photo.save(output, format="JPEG", quality=85, optimize=True)
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise InvalidPhoto("The file could not be read as a photo.") from exc
    result = output.getvalue()
    if len(result) > MAX_PHOTO:
        raise InvalidPhoto("Choose a smaller photo.")
    return result


class LocalStorage:
    def __init__(self, directory):
        self.directory = directory

    def put(self, key, data):
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / key
        with path.open("xb") as file:
            file.write(data)

    def delete(self, key):
        (self.directory / key).unlink(missing_ok=True)

    def response(self, key):
        path = self.directory / key
        if not path.is_file():
            return None
        return FileResponse(path, media_type="image/jpeg", headers=PHOTO_HEADERS)


class S3Storage:
    def __init__(self):
        import boto3
        from botocore.config import Config

        self.bucket = os.environ["S3_BUCKET"]
        self.client = boto3.client(
            "s3", endpoint_url=os.getenv("S3_ENDPOINT_URL"),
            region_name=os.getenv("S3_REGION", "us-east-1"),
            config=Config(signature_version="s3v4", connect_timeout=5, read_timeout=10,
                          retries={"total_max_attempts": 2},
                          s3={"addressing_style": os.getenv("S3_ADDRESSING_STYLE", "auto")}),
        )

    def put(self, key, data):
        self.client.put_object(
            Bucket=self.bucket, Key=key, Body=data, ContentType="image/jpeg",
            CacheControl="private, no-store",
        )

    def delete(self, key):
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def response(self, key):
        url = self.client.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=60,
        )
        return RedirectResponse(url, status_code=302, headers=PHOTO_HEADERS)


def make_storage(settings):
    return LocalStorage(settings.photo_dir) if settings.storage == "local" else S3Storage()


def save_photo(conn, storage, data, pending_keys):
    key = f"{uuid4().hex}.jpg"
    pending_keys.append(key)
    try:
        storage.put(key, data)
    except Exception as exc:
        raise StorageUnavailable("The photo could not be saved. Try again.") from exc
    return conn.execute(
        "INSERT INTO photos (object_key, byte_count) VALUES (%s, %s) RETURNING id",
        (key, len(data)),
    ).fetchone()["id"]


def cleanup_photos(storage, keys):
    for key in keys:
        try:
            storage.delete(key)
        except Exception:
            logger.exception("Could not remove orphaned photo %s", key)
