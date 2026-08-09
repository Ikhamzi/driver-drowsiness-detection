from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import RedirectToLogin, get_current_user_for_page, resolve_user_from_token
from app.core.database import get_postgres_session
from app.core.security import COOKIE_NAME
from app.core.templates import templates
from app.models.user import User

router = APIRouter(tags=["pages"])


@router.get("/")
async def index(request: Request, session: AsyncSession = Depends(get_postgres_session)):
    user = await resolve_user_from_token(request.cookies.get(COOKIE_NAME), session)
    return RedirectResponse(url="/monitor" if user else "/login")


@router.get("/login")
async def login_page(request: Request):
    return templates.TemplateResponse(request=request, name="login.html")


@router.get("/monitor")
async def monitor_page(request: Request, session: AsyncSession = Depends(get_postgres_session)):
    if request.query_params.get("demo") == "1":
        return templates.TemplateResponse(request=request, name="monitor.html", context={"user": None, "demo": True})

    user = await resolve_user_from_token(request.cookies.get(COOKIE_NAME), session)
    if user is None:
        raise RedirectToLogin()
    return templates.TemplateResponse(request=request, name="monitor.html", context={"user": user, "demo": False})


@router.get("/dashboard")
async def dashboard_page(request: Request, current_user: User = Depends(get_current_user_for_page)):
    return templates.TemplateResponse(request=request, name="dashboard.html", context={"user": current_user})
