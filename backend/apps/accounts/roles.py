"""RBAC role definitions for the Enterprise ERP system."""
from django.db import models


class UserRole(models.TextChoices):
    """Least-privilege organizational roles."""

    SALES = "sales", "Sales"
    WAREHOUSE = "warehouse", "Warehouse"
    PROCUREMENT = "procurement", "Procurement"
    PRODUCTION = "production", "Production"
    FINANCE = "finance", "Finance"
    MANAGER = "manager", "Manager"
    ADMIN = "admin", "Admin"
