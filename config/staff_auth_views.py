"""Staff JWT login, refresh and logout endpoints for the staff web portal."""
from django.conf import settings
from django.contrib.auth import authenticate
from django.http import HttpResponseRedirect
from django.shortcuts import render, redirect
from django.views.decorators.http import require_http_methods, require_POST
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.settings import api_settings

from apps.accounts.models import User
from apps.accounts.staff_jwt import ACCESS_COOKIE, REFRESH_COOKIE


def _eligible_staff(user):
    return bool(
        user and user.is_active and user.status == User.Status.ACTIVE
        and user.email_verified
        and user.role in (User.Role.AGENT, User.Role.ADMIN)
    )


def _set_staff_cookies(response, refresh):
    secure = getattr(settings, "SESSION_COOKIE_SECURE", False)
    response.set_cookie(
        ACCESS_COOKIE, str(refresh.access_token), httponly=True,
        secure=secure, samesite="Lax", path="/",
        max_age=int(api_settings.ACCESS_TOKEN_LIFETIME.total_seconds()),
    )
    response.set_cookie(
        REFRESH_COOKIE, str(refresh), httponly=True,
        secure=secure, samesite="Lax", path="/",
        max_age=int(api_settings.REFRESH_TOKEN_LIFETIME.total_seconds()),
    )


@require_http_methods(["GET", "POST"])
def staff_login(request):
    if _eligible_staff(getattr(request, "user", None)):
        return redirect("staff-portal")

    error = None
    if request.method == "POST":
        email = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")
        user = authenticate(request, username=email, password=password)
        if not _eligible_staff(user):
            error = "Invalid credentials or this account is not permitted to access the staff portal."
        else:
            refresh = RefreshToken.for_user(user)
            response = HttpResponseRedirect("/staff/")
            _set_staff_cookies(response, refresh)
            return response
    return render(request, "staff_login.html", {"error": error})


@require_POST
def staff_logout(request):
    response = HttpResponseRedirect("/staff/login/")
    response.delete_cookie(ACCESS_COOKIE, path="/", samesite="Lax")
    response.delete_cookie(REFRESH_COOKIE, path="/", samesite="Lax")
    return response
