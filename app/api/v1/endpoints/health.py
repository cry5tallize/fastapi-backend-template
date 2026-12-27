from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health", summary="健康检查")
async def health_check() -> dict[str, str]:
    return {"status": "ok"}
