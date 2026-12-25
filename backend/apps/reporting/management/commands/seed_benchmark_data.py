"""Dev-only management command to seed high-volume benchmark data (10k orders, 150k rows)."""
from decimal import Decimal
import os
import uuid

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.roles import UserRole
from apps.finance.models import (
    Account,
    AccountCode,
    AccountingPeriod,
    AccountingPeriodStatus,
    JournalEntry,
    JournalEntryStatus,
    JournalLine,
)
from apps.inventory.models import (
    InventoryTransaction,
    Product,
    ProductType,
    StockBalance,
    TransactionType,
    Warehouse,
)
from apps.sales.models import Customer, SalesOrder, SalesOrderLine, SalesOrderStatus


def _assert_dev_or_bench_env() -> None:
    if not getattr(settings, "DEBUG", False):
        raise CommandError("seed_benchmark_data refuses to run when DEBUG is False.")
    settings_module = (os.environ.get("DJANGO_SETTINGS_MODULE") or "").strip().lower()
    if "prod" in settings_module or getattr(settings, "SECURE_SSL_REDIRECT", False):
        raise CommandError("seed_benchmark_data refuses to run under production settings.")


class Command(BaseCommand):
    """Populate 10,000 sales orders and 150,000+ ledger rows keeping all invariants exact."""

    help = "Dev/benchmark only: seeds 10k sales orders and 150k+ ledger rows."

    def add_arguments(self, parser):
        parser.add_argument("--orders", type=int, default=10000)
        parser.add_argument("--journal-entries", type=int, default=50000)
        parser.add_argument("--inventory-rows", type=int, default=50000)
        parser.add_argument("--bench-users", type=int, default=20)
        parser.add_argument("--contention-qty", type=int, default=250)

    def handle(self, *args, **options):
        _assert_dev_or_bench_env()

        call_command("seed_demo_data")

        bench_password = (
            os.environ.get("ERP_BENCH_PASSWORD")
            or os.environ.get("ERP_DEV_MANAGER_PASSWORD")
            or ""
        ).strip()
        if not bench_password:
            raise CommandError(
                "Set ERP_DEV_MANAGER_PASSWORD or ERP_BENCH_PASSWORD in .env."
            )

        admin_user = (
            User.objects.filter(company_code="DEFAULT", is_active=True)
            .order_by("created_at")
            .first()
        )
        if admin_user is None:
            raise CommandError("Run create_initial_admin or seed_dev_users first.")

        n_bench_users = options["bench_users"]
        created_users = 0
        for idx in range(n_bench_users):
            uname = f"bench_user_{idx:02d}"
            user, created = User.objects.get_or_create(
                username=uname,
                defaults={
                    "email": f"{uname}@synthetic.local",
                    "full_name": f"Benchmark User {idx:02d}",
                    "role": UserRole.MANAGER,
                    "company_code": "DEFAULT",
                    "is_active": True,
                },
            )
            if created:
                user.set_password(bench_password)
                user.save()
                created_users += 1

        wh_bench, _ = Warehouse.objects.get_or_create(
            company_code="DEFAULT",
            code="WH-BENCH",
            defaults={
                "name": "Benchmark Distribution Center",
                "location": "Bench Bay",
                "is_active": True,
            },
        )
        prod_bulk, _ = Product.objects.get_or_create(
            company_code="DEFAULT",
            sku="BENCH-BULK-01",
            defaults={
                "name": "Benchmark Raw Timber Lot",
                "product_type": ProductType.RAW_MATERIAL,
                "unit_of_measure": "EA",
                "unit_cost": Decimal("10.0000"),
                "unit_price": Decimal("25.00"),
                "reorder_level": Decimal("10.0000"),
                "currency": "USD",
                "is_active": True,
            },
        )
        prod_contend, _ = Product.objects.get_or_create(
            company_code="DEFAULT",
            sku="BENCH-CONTENTION",
            defaults={
                "name": "Benchmark Contention Dining Table",
                "product_type": ProductType.FINISHED_GOOD,
                "unit_of_measure": "EA",
                "unit_cost": Decimal("50.0000"),
                "unit_price": Decimal("140.00"),
                "reorder_level": Decimal("25.0000"),
                "currency": "USD",
                "is_active": True,
            },
        )
        customer = Customer.objects.filter(company_code="DEFAULT", code="CUST-NORDIC").first()
        if customer is None:
            customer = Customer.objects.filter(company_code="DEFAULT").first()

        accounts_by_code = {
            acc.code: acc
            for acc in Account.objects.filter(
                company_code="DEFAULT",
                code__in=[
                    AccountCode.CASH,
                    AccountCode.RAW_MATERIAL_INVENTORY,
                    AccountCode.FINISHED_GOODS_INVENTORY,
                    AccountCode.OPENING_BALANCE_EQUITY,
                    AccountCode.REVENUE,
                    AccountCode.INVENTORY_ADJUSTMENT,
                ],
            )
        }
        period = AccountingPeriod.objects.filter(
            company_code="DEFAULT", status=AccountingPeriodStatus.OPEN
        ).first()
        if period is None:
            raise CommandError("No open AccountingPeriod found for DEFAULT company.")

        today = timezone.localdate()

        # 1. Contention SKU: ensure exact finite available quantity matches GL 1210.
        contend_bal, _ = StockBalance.objects.get_or_create(
            company_code="DEFAULT",
            product=prod_contend,
            warehouse=wh_bench,
            defaults={
                "quantity_on_hand": Decimal("0.0000"),
                "quantity_reserved": Decimal("0.0000"),
                "average_unit_cost": Decimal("50.0000"),
                "inventory_value": Decimal("0.00"),
            },
        )
        desired_avail = Decimal(str(options["contention_qty"]))
        current_avail = contend_bal.quantity_on_hand - contend_bal.quantity_reserved
        if current_avail < desired_avail:
            top_up_qty = (desired_avail - current_avail).quantize(Decimal("0.0001"))
            top_up_val = (top_up_qty * Decimal("50.00")).quantize(Decimal("0.01"))
            with transaction.atomic():
                bal = StockBalance.objects.select_for_update().get(pk=contend_bal.pk)
                bal.quantity_on_hand += top_up_qty
                bal.inventory_value += top_up_val
                bal.average_unit_cost = Decimal("50.0000")
                bal.save(
                    update_fields=[
                        "quantity_on_hand",
                        "inventory_value",
                        "average_unit_cost",
                        "updated_at",
                    ]
                )
                ref_id = str(uuid.uuid4())
                InventoryTransaction.objects.create(
                    company_code="DEFAULT",
                    product=prod_contend,
                    warehouse=wh_bench,
                    transaction_type=TransactionType.RECEIPT,
                    quantity_delta=top_up_qty,
                    reserved_delta=Decimal("0.0000"),
                    unit_cost=Decimal("50.0000"),
                    total_cost=top_up_val,
                    currency="USD",
                    reference_type="benchmark.opening",
                    reference_id=ref_id,
                    notes="Benchmark contention pool top-up",
                    created_by=admin_user,
                )
                je = JournalEntry.objects.create(
                    company_code="DEFAULT",
                    entry_number=f"JE-BC-{uuid.uuid4().hex[:10].upper()}",
                    entry_date=today,
                    period=period,
                    status=JournalEntryStatus.POSTED,
                    is_manual=False,
                    source_type="benchmark.opening",
                    source_id=ref_id,
                    event="bench_contend_topup",
                    description="Benchmark contention inventory capitalization",
                    currency="USD",
                    created_by=admin_user,
                    posted_by=admin_user,
                    posted_at=timezone.now(),
                )
                JournalLine.objects.bulk_create(
                    [
                        JournalLine(
                            entry=je,
                            line_number=1,
                            account=accounts_by_code[AccountCode.FINISHED_GOODS_INVENTORY],
                            debit=top_up_val,
                            credit=Decimal("0.00"),
                            description="DR Finished Goods Inventory (Bench)",
                        ),
                        JournalLine(
                            entry=je,
                            line_number=2,
                            account=accounts_by_code[AccountCode.OPENING_BALANCE_EQUITY],
                            debit=Decimal("0.00"),
                            credit=top_up_val,
                            description="CR Opening Equity (Bench)",
                        ),
                    ]
                )

        # 2. Bulk InventoryTransaction rows + matching balanced Inventory GL entries.
        existing_inv = InventoryTransaction.objects.filter(
            company_code="DEFAULT", reference_type="benchmark.bulk_inv"
        ).count()
        inv_needed = max(0, options["inventory_rows"] - existing_inv)
        if inv_needed > 0:
            batch_size = 5000
            for start in range(0, inv_needed, batch_size):
                count = min(batch_size, inv_needed - start)
                batch_val = Decimal(count) * Decimal("10.00")
                with transaction.atomic():
                    txs = [
                        InventoryTransaction(
                            company_code="DEFAULT",
                            product=prod_bulk,
                            warehouse=wh_bench,
                            transaction_type=TransactionType.RECEIPT,
                            quantity_delta=Decimal("1.0000"),
                            reserved_delta=Decimal("0.0000"),
                            unit_cost=Decimal("10.0000"),
                            total_cost=Decimal("10.00"),
                            currency="USD",
                            reference_type="benchmark.bulk_inv",
                            reference_id=f"BINV-{existing_inv + start + i:06d}",
                            notes="Benchmark ledger volume",
                            created_by=admin_user,
                        )
                        for i in range(count)
                    ]
                    InventoryTransaction.objects.bulk_create(txs, batch_size=batch_size)
                    bal, _ = StockBalance.objects.select_for_update().get_or_create(
                        company_code="DEFAULT",
                        product=prod_bulk,
                        warehouse=wh_bench,
                        defaults={
                            "quantity_on_hand": Decimal("0.0000"),
                            "quantity_reserved": Decimal("0.0000"),
                            "average_unit_cost": Decimal("10.0000"),
                            "inventory_value": Decimal("0.00"),
                        },
                    )
                    bal.quantity_on_hand += Decimal(count)
                    bal.inventory_value += batch_val
                    bal.average_unit_cost = Decimal("10.0000")
                    bal.save(
                        update_fields=[
                            "quantity_on_hand",
                            "inventory_value",
                            "average_unit_cost",
                            "updated_at",
                        ]
                    )
                    je = JournalEntry.objects.create(
                        company_code="DEFAULT",
                        entry_number=f"JE-BINV-{existing_inv + start:06d}",
                        entry_date=today,
                        period=period,
                        status=JournalEntryStatus.POSTED,
                        is_manual=False,
                        source_type="benchmark.bulk_inv",
                        source_id=f"BINV-CHUNK-{existing_inv + start:06d}",
                        event="bulk_receipt_gl",
                        description="Benchmark bulk raw material capitalization",
                        currency="USD",
                        created_by=admin_user,
                        posted_by=admin_user,
                        posted_at=timezone.now(),
                    )
                    JournalLine.objects.bulk_create(
                        [
                            JournalLine(
                                entry=je,
                                line_number=1,
                                account=accounts_by_code[AccountCode.RAW_MATERIAL_INVENTORY],
                                debit=batch_val,
                                credit=Decimal("0.00"),
                                description="DR Raw Material Inventory",
                            ),
                            JournalLine(
                                entry=je,
                                line_number=2,
                                account=accounts_by_code[AccountCode.INVENTORY_ADJUSTMENT],
                                debit=Decimal("0.00"),
                                credit=batch_val,
                                description="CR Inventory Adjustment (Bench)",
                            ),
                        ]
                    )

        # 3. Bulk balanced JournalEntries (default 50,000 entries = 100,000 JournalLine rows).
        existing_je = JournalEntry.objects.filter(
            company_code="DEFAULT", source_type="benchmark.bulk_gl"
        ).count()
        je_needed = max(0, options["journal_entries"] - existing_je)
        if je_needed > 0:
            chunk = 2500
            now_ts = timezone.now()
            cash_acc = accounts_by_code[AccountCode.CASH]
            rev_acc = accounts_by_code[AccountCode.REVENUE]
            for start in range(0, je_needed, chunk):
                count = min(chunk, je_needed - start)
                with transaction.atomic():
                    entries = []
                    lines = []
                    for i in range(count):
                        seq = existing_je + start + i
                        eid = uuid.uuid4()
                        entries.append(
                            JournalEntry(
                                id=eid,
                                company_code="DEFAULT",
                                entry_number=f"JE-BEN-{seq:07d}",
                                entry_date=today,
                                period=period,
                                status=JournalEntryStatus.POSTED,
                                is_manual=False,
                                source_type="benchmark.bulk_gl",
                                source_id=f"BEN-{seq:07d}",
                                event="bench_posting",
                                description="Benchmark volume GL posting",
                                currency="USD",
                                created_by=admin_user,
                                posted_by=admin_user,
                                posted_at=now_ts,
                            )
                        )
                        lines.append(
                            JournalLine(
                                entry_id=eid,
                                line_number=1,
                                account=cash_acc,
                                debit=Decimal("10.00"),
                                credit=Decimal("0.00"),
                                description="DR Cash",
                            )
                        )
                        lines.append(
                            JournalLine(
                                entry_id=eid,
                                line_number=2,
                                account=rev_acc,
                                debit=Decimal("0.00"),
                                credit=Decimal("10.00"),
                                description="CR Revenue",
                            )
                        )
                    JournalEntry.objects.bulk_create(entries, batch_size=chunk)
                    JournalLine.objects.bulk_create(lines, batch_size=chunk * 2)

        # 4. Bulk historical SalesOrders (default 10,000 orders + lines).
        existing_so = SalesOrder.objects.filter(
            company_code="DEFAULT", order_number__startswith="SO-BEN-"
        ).count()
        so_needed = max(0, options["orders"] - existing_so)
        if so_needed > 0:
            chunk = 2500
            for start in range(0, so_needed, chunk):
                count = min(chunk, so_needed - start)
                with transaction.atomic():
                    orders = []
                    so_lines = []
                    for i in range(count):
                        seq = existing_so + start + i
                        oid = uuid.uuid4()
                        orders.append(
                            SalesOrder(
                                id=oid,
                                company_code="DEFAULT",
                                order_number=f"SO-BEN-{seq:07d}",
                                customer=customer,
                                warehouse=wh_bench,
                                status=SalesOrderStatus.DISPATCHED,
                                currency="USD",
                                subtotal_amount=Decimal("25.00"),
                                tax_amount=Decimal("0.00"),
                                total_amount=Decimal("25.00"),
                                notes="Benchmark volume order",
                                created_by=admin_user,
                            )
                        )
                        so_lines.append(
                            SalesOrderLine(
                                order_id=oid,
                                product=prod_bulk,
                                quantity=Decimal("1.0000"),
                                unit_price_snapshot=Decimal("25.00"),
                                currency="USD",
                                line_total=Decimal("25.00"),
                            )
                        )
                    SalesOrder.objects.bulk_create(orders, batch_size=chunk)
                    SalesOrderLine.objects.bulk_create(so_lines, batch_size=chunk)

        total_orders = SalesOrder.objects.filter(company_code="DEFAULT").count()
        total_inv_tx = InventoryTransaction.objects.filter(company_code="DEFAULT").count()
        total_jl = JournalLine.objects.filter(entry__company_code="DEFAULT").count()
        self.stdout.write(
            self.style.SUCCESS(
                f"Benchmark seed ready (users_created={created_users}, "
                f"sales_orders={total_orders}, inventory_txs={total_inv_tx}, "
                f"journal_lines={total_jl}, ledger_total={total_inv_tx + total_jl}, "
                f"wh_bench={wh_bench.id}, cust={customer.id}, contend_sku={prod_contend.id})."
            )
        )
