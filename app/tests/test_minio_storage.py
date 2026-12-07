import asyncio
from unittest.mock import MagicMock

import pytest

from app.settings.config import Settings
from app.utils.minio_utils import (
    AsyncMinioStorage,
    ObjectExistsError,
    StorageBucket,
    StorageError,
    StorageObjectNotFoundError,
    StorageUnavailableError,
    resolve_bucket_name,
    validate_object_key,
)


class TestValidateObjectKey:
    def test_legal_key_accepted(self) -> None:
        assert validate_object_key("template/abc123/raw/0f1e2d.docx") == "template/abc123/raw/0f1e2d.docx"

    def test_uppercase_rejected(self) -> None:
        with pytest.raises(StorageError) as exc_info:
            validate_object_key("Template/RAW.docx")
        assert exc_info.value.data["error_code"] == "STORAGE_OBJECT_KEY_INVALID"

    def test_chinese_rejected(self) -> None:
        with pytest.raises(StorageError):
            validate_object_key("files/中文.docx")

    def test_space_and_special_rejected(self) -> None:
        bad_keys = [
            "a b.docx",
            "a+b.docx",
            "",
            "/leading",
            "trailing/",
            "..",
            "a//b",
            "k.docx\n",
            "a/./b",
            "a/../b",
            "a/.../b",
        ]
        for bad in bad_keys:
            with pytest.raises(StorageError):
                validate_object_key(bad)


class TestResolveBucketName:
    def test_default_names(self) -> None:
        cfg = Settings(_env_file=None)
        assert resolve_bucket_name(StorageBucket.DEFAULT, settings=cfg) == "app"
        assert resolve_bucket_name(StorageBucket.TMP, settings=cfg) == "app-tmp"

    def test_settings_override(self) -> None:
        cfg = Settings(_env_file=None, MINIO_BUCKET_TMP="my-custom-tmp")
        assert resolve_bucket_name(StorageBucket.TMP, settings=cfg) == "my-custom-tmp"


class TestStorageErrors:
    def test_error_codes(self) -> None:
        assert ObjectExistsError("bucket", "k.docx").status_code == 409
        assert ObjectExistsError("bucket", "k.docx").data["error_code"] == "STORAGE_OBJECT_EXISTS"
        assert StorageObjectNotFoundError("bucket", "k.docx").status_code == 404
        assert StorageObjectNotFoundError("bucket", "k.docx").data["error_code"] == "STORAGE_OBJECT_NOT_FOUND"
        assert StorageUnavailableError("x").status_code == 503
        assert StorageUnavailableError("x").data["error_code"] == "STORAGE_UNAVAILABLE"


def _make_storage_with_mock_client():
    mock_client = MagicMock()
    storage = AsyncMinioStorage(client=mock_client)
    return storage, mock_client


def _no_such_key_error():
    minio_error = pytest.importorskip("minio.error")
    return minio_error.S3Error(
        code="NoSuchKey", message="no", resource="r", request_id="1", host_id="2", response=MagicMock()
    )


class TestPutObjectImmutable:
    def test_immutable_existing_object_raises_409(self) -> None:
        storage, mock_client = _make_storage_with_mock_client()
        mock_client._client.stat_object.return_value = MagicMock(etag="abc")

        with pytest.raises(ObjectExistsError):
            asyncio.run(storage.put_object(StorageBucket.TMP, "p/abc.docx", b"data", immutable=True))
        mock_client._client.put_object.assert_not_called()

    def test_immutable_etag_mismatch_raises(self) -> None:
        storage, mock_client = _make_storage_with_mock_client()
        mock_client._client.stat_object.side_effect = [
            _no_such_key_error(),
            MagicMock(etag="etag-different"),
        ]
        mock_client._client.put_object.return_value = MagicMock(etag="etag-put")

        with pytest.raises(StorageError):
            asyncio.run(storage.put_object(StorageBucket.TMP, "p/abc.docx", b"data", immutable=True))

    def test_immutable_put_file_etag_mismatch_raises(self, tmp_path) -> None:
        sample = tmp_path / "sample.bin"
        sample.write_bytes(b"hello")
        storage, mock_client = _make_storage_with_mock_client()
        mock_client._client.stat_object.side_effect = [
            _no_such_key_error(),
            MagicMock(etag="etag-different"),
        ]
        mock_client._client.fput_object.return_value = MagicMock(etag="etag-put")

        with pytest.raises(StorageError):
            asyncio.run(storage.put_file(StorageBucket.TMP, "p/sample.bin", sample, immutable=True))


class TestGetObjectGuards:
    def test_oversize_object_rejected(self) -> None:
        storage, mock_client = _make_storage_with_mock_client()
        mock_client._client.stat_object.return_value = MagicMock(size=65 * 1024 * 1024)

        with pytest.raises(StorageError) as exc_info:
            asyncio.run(storage.get_object(StorageBucket.DEFAULT, "big.docx"))
        assert exc_info.value.data["error_code"] == "STORAGE_OBJECT_TOO_LARGE"
        mock_client._client.get_object.assert_not_called()

    def test_missing_object_translated_to_404(self) -> None:
        storage, mock_client = _make_storage_with_mock_client()
        mock_client._client.stat_object.side_effect = _no_such_key_error()

        with pytest.raises(StorageObjectNotFoundError):
            asyncio.run(storage.get_object(StorageBucket.DEFAULT, "missing.docx"))
