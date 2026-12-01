from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import authenticated, db_session
from app.api.schemas import LoginIn, RegisterIn, TokenOut
from app.core.config import get_settings
from app.core.errors import Forbidden
from app.core.ratelimit import login_limit
from app.db.models import User
from app.repositories.repos import HouseholdRepository
from app.services.auth import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenOut, status_code=201)
async def register(body: RegisterIn, request: Request, s: AsyncSession = Depends(db_session)):
    if not get_settings().allow_public_register:
        raise Forbidden("Tài khoản hộ kinh doanh do quản trị viên tạo. Hãy liên hệ quản trị viên.")
    login_limit.check_request(request)
    return TokenOut(access_token=await AuthService(s).register(body.email, body.password, body.ten_ho, body.nhom_nganh))


@router.post("/login", response_model=TokenOut)
async def login(body: LoginIn, request: Request, s: AsyncSession = Depends(db_session)):
    login_limit.check_request(request, body.email)  # truoc khi kiem mat khau: do nhieu lan -> 429
    return TokenOut(access_token=await AuthService(s).login(body.email, body.password))


@router.get("/me")
async def me(user: User = Depends(authenticated), s: AsyncSession = Depends(db_session)):
    """Thong tin tai khoan + vai tro de giao dien an/hien chuc nang theo quyen."""
    household = await HouseholdRepository(s).by_user(user.id)
    return {"email": user.email, "role": user.role, "has_household": household is not None}
