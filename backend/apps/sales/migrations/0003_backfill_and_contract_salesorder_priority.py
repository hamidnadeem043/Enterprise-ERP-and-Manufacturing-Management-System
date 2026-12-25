"""Contract phase: chunked backfill of SalesOrder.priority followed by NOT NULL and CHECK."""
from django.db import migrations, models, transaction
from django.db.models import Q


def backfill_priority_in_chunks(apps, schema_editor):
    SalesOrder = apps.get_model("sales", "SalesOrder")
    batch_size = 2500
    while True:
        pks = list(
            SalesOrder.objects.filter(priority__isnull=True).values_list("pk", flat=True)[:batch_size]
        )
        if not pks:
            break
        with transaction.atomic():
            SalesOrder.objects.filter(pk__in=pks, priority__isnull=True).update(priority="standard")


def noop_reverse(apps, schema_editor):
    """Rolling back contract -> expand leaves populated values valid under nullable column."""


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ("sales", "0002_expand_salesorder_priority"),
    ]

    operations = [
        migrations.RunPython(backfill_priority_in_chunks, reverse_code=noop_reverse),
        migrations.AlterField(
            model_name="salesorder",
            name="priority",
            field=models.CharField(
                choices=[("standard", "Standard"), ("expedited", "Expedited")],
                default="standard",
                max_length=16,
            ),
        ),
        migrations.AddConstraint(
            model_name="salesorder",
            constraint=models.CheckConstraint(
                condition=Q(priority__in=["standard", "expedited"]),
                name="sales_order_valid_priority",
            ),
        ),
    ]
