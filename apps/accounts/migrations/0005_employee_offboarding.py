# Generated for employee lifecycle management.
import uuid
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0004_employeeinvitation"),
        ("support", "0004_alter_ticket_created_by_and_more"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterField(
            model_name="user",
            name="status",
            field=models.CharField(
                choices=[
                    ("ACTIVE", "Active"), ("INACTIVE", "Inactive"),
                    ("SUSPENDED", "Suspended"),
                    ("OFFBOARDING", "Offboarding"),
                    ("OFFBOARDED", "Offboarded"),
                ],
                default="ACTIVE", max_length=20,
            ),
        ),
        migrations.CreateModel(
            name="EmployeeOffboarding",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("reason", models.CharField(max_length=255)),
                ("notes", models.TextField(blank=True)),
                ("effective_date", models.DateField()),
                ("status", models.CharField(
                    choices=[("PENDING_REVIEW", "Pending review"), ("COMPLETED", "Completed")],
                    default="PENDING_REVIEW", max_length=20,
                )),
                ("initiated_at", models.DateTimeField(auto_now_add=True)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                ("approved_by", models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                    related_name="approved_offboardings", to=settings.AUTH_USER_MODEL,
                )),
                ("employee", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name="offboarding_records", to=settings.AUTH_USER_MODEL,
                )),
                ("initiated_by", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name="initiated_offboardings", to=settings.AUTH_USER_MODEL,
                )),
            ],
            options={"ordering": ["-initiated_at"]},
        ),
        migrations.CreateModel(
            name="OffboardingTicketTransfer",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("status", models.CharField(
                    choices=[
                        ("PENDING", "Pending review"), ("APPROVED", "Reassigned"),
                        ("ADMIN_QUEUE", "Administrator queue"),
                    ],
                    default="PENDING", max_length=16,
                )),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("exception_reason", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("approved_agent", models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                    related_name="approved_offboarding_transfers", to=settings.AUTH_USER_MODEL,
                )),
                ("offboarding", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name="transfers", to="accounts.employeeoffboarding",
                )),
                ("previous_assignment", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name="offboarding_transfers", to="support.ticketassignment",
                )),
                ("proposed_agent", models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                    related_name="proposed_offboarding_transfers", to=settings.AUTH_USER_MODEL,
                )),
                ("reviewed_by", models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                    related_name="reviewed_offboarding_transfers", to=settings.AUTH_USER_MODEL,
                )),
                ("ticket", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name="offboarding_transfers", to="support.ticket",
                )),
            ],
            options={"ordering": ["created_at"]},
        ),
        migrations.AddConstraint(
            model_name="employeeoffboarding",
            constraint=models.UniqueConstraint(
                condition=models.Q(("status", "PENDING_REVIEW")),
                fields=("employee",), name="unique_pending_employee_offboarding",
            ),
        ),
        migrations.AddConstraint(
            model_name="offboardingtickettransfer",
            constraint=models.UniqueConstraint(
                fields=("offboarding", "ticket"),
                name="unique_offboarding_ticket_transfer",
            ),
        ),
    ]
