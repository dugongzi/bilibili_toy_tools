from fastapi import APIRouter

from app.schemas import VerifyRequest, VerifyResult
from app.services import bili_service

router = APIRouter()


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/api/verify", response_model=VerifyResult)
async def verify(payload: VerifyRequest) -> VerifyResult:
    """路由层只做参数校验与结果透传，业务在 service 层。"""
    return await bili_service.verify_triple(payload.bvid)
