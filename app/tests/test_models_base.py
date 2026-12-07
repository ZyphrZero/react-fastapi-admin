from app.models.base import SoftDeleteMixin


class _SoftDeleteDummy(SoftDeleteMixin):
    """Minimal host for testing SoftDeleteMixin without Tortoise init."""


class TestSoftDeleteMixin:
    def test_soft_delete_writes_tz_aware_timestamp(self) -> None:
        record = _SoftDeleteDummy()
        record.soft_delete()
        assert record.is_deleted is True
        assert record.deleted_at is not None
        assert record.deleted_at.tzinfo is not None

    def test_is_deleted_field_is_indexed(self) -> None:
        assert SoftDeleteMixin.is_deleted.index is True
