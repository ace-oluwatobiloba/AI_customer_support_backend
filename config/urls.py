"""
Root URL configuration for the AI Customer Support Backend.
"""

from apps.accounts.admin import secure_admin_site
from django.urls import include, path
from rest_framework.authentication import SessionAuthentication
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)

from config.home_views import home
from config.permissions import ActiveStaffOnly
from config.staff_views import staff_login, staff_logout, staff_portal
from config.agent_views import (
    agent_dashboard, agent_queue, agent_my_tickets, agent_ticket_detail,
    agent_claim_ticket, agent_update_ticket, agent_takeover, agent_reply,
)

from apps.conversations.views import chat_page


# Browser documentation uses Django sessions (not the API's JWT-only defaults).
DOC_AUTHENTICATION = [SessionAuthentication]
DOC_PERMISSION = [ActiveStaffOnly]


urlpatterns = [
    # Project landing page.
    path("", home, name="home"),

    # Staff-only browser portal.
    path("staff/login/", staff_login, name="staff-login"),
    path("staff/", staff_portal, name="staff-portal"),
    path("staff/logout/", staff_logout, name="staff-logout"),

    # Agent-facing operational workspace (Django templates; no frontend framework).
    path("staff/agent/", agent_dashboard, name="agent-dashboard"),
    path("staff/agent/queue/", agent_queue, name="agent-queue"),
    path("staff/agent/tickets/", agent_my_tickets, name="agent-my-tickets"),
    path("staff/agent/tickets/<uuid:ticket_id>/", agent_ticket_detail, name="agent-ticket-detail"),
    path("staff/agent/tickets/<uuid:ticket_id>/claim/", agent_claim_ticket, name="agent-claim-ticket"),
    path("staff/agent/tickets/<uuid:ticket_id>/update/", agent_update_ticket, name="agent-update-ticket"),
    path("staff/agent/conversations/<uuid:conversation_id>/takeover/", agent_takeover, name="agent-takeover"),
    path("staff/agent/conversations/<uuid:conversation_id>/reply/", agent_reply, name="agent-reply"),

    # Django administration.
    path(
        "admin/",
        secure_admin_site.urls,
    ),

    # OpenAPI schema and interactive documentation.
    path(
        "api/schema/",
        SpectacularAPIView.as_view(
            authentication_classes=DOC_AUTHENTICATION,
            permission_classes=DOC_PERMISSION,
        ),
        name="schema",
    ),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(
            url_name="schema",
            authentication_classes=DOC_AUTHENTICATION,
            permission_classes=DOC_PERMISSION,
        ),
        name="swagger-ui",
    ),
    path(
        "api/redoc/",
        SpectacularRedocView.as_view(
            url_name="schema",
            authentication_classes=DOC_AUTHENTICATION,
            permission_classes=DOC_PERMISSION,
        ),
        name="redoc",
    ),

    # Registration, email verification, and JWT authentication.
    path(
        "api/v1/auth/",
        include("apps.accounts.urls"),
    ),

    # Knowledge-base document API.
    path(
        "api/v1/knowledge/",
        include("apps.knowledge.urls"),
    ),

    # User notification API.
    path(
        "api/v1/notifications/",
        include("apps.notifications.urls"),
    ),

    # Administrator-only audit API.
    path(
        "api/v1/audit/",
        include("apps.audit.urls"),
    ),

    # Support ticket API.
    path(
        "api/v1/support/",
        include("apps.support.urls"),
    ),

    # Conversation and messaging API.
    path(
        "api/v1/conversations/",
        include("apps.conversations.urls"),
    ),

    # Chat page for customer support.
    path("chat/", chat_page, name="chat-page"),
]
