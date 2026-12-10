"""Optional MinIO object storage wrapper with lazy SDK import, typed errors, and async facade."""

from __future__ import annotations

import asyncio
from contextlib import nullcontext
from datetime import timedelta
import hashlib
import io
import os
from pathlib import Path
import re
from typing import Any, Optional
from weakref import WeakKeyDictionary

from app.core.exceptions import CustomHTTPException
from app.models.enums import StrEnum
from app.settings import settings as _default_settings
from app.utils.log_control import logger

OBJECT_KEY_PATTERN = re.compile(r"^[a-z0-9][a-z0-9/._-]*\Z")
STORAGE_HTTP_READ_TIMEOUT_SECONDS = 60.0
MAX_SYNC_GET_OBJECT_BYTES = 64 * 1024 * 1024
_MAX_IMMUTABLE_LOCKS = 1024


def _import_minio_sdk():
    try:
        from minio import Minio
        from minio.error import S3Error
        from urllib3 import PoolManager
        from urllib3.exceptions import HTTPError as Urllib3HTTPError
        from urllib3.util.timeout import Timeout
    except ImportError as exc:
        raise RuntimeError(
            'MinIO 支持未安装，请先安装可选依赖: uv sync --extra minio 或 pip install ".[minio]"'
        ) from exc
    return Minio, S3Error, PoolManager, Urllib3HTTPError, Timeout


def _is_s3_error(exc: Exception) -> bool:
    try:
        from minio.error import S3Error
    except ImportError:
        return False
    return isinstance(exc, S3Error)


def _is_network_error(exc: Exception) -> bool:
    if isinstance(exc, (ConnectionError, TimeoutError)):
        return True
    try:
        from urllib3.exceptions import HTTPError as Urllib3HTTPError
    except ImportError:
        return False
    return isinstance(exc, Urllib3HTTPError)


class StorageError(CustomHTTPException):
    """Base storage domain exception carrying a structured STORAGE_* error_code."""

    def __init__(self, status_code: int, detail: str, error_code: str, **extra):
        super().__init__(status_code=status_code, detail=detail, data={"error_code": error_code, **extra})
        self.error_code = error_code


class ObjectExistsError(StorageError):
    """Immutable object already exists (409 STORAGE_OBJECT_EXISTS)."""

    def __init__(self, bucket: str, object_key: str):
        super().__init__(
            status_code=409,
            detail=f"对象已存在且不可变: {bucket}/{object_key}",
            error_code="STORAGE_OBJECT_EXISTS",
            bucket=bucket,
            object_key=object_key,
        )


class StorageObjectNotFoundError(StorageError):
    """Object not found (404 STORAGE_OBJECT_NOT_FOUND)."""

    def __init__(self, bucket: str, object_key: str):
        super().__init__(
            status_code=404,
            detail=f"对象不存在: {bucket}/{object_key}",
            error_code="STORAGE_OBJECT_NOT_FOUND",
            bucket=bucket,
            object_key=object_key,
        )


class StorageUnavailableError(StorageError):
    """Object storage unreachable or failed (503 STORAGE_UNAVAILABLE)."""

    def __init__(self, reason: str = "对象存储不可用"):
        super().__init__(status_code=503, detail=reason, error_code="STORAGE_UNAVAILABLE")


class StorageBucket(StrEnum):
    """Logical storage buckets mapped to concrete bucket names via settings."""

    DEFAULT = "app"
    TMP = "app-tmp"


def validate_object_key(object_key: str) -> str:
    """Validate an object key against safe lowercase path characters without traversal segments."""
    if (
        not object_key
        or not OBJECT_KEY_PATTERN.match(object_key)
        or object_key.startswith("/")
        or object_key.endswith("/")
        or "//" in object_key
        or any(part.strip(".") == "" for part in object_key.split("/"))
    ):
        raise StorageError(
            status_code=422,
            detail=f"对象键包含非法字符或格式（只允许小写字母/数字/点/横线/下划线/斜杠）: {object_key!r}",
            error_code="STORAGE_OBJECT_KEY_INVALID",
            object_key=object_key,
        )
    return object_key


def resolve_bucket_name(bucket: StorageBucket, settings=None) -> str:
    """Resolve logical bucket enum to the configured MinIO bucket name."""
    cfg = _default_settings if settings is None else settings
    mapping = {
        StorageBucket.DEFAULT: cfg.MINIO_BUCKET_NAME,
        StorageBucket.TMP: cfg.MINIO_BUCKET_TMP,
    }
    return mapping[bucket]


class MinioClient:
    """Synchronous MinIO client wrapper configured from application settings."""

    def __init__(
        self,
        endpoint: Optional[str] = None,
        access_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        bucket_name: Optional[str] = None,
        secure: Optional[bool] = None,
    ):
        Minio, _, PoolManager, _, Timeout = _import_minio_sdk()
        self.endpoint = endpoint or _default_settings.MINIO_ENDPOINT
        self.access_key = _default_settings.MINIO_ACCESS_KEY if access_key is None else access_key
        self.secret_key = _default_settings.MINIO_SECRET_KEY if secret_key is None else secret_key
        self.bucket_name = bucket_name or _default_settings.MINIO_BUCKET_NAME
        self.secure = secure if secure is not None else _default_settings.MINIO_SECURE
        self._bucket_ready: set[str] = set()
        self._bucket_lock = __import__("threading").Lock()

        self._client = Minio(
            endpoint=self.endpoint,
            access_key=self.access_key,
            secret_key=self.secret_key,
            secure=self.secure,
            http_client=PoolManager(
                timeout=Timeout(
                    connect=_default_settings.MINIO_CONNECTION_TIMEOUT,
                    read=STORAGE_HTTP_READ_TIMEOUT_SECONDS,
                ),
                retries=0,
                maxsize=10,
            ),
        )

    def ensure_bucket(self, bucket_name: Optional[str] = None) -> bool:
        bucket = bucket_name or self.bucket_name
        with self._bucket_lock:
            if bucket in self._bucket_ready:
                return True
        try:
            if not self._client.bucket_exists(bucket):
                self._client.make_bucket(bucket)
                logger.info(f"MinIO 桶已创建: {bucket}")
            else:
                logger.debug(f"MinIO 桶已存在: {bucket}")
            with self._bucket_lock:
                self._bucket_ready.add(bucket)
            return True
        except Exception as exc:
            if _is_s3_error(exc):
                logger.error(f"MinIO 确保存储桶失败: endpoint={self.endpoint}, bucket={bucket}, error={exc}")
                return False
            raise

    def upload_file(
        self,
        object_name: str,
        file_path: str,
        bucket_name: Optional[str] = None,
        content_type: Optional[str] = None,
    ) -> Optional[str]:
        validate_object_key(object_name)
        bucket = bucket_name or self.bucket_name
        if not self.ensure_bucket(bucket):
            return None
        try:
            self._client.fput_object(
                bucket_name=bucket,
                object_name=object_name,
                file_path=file_path,
                content_type=content_type,
            )
            url = self.build_object_url(object_name, bucket)
            logger.info(f"MinIO 文件上传成功: bucket={bucket}, object={object_name}, url={url}")
            return url
        except Exception as exc:
            if _is_s3_error(exc):
                logger.error(
                    f"MinIO 文件上传失败: endpoint={self.endpoint}, bucket={bucket}, object={object_name}, error={exc}"
                )
                return None
            raise

    def upload_bytes(
        self,
        object_name: str,
        data: bytes,
        bucket_name: Optional[str] = None,
        content_type: Optional[str] = None,
        *,
        skip_ensure_bucket: bool = False,
    ) -> Optional[str]:
        validate_object_key(object_name)
        bucket = bucket_name or self.bucket_name
        if not skip_ensure_bucket and not self.ensure_bucket(bucket):
            return None
        try:
            self._client.put_object(
                bucket_name=bucket,
                object_name=object_name,
                data=io.BytesIO(data),
                length=len(data),
                content_type=content_type,
            )
            url = self.build_object_url(object_name, bucket)
            logger.info(f"MinIO 字节流上传成功: bucket={bucket}, object={object_name}, url={url}")
            return url
        except Exception as exc:
            if _is_s3_error(exc):
                logger.error(
                    f"MinIO 字节流上传失败: endpoint={self.endpoint}, bucket={bucket}, object={object_name}, error={exc}"
                )
                return None
            raise

    def get_presigned_url(
        self,
        object_name: str,
        bucket_name: Optional[str] = None,
        expires: int = 3600,
    ) -> Optional[str]:
        validate_object_key(object_name)
        bucket = bucket_name or self.bucket_name
        try:
            return self._client.presigned_get_object(
                bucket_name=bucket,
                object_name=object_name,
                expires=timedelta(seconds=expires),
            )
        except Exception as exc:
            if _is_s3_error(exc):
                logger.error(
                    f"MinIO 预签名 URL 生成失败: endpoint={self.endpoint}, bucket={bucket}, object={object_name}, error={exc}"
                )
                return None
            raise

    def delete_object(self, object_name: str, bucket_name: Optional[str] = None) -> bool:
        validate_object_key(object_name)
        bucket = bucket_name or self.bucket_name
        try:
            self._client.remove_object(bucket_name=bucket, object_name=object_name)
            logger.info(f"MinIO 对象删除成功: bucket={bucket}, object={object_name}")
            return True
        except Exception as exc:
            if _is_s3_error(exc):
                logger.error(
                    f"MinIO 对象删除失败: endpoint={self.endpoint}, bucket={bucket}, object={object_name}, error={exc}"
                )
                return False
            raise

    def build_object_url(self, object_name: str, bucket_name: Optional[str] = None) -> str:
        bucket = bucket_name or self.bucket_name
        scheme = "https" if self.secure else "http"
        return f"{scheme}://{self.endpoint}/{bucket}/{object_name}"

    def build_endpoint(self, bucket_name: Optional[str] = None) -> str:
        bucket = bucket_name or self.bucket_name
        scheme = "https" if self.secure else "http"
        return f"{scheme}://{self.endpoint}/{bucket}"

    def get_object(self, object_name: str, bucket_name: Optional[str] = None) -> bytes:
        validate_object_key(object_name)
        bucket = bucket_name or self.bucket_name
        response = self._client.get_object(bucket_name=bucket, object_name=object_name)
        try:
            data = response.read(MAX_SYNC_GET_OBJECT_BYTES + 1)
            if len(data) > MAX_SYNC_GET_OBJECT_BYTES:
                raise StorageError(
                    422,
                    "对象过大，禁止全量读取，请使用 download_file",
                    "STORAGE_OBJECT_TOO_LARGE",
                    bucket=bucket,
                    object_key=object_name,
                )
        finally:
            response.close()
            response.release_conn()
        logger.debug(f"MinIO 对象获取成功: bucket={bucket}, object={object_name}, size={len(data)}")
        return data

    def download_file(
        self,
        object_name: str,
        download_path: str,
        bucket_name: Optional[str] = None,
    ) -> tuple[bool, str]:
        validate_object_key(object_name)
        bucket = bucket_name or self.bucket_name
        try:
            base_dir = Path(download_path).resolve()
            os.makedirs(base_dir, exist_ok=True)
            filename = os.path.basename(object_name)
            if not filename or filename in {".", ".."}:
                raise StorageError(
                    422,
                    "无效的对象文件名",
                    "STORAGE_OBJECT_KEY_INVALID",
                    object_key=object_name,
                )
            candidate = base_dir / filename
            if candidate.is_symlink() or not candidate.resolve().is_relative_to(base_dir):
                raise StorageError(
                    422,
                    "目标下载路径超出允许范围",
                    "STORAGE_OBJECT_KEY_INVALID",
                    object_key=object_name,
                )
            local_file_path = str(candidate)
            self._client.fget_object(bucket_name=bucket, object_name=object_name, file_path=local_file_path)
            logger.info(f"MinIO 文件下载成功: bucket={bucket}, object={object_name}, local_path={local_file_path}")
            return True, local_file_path
        except StorageError:
            raise
        except Exception as exc:
            logger.error(f"MinIO 文件下载失败: bucket={bucket}, object={object_name}, error={exc}")
            return False, "对象存储文件下载失败，请稍后重试"


_minio_client_instance: Optional[MinioClient] = None


def get_minio_client() -> MinioClient:
    """Return the lazily instantiated process-wide MinioClient singleton."""
    global _minio_client_instance
    if _minio_client_instance is None:
        _minio_client_instance = MinioClient()
    return _minio_client_instance


class AsyncMinioStorage:
    """Async object-storage facade over a shared synchronous MinioClient."""

    MAX_GET_OBJECT_BYTES = 64 * 1024 * 1024

    def __init__(self, client: Optional[Any] = None):
        self._sync = client
        self._immutable_locks: WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, asyncio.Lock]] = (
            WeakKeyDictionary()
        )

    def _get_immutable_lock(self, bucket_name: str, object_key: str) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        loop_locks = self._immutable_locks.get(loop)
        if loop_locks is None:
            loop_locks = {}
            self._immutable_locks[loop] = loop_locks
        lock_key = f"{bucket_name}/{object_key}"
        lock = loop_locks.get(lock_key)
        if lock is None:
            if len(loop_locks) >= _MAX_IMMUTABLE_LOCKS:
                for existing_key, existing_lock in list(loop_locks.items()):
                    if not existing_lock.locked():
                        loop_locks.pop(existing_key, None)
                        if len(loop_locks) < _MAX_IMMUTABLE_LOCKS:
                            break
            lock = asyncio.Lock()
            loop_locks[lock_key] = lock
        return lock

    def _client_wrapper(self) -> Any:
        if self._sync is None:
            self._sync = get_minio_client()
        return self._sync

    def _bucket(self, bucket: StorageBucket) -> str:
        return resolve_bucket_name(bucket)

    @staticmethod
    def _translate_s3_error(exc: Exception, bucket: str, object_key: str) -> StorageError:
        code = getattr(exc, "code", "")
        if code in ("NoSuchKey", "NoSuchObject"):
            return StorageObjectNotFoundError(bucket, object_key)
        logger.warning(f"MinIO S3 操作失败: bucket={bucket}, object={object_key}, code={code}, err={exc}")
        return StorageUnavailableError("对象存储服务暂时不可用，请稍后重试")

    @staticmethod
    def _raise_storage_error(exc: Exception, bucket: str, object_key: str) -> None:
        if _is_s3_error(exc):
            raise AsyncMinioStorage._translate_s3_error(exc, bucket, object_key) from exc
        if _is_network_error(exc):
            logger.warning(
                f"MinIO 网络异常: bucket={bucket}, object={object_key}, err={type(exc).__name__}: {exc}"
            )
            raise StorageUnavailableError("对象存储服务暂时不可用，请稍后重试") from exc
        raise exc

    async def _assert_not_exists(self, bucket_name: str, object_key: str) -> None:
        sync_client = self._client_wrapper()
        try:
            await asyncio.to_thread(sync_client._client.stat_object, bucket_name, object_key)
        except Exception as exc:
            if _is_s3_error(exc) and getattr(exc, "code", "") in ("NoSuchKey", "NoSuchObject"):
                return
            self._raise_storage_error(exc, bucket_name, object_key)
        else:
            raise ObjectExistsError(bucket_name, object_key)

    async def _verify_etag(self, bucket_name: str, object_key: str, expected_etag: str) -> None:
        sync_client = self._client_wrapper()
        try:
            stat = await asyncio.to_thread(sync_client._client.stat_object, bucket_name, object_key)
        except Exception as exc:
            self._raise_storage_error(exc, bucket_name, object_key)
        if stat.etag != expected_etag:
            logger.error(f"immutable 对象 etag 复核不一致: {bucket_name}/{object_key}")
            raise StorageError(
                409, "immutable 对象写入校验失败", "STORAGE_OBJECT_EXISTS", bucket=bucket_name, object_key=object_key
            )

    async def ensure_buckets(self) -> None:
        """Ensure all declared logical buckets exist on startup."""
        sync_client = self._client_wrapper()
        for bucket in StorageBucket:
            name = self._bucket(bucket)
            try:
                ok = await asyncio.to_thread(sync_client.ensure_bucket, name)
            except Exception as exc:
                if _is_network_error(exc):
                    logger.warning(f"MinIO 桶初始化网络异常: bucket={name}, err={type(exc).__name__}: {exc}")
                    raise StorageUnavailableError("对象存储服务暂时不可用，请稍后重试") from exc
                raise
            if not ok:
                logger.warning(f"MinIO 桶不可用: bucket={name}")
                raise StorageUnavailableError("对象存储服务暂时不可用，请稍后重试")

    async def _ensure_bucket_if_needed(self, sync_client, bucket_name: str) -> None:
        bucket_ready = getattr(sync_client, "_bucket_ready", None)
        if not isinstance(bucket_ready, set) or bucket_name in bucket_ready:
            return
        try:
            ok = await asyncio.to_thread(sync_client.ensure_bucket, bucket_name)
        except Exception as exc:
            if _is_network_error(exc):
                logger.warning(f"MinIO 桶检查网络异常: bucket={bucket_name}, err={type(exc).__name__}: {exc}")
                raise StorageUnavailableError("对象存储服务暂时不可用，请稍后重试") from exc
            raise
        if not ok:
            logger.warning(f"MinIO 桶不可用: bucket={bucket_name}")
            raise StorageUnavailableError("对象存储服务暂时不可用，请稍后重试")

    async def put_object(
        self,
        bucket: StorageBucket,
        object_key: str,
        data,
        *,
        content_type: str = "application/octet-stream",
        length: Optional[int] = None,
        immutable: bool = False,
    ) -> str:
        validate_object_key(object_key)
        name = self._bucket(bucket)
        sync_client = self._client_wrapper()
        await self._ensure_bucket_if_needed(sync_client, name)

        if isinstance(data, (bytes, bytearray)):
            stream = io.BytesIO(bytes(data))
            length = len(data)
        else:
            stream = data
            if length is None:
                raise StorageError(
                    422, "流式上传必须提供 length", "STORAGE_OBJECT_KEY_INVALID", reason="length_required"
                )

        async with (self._get_immutable_lock(name, object_key) if immutable else nullcontext()):
            if immutable:
                await self._assert_not_exists(name, object_key)

            try:
                result = await asyncio.to_thread(
                    sync_client._client.put_object,
                    bucket_name=name,
                    object_name=object_key,
                    data=stream,
                    length=length,
                    content_type=content_type,
                )
            except Exception as exc:
                self._raise_storage_error(exc, name, object_key)

            if immutable:
                await self._verify_etag(name, object_key, result.etag)
            return result.etag

    async def put_file(
        self,
        bucket: StorageBucket,
        object_key: str,
        file_path,
        *,
        content_type: Optional[str] = None,
        immutable: bool = False,
    ) -> str:
        validate_object_key(object_key)
        name = self._bucket(bucket)
        sync_client = self._client_wrapper()
        await self._ensure_bucket_if_needed(sync_client, name)

        async with (self._get_immutable_lock(name, object_key) if immutable else nullcontext()):
            if immutable:
                await self._assert_not_exists(name, object_key)

            try:
                result = await asyncio.to_thread(
                    sync_client._client.fput_object,
                    bucket_name=name,
                    object_name=object_key,
                    file_path=str(file_path),
                    content_type=content_type,
                )
            except Exception as exc:
                self._raise_storage_error(exc, name, object_key)

            if immutable:
                await self._verify_etag(name, object_key, result.etag)
            return result.etag

    async def get_object(self, bucket: StorageBucket, object_key: str) -> bytes:
        validate_object_key(object_key)
        name = self._bucket(bucket)
        sync_client = self._client_wrapper()
        try:
            stat = await asyncio.to_thread(sync_client._client.stat_object, name, object_key)
            if stat.size > self.MAX_GET_OBJECT_BYTES:
                raise StorageError(
                    422,
                    f"对象过大，禁止全量读取（{stat.size} 字节），请使用 download_to_file",
                    "STORAGE_OBJECT_TOO_LARGE",
                    bucket=name,
                    object_key=object_key,
                )
            response = await asyncio.to_thread(sync_client._client.get_object, name, object_key)
            try:
                return await asyncio.to_thread(response.read)
            finally:
                await asyncio.to_thread(response.close)
                await asyncio.to_thread(response.release_conn)
        except StorageError:
            raise
        except Exception as exc:
            self._raise_storage_error(exc, name, object_key)
        raise StorageUnavailableError("unreachable")

    async def download_to_file(self, bucket: StorageBucket, object_key: str, dest_path) -> Path:
        validate_object_key(object_key)
        name = self._bucket(bucket)
        sync_client = self._client_wrapper()
        dest = Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            await asyncio.to_thread(sync_client._client.fget_object, name, object_key, str(dest))
        except Exception as exc:
            self._raise_storage_error(exc, name, object_key)
        return dest

    async def stat_object(self, bucket: StorageBucket, object_key: str):
        validate_object_key(object_key)
        name = self._bucket(bucket)
        sync_client = self._client_wrapper()
        try:
            return await asyncio.to_thread(sync_client._client.stat_object, name, object_key)
        except Exception as exc:
            self._raise_storage_error(exc, name, object_key)

    async def presigned_get_url(
        self, bucket: StorageBucket, object_key: str, expires_seconds: Optional[int] = None
    ) -> str:
        validate_object_key(object_key)
        name = self._bucket(bucket)
        sync_client = self._client_wrapper()
        limit = _default_settings.MINIO_URL_EXPIRES
        seconds = min(expires_seconds or limit, limit)
        try:
            return await asyncio.to_thread(
                sync_client._client.presigned_get_object, name, object_key, timedelta(seconds=seconds)
            )
        except Exception as exc:
            self._raise_storage_error(exc, name, object_key)
        raise StorageUnavailableError("unreachable")

    async def remove_object(self, bucket: StorageBucket, object_key: str) -> None:
        validate_object_key(object_key)
        name = self._bucket(bucket)
        sync_client = self._client_wrapper()
        try:
            await asyncio.to_thread(sync_client._client.remove_object, name, object_key)
        except Exception as exc:
            self._raise_storage_error(exc, name, object_key)

    async def list_objects_with_meta(self, bucket: StorageBucket, prefix: str):
        """Yield (object_name, last_modified) directly from S3 ListObjects to avoid N+1 stat_object RPCs."""
        name = self._bucket(bucket)
        sync_client = self._client_wrapper()

        def _collect():
            return [
                (obj.object_name, getattr(obj, "last_modified", None))
                for obj in sync_client._client.list_objects(name, prefix=prefix, recursive=True)
            ]

        try:
            entries = await asyncio.to_thread(_collect)
        except Exception as exc:
            self._raise_storage_error(exc, name, prefix)
        for entry in entries:
            yield entry

    async def list_objects(self, bucket: StorageBucket, prefix: str):
        async for object_name, _ in self.list_objects_with_meta(bucket, prefix):
            yield object_name

    async def sha256_of(self, bucket: StorageBucket, object_key: str) -> str:
        validate_object_key(object_key)
        name = self._bucket(bucket)
        sync_client = self._client_wrapper()

        def _hash():
            digest = hashlib.sha256()
            response = sync_client._client.get_object(name, object_key)
            try:
                for chunk in iter(lambda: response.read(1024 * 1024), b""):
                    digest.update(chunk)
            finally:
                response.close()
                response.release_conn()
            return f"sha256:{digest.hexdigest()}"

        try:
            return await asyncio.to_thread(_hash)
        except Exception as exc:
            self._raise_storage_error(exc, name, object_key)
        raise StorageUnavailableError("unreachable")


_storage_instance: Optional[AsyncMinioStorage] = None


def get_storage() -> AsyncMinioStorage:
    """Return the lazily instantiated process-wide AsyncMinioStorage singleton."""
    global _storage_instance
    if _storage_instance is None:
        _storage_instance = AsyncMinioStorage()
    return _storage_instance
