from fastapi import APIRouter, Depends, Request

from app.core.auth import require_api_key
from app.services.workflows import WorkflowRegistry

router = APIRouter(tags=["workflows"], dependencies=[Depends(require_api_key)])


def _registry(request: Request) -> WorkflowRegistry:
    return request.app.state.workflows  # type: ignore[no-any-return]


@router.get("/workflows")
async def list_workflows(request: Request) -> dict[str, list[dict[str, object]]]:
    registry = _registry(request)
    return {
        "workflows": [
            {
                "name": wf.name,
                "params": wf.declared_params(),
                "defaults": wf.defaults,
            }
            for wf in registry.list()
        ]
    }
