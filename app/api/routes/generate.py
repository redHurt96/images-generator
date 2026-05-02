from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import db_session, get_runpod, get_storage, get_workflows
from app.api.schemas import GenerateRequest, JobAcceptedResponse
from app.core.auth import require_api_key
from app.services.jobs import JobService
from app.services.runpod import RunPodClient
from app.services.storage import S3Storage
from app.services.workflows import WorkflowRegistry

router = APIRouter(tags=["generate"], dependencies=[Depends(require_api_key)])


@router.post("/generate", status_code=status.HTTP_202_ACCEPTED, response_model=JobAcceptedResponse)
async def generate(
    body: GenerateRequest,
    session: AsyncSession = Depends(db_session),
    runpod: RunPodClient = Depends(get_runpod),
    storage: S3Storage = Depends(get_storage),
    workflows: WorkflowRegistry = Depends(get_workflows),
) -> JSONResponse:
    service = JobService(session, runpod, storage, workflows)
    outcome = await service.create(body)
    response = JobAcceptedResponse(
        job_id=outcome.job.id, status=outcome.job.status, created_at=outcome.job.created_at
    )
    code = status.HTTP_202_ACCEPTED if outcome.created else status.HTTP_200_OK
    return JSONResponse(status_code=code, content=response.model_dump(mode="json"))
