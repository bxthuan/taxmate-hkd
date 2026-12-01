"""FastAPI dependencies: session DB, user hien tai, ho kinh doanh hien tai."""
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass

from fastapi import Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.container import Container, get_container
from app.core.errors import Forbidden, NotFound, Unauthorized
from app.core.security import decode_access_token
from app.db.models import Household, User
from app.db.session import unit_of_work
from app.repositories.repos import HouseholdRepository, UserRepository


async def db_session(c: Container = Depends(get_container)) -> AsyncIterator[AsyncSession]:
    async with unit_of_work(c.sessions) as s:
        yield s


@dataclass
class CurrentUser:
    user: User
    household: Household


ADMIN, USER = "admin", "user"


async def authenticated(authorization: str = Header(default=""), s: AsyncSession = Depends(db_session)) -> User:
    """Xac thuc JWT -> User dang hoat dong (chua kiem tra vai tro)."""
    if not authorization.lower().startswith("bearer "):
        raise Unauthorized("Thiếu token đăng nhập.")
    user = await UserRepository(s).get(uuid.UUID(decode_access_token(authorization[7:])))
    if not user:
        raise Unauthorized("Tài khoản không tồn tại.")
    if not user.is_active:
        raise Forbidden("Tài khoản đã bị khóa. Liên hệ quản trị viên.")
    return user


async def require_admin(user: User = Depends(authenticated)) -> User:
    """Chi admin: quan ly ho kinh doanh, kho van ban, quy tac thue."""
    if user.role != ADMIN:
        raise Forbidden("Chức năng này chỉ dành cho quản trị viên.")
    return user


async def current_user(user: User = Depends(authenticated), s: AsyncSession = Depends(db_session)) -> CurrentUser:
    """Nguoi dung cua mot ho kinh doanh (moi route nghiep vu cua ho dung dependency nay)."""
    household = await HouseholdRepository(s).by_user(user.id)
    if not household:
        raise NotFound("Tài khoản chưa có hộ kinh doanh.")
    return CurrentUser(user, household)


async def budget_guard(_: User = Depends(authenticated)) -> None:
    """Het han muc AI trong ngay -> 503 tieng Viet ngay tai API (khong goi nha cung cap).
    Phu thuoc `authenticated`: xac thuc LUON chay truoc (nguoi chua dang nhap khong biet duoc tinh trang han muc)."""
    from app.container import get_container
    c = get_container()
    if c.budget is not None:
        await c.budget.guard()
