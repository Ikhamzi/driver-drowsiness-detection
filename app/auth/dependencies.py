from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_postgres_session
from app.core.security import COOKIE_NAME, decode_access_token
from app.models.user import User


class RedirectToLogin(Exception):
    """Raised by page routes when there is no valid session; handled in main.py."""


async def resolve_user_from_token(token: str | None, session: AsyncSession) -> User | None:
    if token is None:
        return None
    user_id = decode_access_token(token)
    if user_id is None:
        return None
    return await session.get(User, user_id)


async def get_current_user(
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> User:
    """Guards JSON/API routes and the WebSocket handshake: 401 on failure, never a redirect."""
    user = await resolve_user_from_token(request.cookies.get(COOKIE_NAME), session)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    return user


async def get_current_user_for_page(
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> User:
    """Guards server-rendered pages: redirects to /login instead of raising 401."""
    user = await resolve_user_from_token(request.cookies.get(COOKIE_NAME), session)
    if user is None:
        raise RedirectToLogin()
    return user
