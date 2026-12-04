"""Root URL configuration for the AI Customer Support Backend."""
from apps.accounts.admin import secure_admin_site
from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView,
)
from config.home_views import home
from apps.accounts.authentication import StaffCookieJWTAuthentication
from config.permissions import ActiveAdministratorOnly
from config.staff_views import staff_portal
from config.staff_auth_views import staff_login, staff_logout
from config.agent_views import (
    agent_dashboard, agent_queue, agent_my_tickets, agent_ticket_detail,
    agent_claim_ticket, agent_update_ticket, agent_takeover, agent_reply,
)
from config.admin_staff_views import (
    admin_staff_dashboard, admin_employee_list, admin_initiate_offboarding,
    admin_offboarding_detail, admin_review_offboarding_transfer,
    admin_complete_offboarding, admin_ticket_queue,
    admin_resolve_ticket_queue_item,
)
from apps.conversations.views import chat_page

DOC_AUTHENTICATION = [StaffCookieJWTAuthentication]
DOC_PERMISSION = [ActiveAdministratorOnly]

urlpatterns = [
    path("", home, name="home"),
    path("staff/login/", staff_login, name="staff-login"),
    path("staff/", staff_portal, name="staff-portal"),
    path("staff/logout/", staff_logout, name="staff-logout"),

    path("staff/agent/", agent_dashboard, name="agent-dashboard"),
    path("staff/agent/queue/", agent_queue, name="agent-queue"),
    path("staff/agent/tickets/", agent_my_tickets, name="agent-my-tickets"),
    path("staff/agent/tickets/<uuid:ticket_id>/", agent_ticket_detail, name="agent-ticket-detail"),
    path("staff/agent/tickets/<uuid:ticket_id>/claim/", agent_claim_ticket, name="agent-claim-ticket"),
    path("staff/agent/tickets/<uuid:ticket_id>/update/", agent_update_ticket, name="agent-update-ticket"),
    path("staff/agent/conversations/<uuid:conversation_id>/takeover/", agent_takeover, name="agent-takeover"),
    path("staff/agent/conversations/<uuid:conversation_id>/reply/", agent_reply, name="agent-reply"),

    path("staff/admin/", admin_staff_dashboard, name="admin-staff-dashboard"),
    path("staff/admin/employees/", admin_employee_list, name="admin-employees"),
    path("staff/admin/tickets/queue/", admin_ticket_queue, name="admin-ticket-queue"),
    path("staff/admin/tickets/queue/<uuid:transfer_id>/assign/", admin_resolve_ticket_queue_item, name="admin-resolve-ticket-queue-item"),
    path("staff/admin/employees/<uuid:user_id>/offboard/", admin_initiate_offboarding, name="admin-initiate-offboarding"),
    path("staff/admin/offboarding/<uuid:offboarding_id>/", admin_offboarding_detail, name="admin-offboarding-detail"),
    path("staff/admin/offboarding/<uuid:offboarding_id>/transfers/<uuid:transfer_id>/", admin_review_offboarding_transfer, name="admin-review-offboarding-transfer"),
    path("staff/admin/offboarding/<uuid:offboarding_id>/complete/", admin_complete_offboarding, name="admin-complete-offboarding"),

    path("admin/", secure_admin_site.urls),
    path("api/schema/", SpectacularAPIView.as_view(
        authentication_classes=DOC_AUTHENTICATION, permission_classes=DOC_PERMISSION,
    ), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(
        url_name="schema", authentication_classes=DOC_AUTHENTICATION,
        permission_classes=DOC_PERMISSION,
    ), name="swagger-ui"),
    path("api/redoc/", SpectacularRedocView.as_view(
        url_name="schema", authentication_classes=DOC_AUTHENTICATION,
        permission_classes=DOC_PERMISSION,
    ), name="redoc"),
    path("api/v1/auth/", include("apps.accounts.urls")),
    path("api/v1/knowledge/", include("apps.knowledge.urls")),
    path("api/v1/notifications/", include("apps.notifications.urls")),
    path("api/v1/audit/", include("apps.audit.urls")),
    path("api/v1/support/", include("apps.support.urls")),
    path("api/v1/conversations/", include("apps.conversations.urls")),
    path("chat/", chat_page, name="chat-page"),
]
