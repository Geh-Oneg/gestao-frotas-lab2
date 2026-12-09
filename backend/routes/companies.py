from fastapi import APIRouter, Depends
from models import CompanyCreate, CompanyUserCreate
from services.companies import create_company
from core.shared import require_platform_admin
from services.company_users import create_company_supervisor

router = APIRouter(
    prefix="/api/companies",
    tags=["Empresas"]
)


@router.post("")
async def register_company(
    data: CompanyCreate,
    admin: dict = Depends(require_platform_admin)
):
    return await create_company(data)

@router.post("/{company_id}/supervisors", status_code=201)
async def register_company_supervisor(
    company_id: str,
    data: CompanyUserCreate,
    admin: dict = Depends(require_platform_admin)
):
    return await create_company_supervisor(company_id, data)