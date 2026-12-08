from app.api.catalog import build_api_catalog_route_definitions
from app.core.crud import CRUDBase
from app.models.admin import Api
from app.schemas.apis import ApiCreate, ApiUpdate
from app.services import api_admin_service
from app.utils.log_control import logger


class ApiController(CRUDBase[Api, ApiCreate, ApiUpdate]):
    def __init__(self):
        super().__init__(model=Api)

    async def refresh_api(self) -> dict[str, int]:
        """Refresh the API catalog by scanning application routes and syncing them to the database."""
        result = await api_admin_service.refresh_api_catalog(build_api_catalog_route_definitions())
        logger.info("API metadata refreshed")
        return result

    async def get_all_tags(self) -> list[str]:
        """Return all API tag names."""
        tag_items = await api_admin_service.get_api_tags()
        return [str(item["value"]) for item in tag_items if item.get("value")]


api_controller = ApiController()
