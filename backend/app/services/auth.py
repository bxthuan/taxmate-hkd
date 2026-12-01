"""Dang ky / dang nhap. Dang ky tao luon ho kinh doanh cho user."""
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, Forbidden, Unauthorized
from app.core.security import create_access_token, hash_password, verify_password
from app.db.models import Household, User
from app.repositories.repos import HouseholdRepository, UserRepository


class AuthService:
    def __init__(self, session: AsyncSession):
        self.users, self.households = UserRepository(session), HouseholdRepository(session)

    async def register(self, email: str, password: str, ten_ho: str, nhom_nganh: str = "hang_hoa") -> str:
        if await self.users.by_email(email):
            raise Conflict("Email đã được đăng ký.")
        user = await self.users.add(User(email=email.lower(), password_hash=hash_password(password)))
        await self.households.add(Household(user_id=user.id, ten_ho=ten_ho, nhom_nganh=nhom_nganh))
        return create_access_token(str(user.id))

    async def create_admin(self, email: str, password: str) -> None:
        """Tai khoan quan tri (khong gan ho kinh doanh). Idempotent."""
        if not await self.users.by_email(email):
            await self.users.add(User(email=email.lower(), password_hash=hash_password(password), role="admin"))

    async def login(self, email: str, password: str) -> str:
        user = await self.users.by_email(email)
        if not user or not verify_password(password, user.password_hash):
            raise Unauthorized("Email hoặc mật khẩu không đúng.")
        if not user.is_active:
            raise Forbidden("Tài khoản đã bị khóa. Liên hệ quản trị viên.")
        return create_access_token(str(user.id))
