import uuid

from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.db import models


class UserManager(BaseUserManager):
    """
    Manager for the custom User model.

    Handles creation of normal users and superusers.
    """

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("Email address is required.")

        email = self.normalize_email(email)

        user = self.model(
            email=email,
            **extra_fields,
        )

        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()

        user.save(using=self._db)

        return user

    def create_superuser(self, email, password=None, **extra_fields):
        if not password:
            raise ValueError("Superuser must have a password.")

        if extra_fields.get("is_staff", True) is not True:
            raise ValueError("Superuser must have is_staff=True.")

        if extra_fields.get("is_superuser", True) is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        if extra_fields.get("role", User.Role.ADMIN) != User.Role.ADMIN:
            raise ValueError("Superuser must have role=ADMIN.")

        extra_fields["role"] = User.Role.ADMIN
        extra_fields["is_staff"] = True
        extra_fields["is_superuser"] = True

        return self.create_user(
            email=email,
            password=password,
            **extra_fields,
        )


class User(AbstractBaseUser, PermissionsMixin):
    class Role(models.TextChoices):
        CUSTOMER = "CUSTOMER", "Customer"
        AGENT = "AGENT", "Agent"
        ADMIN = "ADMIN", "Admin"

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        INACTIVE = "INACTIVE", "Inactive"
        SUSPENDED = "SUSPENDED", "Suspended"
        OFFBOARDING = "OFFBOARDING", "Offboarding"
        OFFBOARDED = "OFFBOARDED", "Offboarded"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    email = models.EmailField(
        unique=True,
        db_index=True,
    )

    phone = models.CharField(
        max_length=30,
        blank=True,
        null=True,
    )

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.CUSTOMER,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
    )

    email_verified = models.BooleanField(
        default=False,
    )

    email_verified_at = models.DateTimeField(
        blank=True,
        null=True,
    )

    last_login_at = models.DateTimeField(
        blank=True,
        null=True,
    )

    is_staff = models.BooleanField(
        default=False,
    )

    is_active = models.BooleanField(
        default=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    objects = UserManager()

    USERNAME_FIELD = "email"

    REQUIRED_FIELDS = []

    def __str__(self):
        return self.email

class CustomerProfile(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="customer_profile",
    )

    first_name = models.CharField(
        max_length=100,
    )

    last_name = models.CharField(
        max_length=100,
    )

    address = models.TextField(
        blank=True,
        null=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    def __str__(self):
        return f"{self.first_name} {self.last_name}"

class AgentProfile(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="agent_profile",
    )

    employee_code = models.CharField(
        max_length=50,
        unique=True,
    )

    department = models.CharField(
        max_length=100,
        blank=True,
        null=True,
    )

    specialization = models.CharField(
        max_length=255,
        blank=True,
        null=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    def __str__(self):
        return self.employee_code

class EmployeeInvitation(models.Model):
    """Single-use invitation authorizing an employee to create an Agent account."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        ACCEPTED = "ACCEPTED", "Accepted"
        REVOKED = "REVOKED", "Revoked"
        EXPIRED = "EXPIRED", "Expired"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(db_index=True)
    invited_by = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="employee_invitations_sent"
    )
    employee_code = models.CharField(max_length=50, unique=True)
    department = models.CharField(max_length=100, blank=True, null=True)
    specialization = models.CharField(max_length=255, blank=True, null=True)
    token_hash = models.CharField(max_length=64, unique=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["email"],
                condition=models.Q(status="PENDING"),
                name="unique_pending_employee_invite_email",
            )
        ]

    def __str__(self):
        return f"{self.email} ({self.status})"



class EmployeeOffboarding(models.Model):
    """Auditable employee departure workflow requiring administrator approval."""

    class Status(models.TextChoices):
        PENDING_REVIEW = "PENDING_REVIEW", "Pending review"
        COMPLETED = "COMPLETED", "Completed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="offboarding_records"
    )
    initiated_by = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="initiated_offboardings"
    )
    reason = models.CharField(max_length=255)
    notes = models.TextField(blank=True)
    effective_date = models.DateField()
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING_REVIEW
    )
    approved_by = models.ForeignKey(
        User, on_delete=models.PROTECT, null=True, blank=True,
        related_name="approved_offboardings",
    )
    initiated_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-initiated_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["employee"],
                condition=models.Q(status="PENDING_REVIEW"),
                name="unique_pending_employee_offboarding",
            )
        ]

    def __str__(self):
        return f"Offboarding: {self.employee.email} ({self.status})"


class OffboardingTicketTransfer(models.Model):
    """Proposed and administrator-approved disposition for one active ticket."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending review"
        APPROVED = "APPROVED", "Reassigned"
        ADMIN_QUEUE = "ADMIN_QUEUE", "Administrator queue"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    offboarding = models.ForeignKey(
        EmployeeOffboarding, on_delete=models.PROTECT, related_name="transfers"
    )
    ticket = models.ForeignKey(
        "support.Ticket", on_delete=models.PROTECT, related_name="offboarding_transfers"
    )
    previous_assignment = models.ForeignKey(
        "support.TicketAssignment", on_delete=models.PROTECT,
        related_name="offboarding_transfers",
    )
    proposed_agent = models.ForeignKey(
        User, on_delete=models.PROTECT, null=True, blank=True,
        related_name="proposed_offboarding_transfers",
    )
    approved_agent = models.ForeignKey(
        User, on_delete=models.PROTECT, null=True, blank=True,
        related_name="approved_offboarding_transfers",
    )
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.PENDING
    )
    reviewed_by = models.ForeignKey(
        User, on_delete=models.PROTECT, null=True, blank=True,
        related_name="reviewed_offboarding_transfers",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    exception_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["offboarding", "ticket"],
                name="unique_offboarding_ticket_transfer",
            )
        ]

    def __str__(self):
        return f"{self.ticket.ticket_number}: {self.status}"
