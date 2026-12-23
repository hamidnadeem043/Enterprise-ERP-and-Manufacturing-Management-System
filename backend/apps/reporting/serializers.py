"""OpenAPI serializers for role-scoped dashboard KPIs and global search."""
from rest_framework import serializers


class DashboardKpisSerializer(serializers.Serializer):
    """Role-filtered KPI block (unauthorized KPI fields return null)."""

    open_orders_count = serializers.IntegerField(allow_null=True)
    reserved_orders_count = serializers.IntegerField(allow_null=True)
    in_production_count = serializers.IntegerField(allow_null=True)
    below_reorder_count = serializers.IntegerField()
    below_reorder_summary = serializers.CharField()
    pending_approvals_count = serializers.IntegerField(allow_null=True)
    receivables_total = serializers.DecimalField(
        max_digits=14, decimal_places=2, allow_null=True
    )
    overdue_receivables_total = serializers.DecimalField(
        max_digits=14, decimal_places=2, allow_null=True
    )
    overdue_invoices_count = serializers.IntegerField(allow_null=True)


class DashboardPipelineSerializer(serializers.Serializer):
    """Order-to-cash pipeline bar counts (unauthorized segments are null)."""

    reserved = serializers.IntegerField(allow_null=True)
    in_production = serializers.IntegerField(allow_null=True)
    dispatched = serializers.IntegerField(allow_null=True)
    invoiced = serializers.IntegerField(allow_null=True)


class ValuationByTypeItemSerializer(serializers.Serializer):
    """Aggregated stock value grouped by product category."""

    product_type = serializers.CharField()
    total_value = serializers.DecimalField(max_digits=14, decimal_places=2)


class NeedsAttentionItemSerializer(serializers.Serializer):
    """Single actionable item in the Dashboard 'Needs attention' table."""

    document_number = serializers.CharField()
    entity_id = serializers.UUIDField()
    issue = serializers.CharField()
    status_label = serializers.CharField()
    severity = serializers.ChoiceField(choices=("info", "success", "warning", "danger"))
    route = serializers.CharField()


class DashboardSummarySerializer(serializers.Serializer):
    """Complete role-scoped Dashboard payload."""

    warehouse_label = serializers.CharField()
    kpis = DashboardKpisSerializer()
    pipeline = DashboardPipelineSerializer()
    valuation_by_type = ValuationByTypeItemSerializer(many=True)
    needs_attention = NeedsAttentionItemSerializer(many=True)


class GlobalSearchQuerySerializer(serializers.Serializer):
    """Query parameter validation for global search (min 2 chars)."""

    q = serializers.CharField(min_length=2, max_length=64, trim_whitespace=True)


class SearchMatchSerializer(serializers.Serializer):
    """Compact non-sensitive search hit safe across RBAC boundaries."""

    id = serializers.UUIDField()
    code = serializers.CharField()
    label = serializers.CharField()
    status = serializers.CharField()
    route = serializers.CharField()


class GlobalSearchResponseSerializer(serializers.Serializer):
    """Grouped search hits (max 10 per category, RBAC & object-permission scoped)."""

    query = serializers.CharField()
    products = SearchMatchSerializer(many=True)
    sales_orders = SearchMatchSerializer(many=True)
    requisitions = SearchMatchSerializer(many=True)
    purchase_orders = SearchMatchSerializer(many=True)
    work_orders = SearchMatchSerializer(many=True)
    invoices = SearchMatchSerializer(many=True)
