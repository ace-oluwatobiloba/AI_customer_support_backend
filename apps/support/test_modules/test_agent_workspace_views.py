from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.support.models import Ticket, TicketAssignment

User = get_user_model()


class AgentWorkspaceViewTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(email="workspace.customer@example.com", password="CustomerPass123!")
        self.agent = User.objects.create_user(email="workspace.agent@example.com", password="AgentPass123!", role=User.Role.AGENT)
        self.other_agent = User.objects.create_user(email="workspace.other@example.com", password="AgentPass123!", role=User.Role.AGENT)
        self.ticket = Ticket.objects.create(
            ticket_number="TKT-WORKSPACE-001", customer=self.customer,
            created_by=self.customer, created_source=Ticket.CreatedSource.CUSTOMER,
            title="Escalated workspace ticket", description="Customer needs help.",
            status=Ticket.Status.ESCALATED,
        )

    def test_agent_dashboard_requires_staff_session_and_renders(self):
        self.client.force_login(self.agent)
        response = self.client.get(reverse("agent-dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Agent dashboard")

    def test_agent_can_claim_from_queue(self):
        self.client.force_login(self.agent)
        response = self.client.post(reverse("agent-claim-ticket", args=[self.ticket.pk]))
        self.assertRedirects(response, reverse("agent-queue"))
        self.assertTrue(TicketAssignment.objects.filter(ticket=self.ticket, agent=self.agent, unassigned_at__isnull=True).exists())

    def test_agent_cannot_open_another_agents_ticket(self):
        TicketAssignment.objects.create(ticket=self.ticket, agent=self.other_agent, assigned_by=self.other_agent)
        self.client.force_login(self.agent)
        response = self.client.get(reverse("agent-ticket-detail", args=[self.ticket.pk]))
        self.assertEqual(response.status_code, 404)

    def test_customer_is_forbidden_from_agent_workspace(self):
        self.client.force_login(self.customer)
        response = self.client.get(reverse("agent-dashboard"))
        self.assertEqual(response.status_code, 403)
