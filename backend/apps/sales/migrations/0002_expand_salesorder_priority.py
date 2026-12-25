"""Expand phase: add nullable SalesOrder.priority without rewriting or locking rows."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("sales", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="salesorder",
            name="priority",
            field=models.CharField(
                blank=True,
                choices=[("standard", "Standard"), ("expedited", "Expedited")],
                max_length=16,
                null=True,
            ),
        ),
    ]
