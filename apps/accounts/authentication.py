"""
Custom JWT authentication enforcing application account eligibility.
"""

from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication

from apps.accounts.models import User


class EligibleAccountJWTAuthentication(JWTAuthentication):
    """
    Authenticate JWT requests only for active, verified accounts.
    """

    def get_user(self, validated_token):
        user = super().get_user(validated_token)

        if (
            not user.is_active
            or user.status != User.Status.ACTIVE
            or not user.email_verified
        ):
            raise AuthenticationFailed(
                "Your account is not permitted to access this resource.",
                code="account_not_eligible",
            )

        return user

class StaffCookieJWTAuthentication(EligibleAccountJWTAuthentication):
    """Accept the staff portal's HttpOnly access cookie on API requests."""

    cookie_name = "staff_access"

    def authenticate(self, request):
        header = self.get_header(request)
        # Bearer tokens are handled by the standard eligible-account
        # authenticator that follows this class in REST_FRAMEWORK settings.
        if header is not None:
            return None

        raw_token = request.COOKIES.get(self.cookie_name)
        if not raw_token:
            return None
        validated_token = self.get_validated_token(raw_token)
        user = self.get_user(validated_token)
        if user.role not in (User.Role.AGENT, User.Role.ADMIN):
            raise AuthenticationFailed("A staff account is required.")
        return user, validated_token
