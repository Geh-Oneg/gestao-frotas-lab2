from fastapi import APIRouter, Depends, HTTPException
from core.shared import db, get_current_user, VALID_STATUSES

router = APIRouter(prefix="/api")


@router.get("/stats")
async def stats(user: dict = Depends(get_current_user)):
    role = user.get("role")
    company_id = user.get("company_id")

    if role not in ("motorista", "supervisor", "oficina"):
        raise HTTPException(
            status_code=403,
            detail="Perfil sem permissão para consultar estatísticas"
        )

    if not company_id:
        raise HTTPException(
            status_code=403,
            detail="Usuário sem empresa vinculada"
        )

    base: dict = {"company_id": company_id}

    if role == "motorista":
        base["driver_id"] = user["id"]

    total = await db.service_orders.count_documents(base)

    by_status = {}

    for s in VALID_STATUSES:
        by_status[s] = await db.service_orders.count_documents(
            {**base, "status": s}
        )

    pending_users = 0
    pending_resets = 0

    if role == "supervisor":
        pending_users = await db.users.count_documents({
            "company_id": company_id,
            "approved": False
        })

        pending_resets = await db.password_resets.count_documents({
            "company_id": company_id,
            "status": "pending"
        })

    return {
        "total": total,
        "by_status": by_status,
        "pending_users": pending_users,
        "pending_resets": pending_resets
    }