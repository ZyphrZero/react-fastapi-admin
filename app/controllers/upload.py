import asyncio
import os
import posixpath
import uuid
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Dict, List

from fastapi import HTTPException, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError

from app.services.system_setting_service import system_setting_service
from app.settings.config import settings
from app.utils.log_control import logger

# Conditionally import oss2 and fall back to None when it is unavailable.
try:
    import oss2

    OSS_AVAILABLE = True
except ImportError:
    oss2 = None
    OSS_AVAILABLE = False

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
UPLOAD_READ_CHUNK_BYTES = 256 * 1024  # 256 KB
MAX_IMAGE_PIXELS = 25_000_000  # 25 MP cap to prevent decompression bombs

ALLOWED_IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".gif", ".webp"})
ALLOWED_FILE_EXTENSIONS = frozenset(
    {
        ".jpg",
        ".jpeg",
        ".png",
        ".gif",
        ".webp",
        ".pdf",
        ".txt",
        ".csv",
        ".json",
        ".md",
        ".doc",
        ".docx",
        ".xls",
        ".xlsx",
        ".ppt",
        ".pptx",
        ".zip",
        ".tar",
        ".gz",
        ".mp4",
        ".webm",
        ".mp3",
        ".wav",
    }
)
FORBIDDEN_EXTENSIONS = frozenset(
    {
        ".html",
        ".htm",
        ".xhtml",
        ".svg",
        ".svgz",
        ".js",
        ".mjs",
        ".cjs",
        ".css",
        ".xml",
        ".xsl",
        ".php",
        ".jsp",
        ".asp",
        ".aspx",
        ".py",
        ".sh",
        ".bash",
        ".bat",
        ".cmd",
        ".ps1",
        ".exe",
        ".dll",
        ".so",
    }
)


class UploadController:
    """File upload controller."""

    def ensure_storage_directory(self, path: str) -> None:
        """
        Ensure the storage directory exists and create it only when needed.

        Args:
            path: Directory path to create.
        """
        os.makedirs(path, exist_ok=True)

    def get_file_extension(self, filename: str | None) -> str:
        """Return the normalized lowercase file extension."""
        safe_name = (filename or "").strip()
        return os.path.splitext(safe_name)[1].lower() if "." in safe_name else ""

    @staticmethod
    def _validate_relative_segment(raw_path: str, *, label: str = "路径") -> str:
        normalized = (raw_path or "").strip().replace("\\", "/")
        if not normalized or normalized.startswith("/") or ":" in normalized:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"无效的{label}")
        parts = [part for part in normalized.split("/") if part]
        if not parts or any(part in {".", ".."} for part in parts):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"非法的{label}")
        return "/".join(parts)

    @staticmethod
    def _resolve_contained_local_path(relative_path: str) -> Path:
        storage_root = settings.storage_root_path.resolve()
        if not relative_path or "\\" in relative_path or ":" in relative_path:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="无效的本地文件路径")
        rel_path = Path(relative_path)
        if rel_path.is_absolute() or any(part in {"..", "."} for part in rel_path.parts):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="非法的本地文件路径")

        candidate = storage_root / rel_path
        if candidate.is_symlink():
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不允许操作符号链接文件")
        resolved = candidate.resolve()
        if resolved == storage_root or not resolved.is_relative_to(storage_root):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="路径超出本地存储目录范围")
        return resolved

    @classmethod
    def _normalize_oss_prefix(cls, upload_dir: str, prefix: str | None = None) -> str:
        base_dir = cls._validate_relative_segment(upload_dir or "uploads", label="对象存储上传目录")
        if not prefix or not prefix.strip():
            return base_dir
        cleaned = prefix.strip().replace("\\", "/").lstrip("/")
        if not cleaned:
            return base_dir
        normalized_sub = posixpath.normpath(cleaned)
        if normalized_sub in {".", ".."} or normalized_sub.startswith("../") or normalized_sub.startswith("/"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="非法的对象存储路径前缀")
        joined = posixpath.normpath(f"{base_dir}/{normalized_sub}")
        if joined != base_dir and not joined.startswith(f"{base_dir}/"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="路径前缀超出对象存储目录范围")
        return joined

    @classmethod
    def _validate_oss_object_key(cls, upload_dir: str, file_key: str) -> str:
        base_dir = cls._validate_relative_segment(upload_dir or "uploads", label="对象存储上传目录")
        cleaned = (file_key or "").strip().replace("\\", "/")
        if not cleaned or cleaned.startswith("/") or ":" in cleaned:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="无效的对象存储键值")
        normalized = posixpath.normpath(cleaned)
        if normalized in {".", ".."} or normalized.startswith("../") or not normalized.startswith(f"{base_dir}/"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="对象键值超出允许的存储目录范围")
        return normalized

    async def get_storage_settings(self) -> dict:
        return await system_setting_service.get_runtime_storage_settings()

    @staticmethod
    def is_object_storage_enabled(storage_settings: dict) -> bool:
        return storage_settings.get("provider") == "oss"

    @staticmethod
    def is_local_file_key(file_key: str, storage_settings: dict) -> bool:
        local_full_url = storage_settings.get("local_full_url", "").rstrip("/")
        return file_key.startswith("/static/") or bool(local_full_url and file_key.startswith(local_full_url))

    def generate_oss_file_name(self, original_filename: str | None, extension_override: str | None = None) -> str:
        """Generate an object-storage filename based on the current time and a UUID."""
        ext = extension_override or self.get_file_extension(original_filename)
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        random_uuid = str(uuid.uuid4()).replace("-", "")[:8]
        return f"{timestamp}_{random_uuid}{ext}"

    @staticmethod
    def _validate_image_bytes_sync(file_content: bytes) -> None:
        previous_max_pixels = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
        try:
            with Image.open(BytesIO(file_content)) as image:
                if image.format not in {"JPEG", "PNG", "GIF", "WEBP"}:
                    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不支持的图片文件内容")
                width, height = image.size
                if width * height > MAX_IMAGE_PIXELS:
                    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="图片分辨率超出安全限制")
                image.verify()
        except HTTPException:
            raise
        except Image.DecompressionBombError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="图片像素尺寸超出安全限制") from exc
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="无法识别的图片文件") from exc
        finally:
            Image.MAX_IMAGE_PIXELS = previous_max_pixels

    def convert_avatar_to_webp(self, file_content: bytes, max_edge: int = 512, quality: int = 82) -> bytes:
        """Convert an avatar image to WebP and constrain the final dimensions."""
        previous_max_pixels = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
        try:
            with Image.open(BytesIO(file_content)) as image:
                if image.format not in {"JPEG", "PNG", "GIF", "WEBP"}:
                    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不支持的图片文件内容")
                width, height = image.size
                if width * height > MAX_IMAGE_PIXELS:
                    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="图片分辨率超出安全限制")
                image = ImageOps.exif_transpose(image)

                if image.mode in {"RGBA", "LA"} or (image.mode == "P" and "transparency" in image.info):
                    image = image.convert("RGBA")
                else:
                    image = image.convert("RGB")

                image.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)

                buffer = BytesIO()
                image.save(buffer, format="WEBP", quality=quality, method=4)
                return buffer.getvalue()
        except HTTPException:
            raise
        except Image.DecompressionBombError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="图片像素尺寸超出安全限制") from exc
        except UnidentifiedImageError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="无法识别的图片文件") from exc
        except OSError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="图片处理失败，请更换文件重试") from exc
        finally:
            Image.MAX_IMAGE_PIXELS = previous_max_pixels

    def generate_oss_path(self, upload_dir: str, file_type: str = "common") -> str:
        """Generate an object-storage path based on file type and the current date."""
        today = datetime.now()
        date_str = today.strftime("%Y%m%d")
        safe_upload_dir = self._validate_relative_segment(upload_dir or "uploads", label="对象存储上传目录")
        safe_file_type = self._validate_relative_segment(file_type or "common", label="文件分类")
        return f"{safe_upload_dir}/{safe_file_type}/{date_str}"

    def generate_local_path(self, storage_settings: dict, file_type: str = "common") -> tuple[str, str]:
        """Generate a validated local-storage path based on file type and the current date."""
        today = datetime.now()
        date_str = today.strftime("%Y%m%d")
        local_upload_dir = self._validate_relative_segment(
            storage_settings["local_upload_dir"], label="本地上传目录"
        )
        safe_file_type = self._validate_relative_segment(file_type or "common", label="文件分类")
        local_url_prefix = f"/static/{local_upload_dir}"

        storage_root = settings.storage_root_path.resolve()
        target_dir = (storage_root / local_upload_dir / safe_file_type / date_str).resolve()
        if not target_dir.is_relative_to(storage_root):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="本地上传目录超出存储根目录范围")

        url_path = f"{local_url_prefix}/{safe_file_type}/{date_str}"
        self.ensure_storage_directory(str(target_dir))
        return str(target_dir), url_path

    @staticmethod
    async def _read_upload_with_limit(file: UploadFile, max_size: int = MAX_UPLOAD_BYTES) -> bytes:
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = await file.read(UPLOAD_READ_CHUNK_BYTES)
            if not chunk:
                break
            total += len(chunk)
            if total > max_size:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="文件大小超出限制，最大允许10MB",
                )
            chunks.append(chunk)
        content = b"".join(chunks)
        if not content:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="上传文件内容不能为空")
        return content

    async def check_image_file(self, file: UploadFile) -> bytes:
        """Validate an uploaded image file by extension, bounded size, and real image decoding."""
        file_extension = self.get_file_extension(file.filename)
        if file_extension not in ALLOWED_IMAGE_EXTENSIONS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"不支持的图片格式，仅支持: {', '.join(sorted(ALLOWED_IMAGE_EXTENSIONS))}",
            )

        file_content = await self._read_upload_with_limit(file)
        await asyncio.to_thread(self._validate_image_bytes_sync, file_content)
        return file_content

    async def check_file(self, file: UploadFile) -> bytes:
        """Validate a generic uploaded file against extension allowlist and bounded size."""
        file_extension = self.get_file_extension(file.filename)
        if not file_extension or file_extension in FORBIDDEN_EXTENSIONS or file_extension not in ALLOWED_FILE_EXTENSIONS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"不支持的文件类型: {file_extension or '无扩展名'}",
            )

        file_content = await self._read_upload_with_limit(file)
        if file_extension in ALLOWED_IMAGE_EXTENSIONS:
            await asyncio.to_thread(self._validate_image_bytes_sync, file_content)
        return file_content

    def validate_object_storage_config(self, storage_settings: dict) -> None:
        if not OSS_AVAILABLE:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="对象存储 SDK 不可用，请安装 oss2 或切换为本地存储",
            )

        required_fields = {
            "oss_access_key_id": "AccessKey ID",
            "oss_access_key_secret": "AccessKey Secret",
            "oss_bucket_name": "Bucket 名称",
            "oss_endpoint": "Endpoint",
        }
        missing_fields = [label for field, label in required_fields.items() if not storage_settings.get(field)]
        if missing_fields:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"对象存储配置不完整，缺少: {', '.join(missing_fields)}",
            )

    def build_oss_bucket(self, storage_settings: dict):
        self.validate_object_storage_config(storage_settings)
        auth = oss2.Auth(storage_settings["oss_access_key_id"], storage_settings["oss_access_key_secret"])
        return oss2.Bucket(auth, storage_settings["oss_endpoint"], storage_settings["oss_bucket_name"])

    @staticmethod
    def build_oss_file_url(storage_settings: dict, object_key: str) -> str:
        bucket_domain = storage_settings.get("oss_bucket_domain", "")
        if bucket_domain:
            return f"https://{bucket_domain}/{object_key}"
        return f"https://{storage_settings['oss_bucket_name']}.{storage_settings['oss_endpoint']}/{object_key}"

    async def upload_to_local(
        self,
        file_content: bytes,
        filename: str,
        storage_settings: dict,
        file_type: str = "common",
    ) -> str:
        """Upload a file to local storage off the asyncio event loop."""
        try:
            local_storage_full_url = storage_settings["local_full_url"]
            fs_path, url_path = await asyncio.to_thread(self.generate_local_path, storage_settings, file_type)
            file_path = os.path.join(fs_path, filename)

            def _write_file() -> None:
                with open(file_path, "wb") as handle:
                    handle.write(file_content)

            await asyncio.to_thread(_write_file)

            if local_storage_full_url:
                relative_path = url_path[len("/static/") :].lstrip("/")
                file_url = f"{local_storage_full_url.rstrip('/')}/{relative_path}/{filename}"
            else:
                file_url = f"{url_path}/{filename}"

            return file_url

        except HTTPException:
            raise
        except Exception as exc:
            logger.exception(f"上传到本地存储失败: {exc}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="上传到本地存储失败，请稍后重试"
            ) from exc

    async def upload_to_oss(self, file_content: bytes, oss_file_name: str, file_type: str = "common") -> str:
        """Upload a file to object storage or local storage."""
        storage_settings = await self.get_storage_settings()
        if not self.is_object_storage_enabled(storage_settings):
            return await self.upload_to_local(file_content, oss_file_name, storage_settings, file_type)

        bucket = self.build_oss_bucket(storage_settings)
        upload_dir = storage_settings.get("oss_upload_dir") or "uploads"
        oss_path = self.generate_oss_path(upload_dir, file_type)
        oss_file_path = f"{oss_path}/{oss_file_name}"

        try:
            # Only set public-read on public image/avatar assets; keep generic documents private by default.
            headers = {"x-oss-object-acl": "public-read"} if file_type in {"avatar", "image"} else None
            await asyncio.to_thread(bucket.put_object, oss_file_path, file_content, headers=headers)
            return self.build_oss_file_url(storage_settings, oss_file_path)
        except HTTPException:
            raise
        except Exception as exc:
            logger.exception(f"上传到对象存储失败: {exc}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="上传到对象存储失败，请稍后重试",
            ) from exc

    async def upload_image(self, file: UploadFile) -> Dict:
        """Upload a single image to object storage or local storage."""
        file_content = await self.check_image_file(file)
        safe_original_name = (file.filename or "image").strip() or "image"
        file_name = self.generate_oss_file_name(safe_original_name)
        file_url = await self.upload_to_oss(file_content, file_name, file_type="image")
        return {"url": file_url, "name": safe_original_name, "size": len(file_content)}

    async def upload_avatar(self, file: UploadFile) -> Dict:
        """Upload an avatar image and normalize it to WebP off the event loop."""
        file_content = await self.check_image_file(file)
        webp_content = await asyncio.to_thread(self.convert_avatar_to_webp, file_content)
        file_name = self.generate_oss_file_name(file.filename, extension_override=".webp")
        file_url = await self.upload_to_oss(webp_content, file_name, file_type="avatar")
        return {"url": file_url, "name": file_name, "size": len(webp_content)}

    async def upload_files(self, files: List[UploadFile]) -> List[Dict]:
        """Upload multiple files to object storage or local storage."""
        if not files:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="没有提供要上传的文件")

        max_files = 10
        if len(files) > max_files:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"一次最多上传{max_files}个文件")

        result = []

        for file in files:
            file_content = await self.check_file(file)
            safe_original_name = (file.filename or "file").strip() or "file"
            file_name = self.generate_oss_file_name(safe_original_name)
            file_extension = self.get_file_extension(safe_original_name)
            file_type = "common"

            if file_extension in ALLOWED_IMAGE_EXTENSIONS:
                file_type = "image"
            elif file_extension in {".doc", ".docx", ".pdf", ".txt", ".xls", ".xlsx", ".ppt", ".pptx", ".csv", ".md"}:
                file_type = "document"
            elif file_extension in {".mp4", ".webm", ".mp3", ".wav"}:
                file_type = "video"

            file_url = await self.upload_to_oss(file_content, file_name, file_type=file_type)
            result.append({"url": file_url, "name": safe_original_name, "size": len(file_content)})

        return result

    async def list_files(self, prefix: str = None, max_keys: int = 100) -> List[Dict]:
        """Return bounded file list from object storage within `oss_upload_dir`."""
        storage_settings = await self.get_storage_settings()
        if not self.is_object_storage_enabled(storage_settings):
            return []

        upload_dir = storage_settings.get("oss_upload_dir") or "uploads"
        full_prefix = self._normalize_oss_prefix(upload_dir, prefix)

        try:
            bucket = self.build_oss_bucket(storage_settings)

            def _collect() -> List[Dict]:
                items: List[Dict] = []
                for obj in oss2.ObjectIterator(bucket, prefix=full_prefix, max_keys=max_keys):
                    if obj.key.endswith("/"):
                        continue
                    last_mod = obj.last_modified
                    if isinstance(last_mod, (int, float)):
                        last_mod_str = datetime.fromtimestamp(last_mod).strftime("%Y-%m-%d %H:%M:%S")
                    elif hasattr(last_mod, "strftime"):
                        last_mod_str = last_mod.strftime("%Y-%m-%d %H:%M:%S")
                    else:
                        last_mod_str = str(last_mod or "")
                    items.append(
                        {
                            "name": os.path.basename(obj.key),
                            "url": self.build_oss_file_url(storage_settings, obj.key),
                            "key": obj.key,
                            "size": obj.size,
                            "last_modified": last_mod_str,
                        }
                    )
                    if len(items) >= max_keys:
                        break
                return items

            return await asyncio.to_thread(_collect)
        except HTTPException:
            raise
        except Exception as exc:
            logger.exception(f"获取对象存储文件列表失败: {exc}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="获取文件列表失败，请稍后重试"
            ) from exc

    async def delete_local_file(self, file_path: str, storage_settings: dict) -> bool:
        """Safely delete a file strictly inside `settings.storage_root_path`."""
        try:
            local_storage_full_url = storage_settings.get("local_full_url", "").rstrip("/")

            if local_storage_full_url and file_path.startswith(f"{local_storage_full_url}/"):
                relative_path = file_path[len(local_storage_full_url) :].lstrip("/")
            elif file_path.startswith("/static/"):
                relative_path = file_path[len("/static/") :].lstrip("/")
            else:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="无效的本地文件路径")

            resolved_path = self._resolve_contained_local_path(relative_path)

            def _unlink() -> bool:
                if resolved_path.is_file():
                    resolved_path.unlink()
                    return True
                return False

            deleted = await asyncio.to_thread(_unlink)
            if deleted:
                logger.info(f"本地存储文件已删除: {relative_path}")
            else:
                logger.info(f"本地存储文件不存在，跳过删除: {relative_path}")
            return deleted
        except HTTPException:
            raise
        except Exception as exc:
            logger.exception(f"删除本地文件失败: {exc}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="删除本地文件失败，请稍后重试"
            ) from exc

    async def delete_file(self, file_key: str) -> bool:
        """Delete a file from OSS or local storage."""
        storage_settings = await self.get_storage_settings()
        if not self.is_object_storage_enabled(storage_settings):
            return await self.delete_local_file(file_key, storage_settings)
        if self.is_local_file_key(file_key, storage_settings):
            return await self.delete_local_file(file_key, storage_settings)

        upload_dir = storage_settings.get("oss_upload_dir") or "uploads"
        safe_key = self._validate_oss_object_key(upload_dir, file_key)

        try:
            bucket = self.build_oss_bucket(storage_settings)
            await asyncio.to_thread(bucket.delete_object, safe_key)
            return True
        except HTTPException:
            raise
        except Exception as exc:
            logger.exception(f"删除对象存储文件失败: {exc}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="删除文件失败，请稍后重试"
            ) from exc

    async def set_public_acl(self, prefix: str = None) -> Dict:
        """Set public-read ACL on files under the validated OSS upload prefix."""
        storage_settings = await self.get_storage_settings()
        if not self.is_object_storage_enabled(storage_settings):
            return {
                "success": False,
                "message": "当前未启用对象存储",
                "count": 0,
                "error_count": 0,
            }

        upload_dir = storage_settings.get("oss_upload_dir") or "uploads"
        full_prefix = self._normalize_oss_prefix(upload_dir, prefix)

        try:
            bucket = self.build_oss_bucket(storage_settings)

            def _apply_acl() -> tuple[int, int]:
                count = 0
                error_count = 0
                for obj in oss2.ObjectIterator(bucket, prefix=full_prefix):
                    if obj.key.endswith("/"):
                        continue
                    try:
                        bucket.put_object_acl(obj.key, oss2.OBJECT_ACL_PUBLIC_READ)
                        count += 1
                    except Exception:
                        error_count += 1
                return count, error_count

            count, error_count = await asyncio.to_thread(_apply_acl)
            return {
                "success": True,
                "message": f"成功设置 {count} 个文件的ACL为公共读，失败 {error_count} 个",
                "count": count,
                "error_count": error_count,
            }
        except HTTPException:
            raise
        except Exception as exc:
            logger.exception(f"设置文件 ACL 失败: {exc}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="设置文件ACL失败，请稍后重试"
            ) from exc


upload_controller = UploadController()
