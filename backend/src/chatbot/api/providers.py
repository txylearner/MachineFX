"""模型供应商目录：前端据此渲染模型切换器，不返回密钥。

"""

from fastapi import APIRouter, Depends

from ..core.config import Settings, get_settings
from ..llm.providers import provider_views
from ..models.schemas import ProviderInfo, ProvidersResponse

router = APIRouter(tags=["模型"])


@router.get("/providers", response_model=ProvidersResponse, summary="模型供应商与可用状态")
def list_providers(settings: Settings = Depends(get_settings)) -> ProvidersResponse:
    return ProvidersResponse(
        default_provider=settings.default_provider,
        providers=[ProviderInfo(**item) for item in provider_views(settings)],
    )
