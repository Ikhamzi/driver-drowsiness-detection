import uuid

from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.core.config import get_settings
from app.core.database import PostgresSession, get_postgres_session
from app.core.rate_limit import limiter
from app.core.security import clear_session_cookie, create_access_token, set_session_cookie
from app.models.user import User
from app.schemas.user import UpdateProfileRequest

settings = get_settings()
router = APIRouter(prefix="/auth", tags=["auth"])

oauth = OAuth()
oauth.register(
    name="google",
    client_id=settings.google_client_id,
    client_secret=settings.google_client_secret,
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email profile"},
)


@router.get("/login")
@limiter.limit("20/minute")
async def login(request: Request):
    return await oauth.google.authorize_redirect(request, settings.google_redirect_uri)


@router.get("/callback")
@limiter.limit("20/minute")
async def callback(request: Request):
    token = await oauth.google.authorize_access_token(request)
    userinfo = token.get("userinfo") or await oauth.google.userinfo(token=token)

    google_sub = userinfo["sub"]
    email = userinfo["email"]
    name = userinfo.get("name", email)

    async with PostgresSession() as session:
        result = await session.execute(select(User).where(User.google_sub == google_sub))
        user = result.scalar_one_or_none()
        if user is None:
            user = User(id=uuid.uuid4(), google_sub=google_sub, email=email, name=name)
            session.add(user)
        else:
            user.email = email
            user.name = name
        await session.commit()
        await session.refresh(user)

    access_token = create_access_token(user.id)
    response = RedirectResponse(url="/monitor", status_code=303)
    set_session_cookie(response, access_token)
    return response


@router.get("/logout")
async def logout():
    response = RedirectResponse(url="/login", status_code=303)
    clear_session_cookie(response)
    return response


def _serialize_user(user: User) -> dict:
    return {
        "id": str(user.id),
        "email": user.email,
        "name": user.name,
        "emergency_contact_number": user.emergency_contact_number,
    }


@router.get("/me")
async def me(current_user: User = Depends(get_current_user)):
    return _serialize_user(current_user)


@router.put("/me")
async def update_me(
    payload: UpdateProfileRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_postgres_session),
):
    current_user.emergency_contact_number = payload.emergency_contact_number
    session.add(current_user)
    await session.commit()
    await session.refresh(current_user)
    return _serialize_user(current_user)
