"""Tests for the idempotent synthetic furniture factory seed command."""
from decimal import Decimal

from django.core.management import call_command
from django.core.management.base import CommandError
import pytest

from apps.accounts.models import User
from apps.accounts.roles import UserRole
from apps.finance.models import Account, AccountingPeriod
from apps.inventory.models import Product, StockBalance, Warehouse
from apps.manufacturing.models import BillOfMaterials
from apps.procurement.models import Supplier
from apps.sales.models import Customer

STRONG_PASSWORD = "Timber!Factory#2026$Secure"


@pytest.mark.django_db
def test_seed_demo_data_requires_existing_admin():
    with pytest.raises(CommandError):
        call_command("seed_demo_data")


@pytest.mark.django_db
def test_seed_demo_data_is_idempotent_across_repeated_runs():
    User.objects.create_superuser(
        username="seed_admin",
        email="seed_admin@apex-erp.test",
        full_name="Seed Admin",
        password=STRONG_PASSWORD,
    )

    call_command("seed_demo_data")
    assert Warehouse.objects.filter(code="WH-MAIN").count() == 1
    assert Product.objects.count() == 6
    assert Supplier.objects.count() == 3
    assert Customer.objects.count() == 2
    assert BillOfMaterials.objects.filter(is_active=True).count() == 2
    assert Account.objects.count() == 10
    assert AccountingPeriod.objects.count() == 1

    oak_plank = Product.objects.get(sku="OAK-PLANK-8FT")
    wh = Warehouse.objects.get(code="WH-MAIN")
    bal_before = StockBalance.objects.get(product=oak_plank, warehouse=wh).quantity_on_hand
    assert bal_before == Decimal("60.0000")

    # Running a second time must not duplicate records or double opening stock.
    call_command("seed_demo_data")
    assert Warehouse.objects.count() == 1
    assert Product.objects.count() == 6
    assert Supplier.objects.count() == 3
    assert Customer.objects.count() == 2
    assert BillOfMaterials.objects.count() == 2
    assert Account.objects.count() == 10
    assert AccountingPeriod.objects.count() == 1
    assert StockBalance.objects.get(product=oak_plank, warehouse=wh).quantity_on_hand == bal_before
    assert User.objects.filter(role=UserRole.ADMIN).count() == 1
