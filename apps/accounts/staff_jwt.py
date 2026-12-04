"""JWT cookie authentication for server-rendered staff workspace requests."""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken
from rest_framework_simplejwt.settings import api_settings

User = get_user_model()

ACCESS_COOKIE = "staff_access"
REFRESH_COOKIE = "staff_refresh"


def _is_eligible_staff(user):
    return bool(
        user and user.is_authenticated and user.is_active
        and user.status == User.Status.ACTIVE and user.email_verified
        and user.role in (User.Role.AGENT, User.Role.ADMIN)
    )


class StaffJWTMiddleware:
    """Authenticate staff page requests from HttpOnly JWT cookies.

    Access tokens are checked on every request. If expired, a valid refresh
    token may mint a replacement access token for the same eligible staff
    account. No Django login session is created.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.staff_access_cookie_to_set = None
        access_value = request.COOKIES.get(ACCESS_COOKIE)
        refresh_value = request.COOKIES.get(REFRESH_COOKIE)
        user = None

        if access_value:
            try:
                token = AccessToken(access_value)
                user = User.objects.get(pk=token.get("user_id"))
            except (TokenError, User.DoesNotExist, ValueError, TypeError):
                user = None

        if user is None and refresh_value:
            try:
                refresh = RefreshToken(refresh_value)
                user = User.objects.get(pk=refresh.get("user_id"))
                if _is_eligible_staff(user):
                    request.staff_access_cookie_to_set = str(refresh.access_token)
            except (TokenError, User.DoesNotExist, ValueError, TypeError):
                user = None

        if _is_eligible_staff(user):
            request.user = user
        else:
            # Invalidate legacy Django staff sessions: staff pages now require
            # a valid staff JWT cookie, not a pre-existing session cookie.
            current_user = request.user
            if current_user.is_authenticated and current_user.role in (
                User.Role.AGENT, User.Role.ADMIN
            ):
                request.user = AnonymousUser()
            if access_value or refresh_value:
                request.staff_clear_auth_cookies = True

        response = self.get_response(request)
        secure = getattr(settings, "SESSION_COOKIE_SECURE", False)
        if request.staff_access_cookie_to_set:
            response.set_cookie(
                ACCESS_COOKIE, request.staff_access_cookie_to_set,
                httponly=True, secure=secure, samesite="Lax", path="/",
                max_age=int(api_settings.ACCESS_TOKEN_LIFETIME.total_seconds()),
            )
        if getattr(request, "staff_clear_auth_cookies", False):
            response.delete_cookie(ACCESS_COOKIE, path="/", samesite="Lax")
            response.delete_cookie(REFRESH_COOKIE, path="/", samesite="Lax")
        return response
