"""Idempotent synthetic demo data seeder for a furniture manufacturing factory."""
import calendar
from datetime import date
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.roles import UserRole
from apps.finance.selectors import list_accounting_periods
from apps.finance.services import (
    create_accounting_period,
    ensure_default_chart_of_accounts,
)
from apps.inventory.models import ProductType
from apps.inventory.selectors import list_products, list_stock_balances, list_warehouses
from apps.inventory.services import create_product, create_warehouse, record_stock_receipt
from apps.manufacturing.selectors import list_boms
from apps.manufacturing.services import create_bom
from apps.procurement.selectors import list_suppliers
from apps.procurement.services import create_supplier
from apps.sales.selectors import list_customers
from apps.sales.services import create_customer

SEED_WAREHOUSE = {
    "code": "WH-MAIN",
    "name": "Main Timber & Assembly Yard",
    "location": "Building A, Apex Industrial Park",
}

SEED_PRODUCTS = [
    {
        "sku": "OAK-PLANK-8FT",
        "name": "Kiln-Dried White Oak Plank 8ft",
        "product_type": ProductType.RAW_MATERIAL,
        "unit_of_measure": "EA",
        "unit_cost": Decimal("24.5000"),
        "unit_price": Decimal("0.00"),
        "reorder_level": Decimal("20.0000"),
        "opening_stock": Decimal("60.0000"),
    },
    {
        "sku": "WALNUT-VENEER-4X8",
        "name": "Walnut Veneer Sheet 4x8ft",
        "product_type": ProductType.RAW_MATERIAL,
        "unit_of_measure": "EA",
        "unit_cost": Decimal("42.0000"),
        "unit_price": Decimal("0.00"),
        "reorder_level": Decimal("10.0000"),
        "opening_stock": Decimal("18.0000"),
    },
    {
        "sku": "BRASS-SCREW-BOX100",
        "name": "Brass Wood Screws (Box of 100)",
        "product_type": ProductType.COMPONENT,
        "unit_of_measure": "BOX",
        "unit_cost": Decimal("8.5000"),
        "unit_price": Decimal("0.00"),
        "reorder_level": Decimal("15.0000"),
        "opening_stock": Decimal("30.0000"),
    },
    {
        "sku": "MATTE-LACQUER-GAL",
        "name": "Low-VOC Matte Wood Lacquer (1 Gal)",
        "product_type": ProductType.RAW_MATERIAL,
        "unit_of_measure": "GAL",
        "unit_cost": Decimal("36.0000"),
        "unit_price": Decimal("0.00"),
        "reorder_level": Decimal("8.0000"),
        "opening_stock": Decimal("12.0000"),
    },
    {
        "sku": "OAK-DINING-CHAIR",
        "name": "Solid Oak Dining Chair",
        "product_type": ProductType.FINISHED_GOOD,
        "unit_of_measure": "EA",
        "unit_cost": Decimal("85.0000"),
        "unit_price": Decimal("199.95"),
        "reorder_level": Decimal("5.0000"),
        "opening_stock": Decimal("8.0000"),
    },
    {
        "sku": "OAK-DINING-TABLE",
        "name": "6-Seat White Oak Dining Table",
        "product_type": ProductType.FINISHED_GOOD,
        "unit_of_measure": "EA",
        "unit_cost": Decimal("310.0000"),
        "unit_price": Decimal("649.50"),
        "reorder_level": Decimal("2.0000"),
        "opening_stock": Decimal("3.0000"),
    },
]

SEED_SUPPLIERS = [
    {
        "code": "SUP-TIMBER",
        "name": "Northern Hardwoods Supply Co.",
        "email": "orders@northernhardwoods.test",
        "phone": "+1-555-0101",
        "payment_terms_days": 30,
    },
    {
        "code": "SUP-HARDWARE",
        "name": "Precision Joinery & Fasteners Ltd.",
        "email": "sales@precisionjoinery.test",
        "phone": "+1-555-0102",
        "payment_terms_days": 45,
    },
    {
        "code": "SUP-FINISH",
        "name": "EcoCoat Industrial Finishes",
        "email": "dispatch@ecocoat.test",
        "phone": "+1-555-0103",
        "payment_terms_days": 30,
    },
]

SEED_CUSTOMERS = [
    {
        "code": "CUST-NORDIC",
        "name": "Nordic Living Retailers",
        "email": "purchasing@nordicliving.test",
        "phone": "+1-555-0201",
        "billing_address": "410 Harbor Commerce Way, Portland, OR",
    },
    {
        "code": "CUST-ATELIER",
        "name": "Atelier Home Furnishings",
        "email": "ap@atelierhome.test",
        "phone": "+1-555-0202",
        "billing_address": "88 Oakridge Blvd, Austin, TX",
    },
]

SEED_BOMS = [
    {
        "product_sku": "OAK-DINING-CHAIR",
        "notes": "Standard Solid Oak Dining Chair BOM",
        "lines": [
            {"component_sku": "OAK-PLANK-8FT", "quantity_per_unit": Decimal("2.0000")},
            {"component_sku": "BRASS-SCREW-BOX100", "quantity_per_unit": Decimal("1.0000")},
            {"component_sku": "MATTE-LACQUER-GAL", "quantity_per_unit": Decimal("0.2500")},
        ],
    },
    {
        "product_sku": "OAK-DINING-TABLE",
        "notes": "Standard 6-Seat White Oak Dining Table BOM",
        "lines": [
            {"component_sku": "OAK-PLANK-8FT", "quantity_per_unit": Decimal("6.0000")},
            {"component_sku": "WALNUT-VENEER-4X8", "quantity_per_unit": Decimal("2.0000")},
            {"component_sku": "BRASS-SCREW-BOX100", "quantity_per_unit": Decimal("2.0000")},
            {"component_sku": "MATTE-LACQUER-GAL", "quantity_per_unit": Decimal("0.5000")},
        ],
    },
]


class Command(BaseCommand):
    """Seed deterministic synthetic furniture-factory data safely and idempotently."""

    help = (
        "Seed synthetic furniture-factory warehouse, products, opening stock, "
        "suppliers, and customers."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--actor-username",
            type=str,
            default="",
            help="Existing admin username to attribute seed records (defaults to first admin).",
        )

    def handle(self, *args, **options):
        actor_username = (options.get("actor_username") or "").strip()
        if actor_username:
            actor = User.objects.filter(username=actor_username, is_active=True).first()
        else:
            actor = (
                User.objects.filter(role=UserRole.ADMIN, is_active=True)
                .order_by("created_at")
                .first()
            )

        if actor is None:
            raise CommandError(
                "No active admin user found. Run 'manage.py create_initial_admin' first."
            )

        with transaction.atomic():
            accounts_by_code = ensure_default_chart_of_accounts(company_code=actor.company_code)
            today = timezone.localdate()
            period_created = False
            if not list_accounting_periods(company_code=actor.company_code).exists():
                last_day = calendar.monthrange(today.year, today.month)[1]
                create_accounting_period(
                    actor=actor,
                    name=f"{today.year:04d}-{today.month:02d}",
                    start_date=date(today.year, today.month, 1),
                    end_date=date(today.year, today.month, last_day),
                )
                period_created = True

            warehouse = (
                list_warehouses(company_code=actor.company_code)
                .filter(code=SEED_WAREHOUSE["code"])
                .first()
            )
            if warehouse is None:
                warehouse = create_warehouse(
                    actor=actor,
                    code=SEED_WAREHOUSE["code"],
                    name=SEED_WAREHOUSE["name"],
                    location=SEED_WAREHOUSE["location"],
                )

            created_products = 0
            seeded_receipts = 0
            for item in SEED_PRODUCTS:
                product = (
                    list_products(company_code=actor.company_code)
                    .filter(sku=item["sku"])
                    .first()
                )
                if product is None:
                    product = create_product(
                        actor=actor,
                        sku=item["sku"],
                        name=item["name"],
                        product_type=item["product_type"],
                        unit_of_measure=item["unit_of_measure"],
                        unit_cost=item["unit_cost"],
                        unit_price=item["unit_price"],
                        reorder_level=item["reorder_level"],
                    )
                    created_products += 1

                has_balance = list_stock_balances(
                    company_code=actor.company_code,
                    product_id=product.id,
                    warehouse_id=warehouse.id,
                ).exists()
                if not has_balance and item["opening_stock"] > Decimal("0"):
                    record_stock_receipt(
                        actor=actor,
                        product=product,
                        warehouse=warehouse,
                        quantity=item["opening_stock"],
                        unit_cost=item["unit_cost"],
                        reference_type="seed.OpeningStock",
                        notes="Synthetic demo opening stock",
                    )
                    seeded_receipts += 1

            created_suppliers = 0
            for sup in SEED_SUPPLIERS:
                exists = (
                    list_suppliers(company_code=actor.company_code)
                    .filter(code=sup["code"])
                    .exists()
                )
                if not exists:
                    create_supplier(actor=actor, **sup)
                    created_suppliers += 1

            created_customers = 0
            for cust in SEED_CUSTOMERS:
                exists = (
                    list_customers(company_code=actor.company_code)
                    .filter(code=cust["code"])
                    .exists()
                )
                if not exists:
                    create_customer(actor=actor, **cust)
                    created_customers += 1

            products_by_sku = {
                p.sku: p for p in list_products(company_code=actor.company_code)
            }
            created_boms = 0
            for bom_spec in SEED_BOMS:
                target_prod = products_by_sku[bom_spec["product_sku"]]
                if not list_boms(
                    company_code=actor.company_code, product_id=target_prod.id
                ).exists():
                    create_bom(
                        actor=actor,
                        product_id=target_prod.id,
                        notes=bom_spec["notes"],
                        lines=[
                            {
                                "component_id": products_by_sku[line["component_sku"]].id,
                                "quantity_per_unit": line["quantity_per_unit"],
                            }
                            for line in bom_spec["lines"]
                        ],
                    )
                    created_boms += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Demo seed complete (warehouse={warehouse.code}, new_products={created_products}, "
                f"opening_receipts={seeded_receipts}, new_suppliers={created_suppliers}, "
                f"new_customers={created_customers}, new_boms={created_boms}, "
                f"coa_accounts={len(accounts_by_code)}, new_period={period_created})."
            )
        )
