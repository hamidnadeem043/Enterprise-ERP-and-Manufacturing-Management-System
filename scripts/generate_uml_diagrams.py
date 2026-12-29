#!/usr/bin/env python3
"""Generate publication-grade UML SVG diagrams under docs/diagrams/ matching docs/architecture.md."""

from __future__ import annotations

import html
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "docs" / "diagrams"

FONT_SANS = "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
FONT_MONO = "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace"

NAVY = "#0F1B2D"
BLUE = "#1D4E89"
BLUE_TINT = "#E8F0FA"
TEAL = "#0F8B8D"
TEAL_TINT = "#E6F5F5"
TEXT = "#1B2430"
MUTED = "#5B6676"
BORDER = "#CBD5E1"
BG = "#FFFFFF"
PANEL = "#F8FAFC"
AMBER_BG = "#FEF3C7"
AMBER_BD = "#D97706"
RED_BG = "#FDECEA"
RED_BD = "#B42318"
GREEN_BG = "#E6F4EC"
GREEN_BD = "#1E7F4F"


def esc(s: str) -> str:
    return html.escape(s, quote=True)


def svg_header(width: int, height: int, title: str, subtitle: str) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{esc(title)}">',
        "<defs>",
        '  <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">',
        f'    <path d="M 0 1 L 10 5 L 0 9 z" fill="{BLUE}"/>',
        "  </marker>",
        '  <marker id="arrow-muted" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">',
        f'    <path d="M 0 1 L 10 5 L 0 9 z" fill="{MUTED}"/>',
        "  </marker>",
        '  <marker id="arrow-teal" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">',
        f'    <path d="M 0 1 L 10 5 L 0 9 z" fill="{TEAL}"/>',
        "  </marker>",
        '  <marker id="arrow-red" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">',
        f'    <path d="M 0 1 L 10 5 L 0 9 z" fill="{RED_BD}"/>',
        "  </marker>",
        '  <marker id="diamond-comp" viewBox="0 0 14 10" refX="1" refY="5" markerWidth="11" markerHeight="8" orient="auto">',
        f'    <path d="M 1 5 L 7 1 L 13 5 L 7 9 z" fill="{NAVY}" stroke="{NAVY}"/>',
        "  </marker>",
        "</defs>",
        f'<rect width="{width}" height="{height}" fill="{BG}"/>',
        f'<rect x="0" y="0" width="{width}" height="64" fill="{NAVY}"/>',
        f'<text x="28" y="29" fill="#FFFFFF" font-family="{FONT_SANS}" font-size="18" font-weight="600">{esc(title)}</text>',
        f'<text x="28" y="49" fill="#C9D3E3" font-family="{FONT_SANS}" font-size="12">{esc(subtitle)}</text>',
    ]


def draw_class_box(
    parts: list[str],
    x: int,
    y: int,
    w: int,
    title: str,
    stereotype: str,
    attrs: list[str],
    methods: list[str],
    header_bg: str = BLUE,
) -> tuple[int, int]:
    line_h = 16
    head_h = 40
    attr_h = max(24, len(attrs) * line_h + 12)
    meth_h = max(22, len(methods) * line_h + 10)
    total_h = head_h + attr_h + meth_h

    parts.append(
        f'<rect x="{x}" y="{y}" width="{w}" height="{total_h}" rx="6" fill="{BG}" stroke="{NAVY}" stroke-width="1.4"/>'
    )
    parts.append(
        f'<path d="M {x} {y+6} Q {x} {y} {x+6} {y} L {x+w-6} {y} Q {x+w} {y} {x+w} {y+6} L {x+w} {y+head_h} L {x} {y+head_h} z" fill="{header_bg}"/>'
    )
    parts.append(
        f'<text x="{x + w//2}" y="{y+15}" text-anchor="middle" fill="#DBEAFE" font-family="{FONT_MONO}" font-size="10">&lt;&lt;{esc(stereotype)}&gt;&gt;</text>'
    )
    parts.append(
        f'<text x="{x + w//2}" y="{y+32}" text-anchor="middle" fill="#FFFFFF" font-family="{FONT_SANS}" font-size="13" font-weight="600">{esc(title)}</text>'
    )

    cy = y + head_h + 16
    for a in attrs:
        parts.append(f'<text x="{x+10}" y="{cy}" fill="{TEXT}" font-family="{FONT_MONO}" font-size="10.5">{esc(a)}</text>')
        cy += line_h

    sep_y = y + head_h + attr_h
    parts.append(f'<line x1="{x}" y1="{sep_y}" x2="{x+w}" y2="{sep_y}" stroke="{BORDER}" stroke-width="1.2"/>')
    cy = sep_y + 15
    for m in methods:
        parts.append(f'<text x="{x+10}" y="{cy}" fill="{TEAL}" font-family="{FONT_MONO}" font-size="10.5">{esc(m)}</text>')
        cy += line_h
    return w, total_h


def build_class_diagram() -> str:
    w, h = 1520, 920
    parts = svg_header(
        w,
        h,
        "UML Class Diagram — Enterprise ERP Key Domain Model",
        "PostgreSQL 16 enforced constraints: append-only InventoryTransaction & AuditLog, SoD CHECK constraints, Deferred DR=CR Journal balance",
    )

    # Row 1: Identity, Sales, Inventory Summary
    draw_class_box(
        parts, 25, 95, 240, "User", "accounts",
        ["+ id: UUID (PK)", "+ username: str (unique)", "+ role: UserRole (7 roles)", "+ company_code: str", "+ is_active: bool"],
        ["+ deactivate()", "+ reset_lockout()"],
        header_bg=NAVY,
    )
    draw_class_box(
        parts, 370, 95, 265, "SalesOrder", "sales",
        ["+ id: UUID (PK)", "+ order_number: str (unique)", "+ status: DRAFT|RESERVED|DISPATCHED", "+ priority: standard|expedited", "+ subtotal / total: Decimal(14,2)", "+ created_by: FK(User)"],
        ["+ reserve_stock()", "+ dispatch_order()", "+ cancel_order()"],
    )
    draw_class_box(
        parts, 735, 95, 265, "SalesOrderLine", "sales",
        ["+ id: UUID (PK)", "+ order: FK(SalesOrder)", "+ product: FK(Product)", "+ quantity: Decimal(14,4)", "+ unit_price_snapshot: Decimal", "+ currency: char(3)"],
        ["+ line_total(): Decimal"],
    )
    draw_class_box(
        parts, 1110, 95, 260, "Product", "inventory",
        ["+ id: UUID (PK)", "+ sku: str (unique/co)", "+ product_type: RAW|FINISHED", "+ unit_cost: Decimal(14,4)", "+ unit_price: Decimal(14,2)", "+ reorder_level: Decimal"],
        ["+ is_below_reorder()"],
        header_bg=TEAL,
    )

    # Row 2: Inventory Ledger, Procurement, Manufacturing
    draw_class_box(
        parts, 25, 365, 255, "PurchaseRequisition", "procurement",
        ["+ id: UUID (PK)", "+ req_number: str", "+ status: DRAFT|SUBMITTED|APPROVED", "+ requested_by: FK(User)", "+ reviewed_by: FK(User) [SoD]", "+ CHECK (requester != reviewer)"],
        ["+ submit()", "+ approve()  [SoD guard]", "+ convert_to_po()"],
    )
    draw_class_box(
        parts, 370, 365, 265, "PurchaseOrder & GoodsReceipt", "procurement",
        ["+ po_number: str (unique)", "+ status: DRAFT|ISSUED|PARTIAL|RCVD", "+ quantity_received: Decimal", "+ receipt_number / idempotency_key"],
        ["+ issue_po()", "+ receive_goods()  [FOR UPDATE]"],
    )
    draw_class_box(
        parts, 735, 365, 275, "StockBalance & InventoryTx", "inventory",
        ["+ (product, warehouse) UNIQUE", "+ qty_on_hand / qty_reserved >= 0", "+ average_unit_cost: Decimal(14,4)", "+ inventory_value: Decimal(14,2)", "+ tx: APPEND-ONLY TRIGGER"],
        ["+ reserve_batch()  [ordered lock]", "+ record_receipt() [moving avg]", "+ issue_reserved()"],
        header_bg=TEAL,
    )
    draw_class_box(
        parts, 1110, 365, 315, "BillOfMaterials & WorkOrder", "manufacturing",
        ["+ bom_version: int (1 active/SKU)", "+ status: PLANNED|RELEASED|DONE", "+ planned_qty / produced_qty", "+ actual_unit_cost: Decimal(14,4)"],
        ["+ validate_no_cycle()  [DFS]", "+ explode_requirements()", "+ release_and_reserve()", "+ record_production()"],
    )

    # Row 3: Finance & Audit
    draw_class_box(
        parts, 175, 645, 280, "Invoice & CustomerPayment", "finance",
        ["+ invoice_number: str (counter lock)", "+ sales_order: OneToOne (unique)", "+ total_amount / amount_paid", "+ CHECK (0 <= paid <= total)"],
        ["+ create_from_order()", "+ void_by_reversal()", "+ record_payment() [FOR UPDATE]"],
        header_bg=NAVY,
    )
    draw_class_box(
        parts, 565, 645, 345, "JournalEntry & JournalLine", "finance",
        ["+ entry_number: str (unique/co)", "+ status: DRAFT|SUBMITTED|POSTED", "+ source_type / source_id / event", "+ period: FK(AccountingPeriod)", "+ debit / credit: Decimal(14,2)", "+ DEFERRED SUM(DR)=SUM(CR)"],
        ["+ post_automatic_journal()", "+ submit_manual() / post_manual()", "+ reverse_entry()"],
        header_bg=NAVY,
    )
    draw_class_box(
        parts, 1020, 645, 340, "AuditLog", "audit",
        ["+ id: BigSerial (PK)", "+ action: str (domain.verb)", "+ target_type / target_id", "+ actor_id: FK(User)", "+ trace_id: UUID", "+ before_values / after_values: JSONB", "+ TRIGGER: IMMUTABLE"],
        ["+ record_audit_event()"],
        header_bg=MUTED,
    )

    # Relationships (with generous spacing so labels never overlap class boxes)
    lines = [
        ("M 265 160 L 370 160", BLUE, "1", "0..*", "places/owns", 317, 150),
        ("M 635 160 L 735 160", BLUE, "1", "1..*", "lines", 685, 150),
        ("M 1000 160 L 1110 160", TEAL, "0..*", "1", "sku", 1055, 150),
        ("M 1180 270 L 1180 318 L 875 318 L 875 365", TEAL, "1", "0..*", "tracked_in", 1025, 309),
        ("M 1265 270 L 1265 365", BLUE, "1", "0..*", "built_from", 1320, 320),
        ("M 145 365 L 145 278", BLUE, "0..*", "2", "req/rev [SoD]", 198, 328),
        ("M 280 440 L 370 440", BLUE, "1", "0..1", "converts", 325, 430),
        ("M 635 440 L 735 440", TEAL, "1..*", "1", "receipt", 685, 430),
        ("M 1110 440 L 1010 440", TEAL, "0..*", "1..*", "reserves", 1060, 430),
        ("M 490 295 L 490 330 L 315 330 L 315 645", NAVY, "1", "0..1", "billed_by", 362, 620),
        ("M 455 735 L 565 735", NAVY, "1", "1..*", "posts GL", 510, 725),
        ("M 870 555 L 870 645", NAVY, "1", "1", "COGS/GRNI", 918, 608),
        ("M 910 735 L 1020 735", MUTED, "1..*", "1..*", "audit", 965, 725),
    ]
    for path_d, col, m1, m2, lbl, lx, ly in lines:
        parts.append(
            f'<path d="{path_d}" fill="none" stroke="{col}" stroke-width="1.5" marker-end="url(#arrow)"/>'
        )
        parts.append(f'<text x="{lx}" y="{ly}" text-anchor="middle" fill="{col}" font-family="{FONT_MONO}" font-size="10">{esc(lbl)} ({m1}:{m2})</text>')

    parts.append("</svg>")
    return "\n".join(parts)


def draw_lifelines(
    parts: list[str],
    actors: list[tuple[int, str, str]],
    y_top: int,
    y_bot: int,
) -> None:
    for cx, name, role in actors:
        parts.append(
            f'<rect x="{cx-78}" y="{y_top}" width="156" height="44" rx="6" fill="{BLUE_TINT}" stroke="{BLUE}" stroke-width="1.4"/>'
        )
        parts.append(f'<text x="{cx}" y="{y_top+19}" text-anchor="middle" fill="{NAVY}" font-family="{FONT_SANS}" font-size="12" font-weight="600">{esc(name)}</text>')
        parts.append(f'<text x="{cx}" y="{y_top+35}" text-anchor="middle" fill="{MUTED}" font-family="{FONT_MONO}" font-size="10">{esc(role)}</text>')
        parts.append(
            f'<line x1="{cx}" y1="{y_top+44}" x2="{cx}" y2="{y_bot}" stroke="{BORDER}" stroke-width="1.5" stroke-dasharray="5,5"/>'
        )


def seq_msg(parts: list[str], x1: int, x2: int, y: int, label: str, dashed: bool = False, color: str = BLUE) -> None:
    dash = ' stroke-dasharray="5,4"' if dashed else ""
    marker = "url(#arrow-muted)" if dashed else "url(#arrow)"
    if color == TEAL:
        marker = "url(#arrow-teal)"
    elif color == RED_BD:
        marker = "url(#arrow-red)"
    parts.append(f'<line x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" stroke="{color}" stroke-width="1.6"{dash} marker-end="{marker}"/>')
    mid = (x1 + x2) // 2
    parts.append(f'<rect x="{mid - len(label)*3.1 - 6}" y="{y-17}" width="{len(label)*6.2 + 12}" height="15" rx="3" fill="{BG}"/>')
    parts.append(f'<text x="{mid}" y="{y-6}" text-anchor="middle" fill="{TEXT if color != RED_BD else RED_BD}" font-family="{FONT_MONO}" font-size="10.5">{esc(label)}</text>')


def build_seq_order_diagram() -> str:
    w, h = 1320, 740
    parts = svg_header(
        w,
        h,
        "UML Sequence Diagram — Sales Order Creation with Idempotency & Deterministic Locking",
        "Enforces Idempotency-Key deduplication + canonical sorted (product_id, warehouse_id) SELECT FOR UPDATE inside transaction.atomic()",
    )
    actors = [
        (110, "Client / React", "REST POST + JWT"),
        (335, "SalesView", "DRF + RBAC"),
        (580, "sales.services", "create_sales_order()"),
        (845, "inventory.services", "reserve_stock_batch()"),
        (1140, "PostgreSQL 16", "ACID + Triggers"),
    ]
    draw_lifelines(parts, actors, 85, 705)

    # Atomic transaction frame
    parts.append(f'<rect x="495" y="150" width="735" height="530" rx="6" fill="none" stroke="{TEAL}" stroke-width="1.5" stroke-dasharray="6,4"/>')
    parts.append(f'<rect x="495" y="150" width="215" height="22" rx="4" fill="{TEAL_TINT}" stroke="{TEAL}"/>')
    parts.append(f'<text x="602" y="165" text-anchor="middle" fill="{NAVY}" font-family="{FONT_MONO}" font-size="10.5" font-weight="600">transaction.atomic() BEGIN</text>')

    seq_msg(parts, 110, 335, 195, "POST /api/v1/sales/orders/ (Idempotency-Key)")
    seq_msg(parts, 335, 580, 225, "validate serializer + RBAC + scope")
    seq_msg(parts, 580, 1140, 260, "INSERT sales_idempotencyrecord ON CONFLICT DO NOTHING")

    # Alt block for Idempotency
    parts.append(f'<rect x="520" y="278" width="690" height="108" rx="4" fill="{PANEL}" stroke="{BORDER}"/>')
    parts.append(f'<text x="532" y="294" fill="{NAVY}" font-family="{FONT_MONO}" font-size="10.5" font-weight="600">alt [Key already exists]</text>')
    seq_msg(parts, 1140, 580, 315, "SELECT * FROM sales_idempotencyrecord FOR UPDATE", dashed=True, color=MUTED)
    seq_msg(parts, 580, 110, 343, "same request_hash -> 201 Replay cached response", dashed=True, color=TEAL)
    seq_msg(parts, 580, 110, 372, "different request_hash -> 409 IdempotencyConflictError", dashed=True, color=RED_BD)

    # Sorted locking loop
    parts.append(f'<rect x="520" y="402" width="690" height="260" rx="4" fill="{BLUE_TINT}" fill-opacity="0.35" stroke="{BLUE}"/>')
    parts.append(f'<text x="532" y="419" fill="{NAVY}" font-family="{FONT_MONO}" font-size="10.5" font-weight="600">else [New request — canonical deadlock-free reservation]</text>')
    seq_msg(parts, 580, 845, 448, "Sort lines by (product_id, warehouse_id) ASC", color=TEAL)
    seq_msg(parts, 845, 1140, 480, "FOR UPDATE (product_id, warehouse_id) ASC")
    seq_msg(parts, 845, 1140, 512, "UPDATE qty_reserved += qty  [CHECK available >= 0]")
    seq_msg(parts, 845, 1140, 544, "INSERT inventory_inventorytransaction (RESERVATION, append-only)")
    seq_msg(parts, 580, 1140, 578, "INSERT SalesOrder(RESERVED) + SalesOrderLines + AuditLog")
    seq_msg(parts, 580, 1140, 610, "UPDATE idempotencyrecord (status=201, payload) + COMMIT")
    seq_msg(parts, 580, 110, 644, "201 Created (X-Trace-Id + Order + Reserved Stock)", dashed=True, color=TEAL)

    parts.append("</svg>")
    return "\n".join(parts)


def build_seq_receipt_gl_diagram() -> str:
    w, h = 1360, 740
    parts = svg_header(
        w,
        h,
        "UML Sequence Diagram — Goods Receipt with Moving-Average Cost & Double-Entry GL Posting",
        "One transaction.atomic() guarantees PO state, InventoryTransaction cost ledger, StockBalance moving avg, and GRNI/Raw Inventory GL stay exact",
    )
    actors = [
        (100, "Warehouse User", "POST + Idemp-Key"),
        (320, "procurement.svc", "receive_purchase_order()"),
        (560, "PO & Receipt", "Select For Update"),
        (800, "inventory.svc", "record_receipt()"),
        (1035, "finance.svc", "post_goods_receipt_gl()"),
        (1245, "PostgreSQL 16", "Triggers + DEFERRED"),
    ]
    draw_lifelines(parts, actors, 85, 705)

    parts.append(f'<rect x="235" y="150" width="1085" height="530" rx="6" fill="none" stroke="{TEAL}" stroke-width="1.5" stroke-dasharray="6,4"/>')
    parts.append(f'<rect x="235" y="150" width="215" height="22" rx="4" fill="{TEAL_TINT}" stroke="{TEAL}"/>')
    parts.append(f'<text x="342" y="165" text-anchor="middle" fill="{NAVY}" font-family="{FONT_MONO}" font-size="10.5" font-weight="600">transaction.atomic() BEGIN</text>')

    seq_msg(parts, 100, 320, 198, "POST /purchase-orders/{id}/receive/ (receipt_no, Idemp-Key)")
    seq_msg(parts, 320, 560, 234, "LOCK PO & PO Lines (SELECT ... FOR UPDATE)")
    seq_msg(parts, 560, 320, 270, "Check duplicate receipt / qty_received + qty <= qty_ordered", dashed=True, color=MUTED)
    seq_msg(parts, 320, 100, 302, "if over-receipt -> Rollback + 409 OverReceiptError", dashed=True, color=RED_BD)

    seq_msg(parts, 320, 800, 342, "record_stock_receipt(qty, po_line.unit_cost_snapshot)", color=TEAL)
    seq_msg(parts, 800, 1245, 376, "LOCK StockBalance -> compute total_cost & new avg_unit_cost")
    seq_msg(parts, 800, 1245, 410, "INSERT InventoryTransaction(RECEIPT, total_cost) [append-only]")
    seq_msg(parts, 800, 1245, 442, "UPDATE StockBalance(qty_on_hand, inventory_value, avg_cost)")

    seq_msg(parts, 320, 1035, 482, "post_goods_receipt_journal(tx.total_cost, receipt_id)")
    seq_msg(parts, 1035, 1245, 516, "Verify Open AccountingPeriod + Idempotency (source_type, id, event)")
    seq_msg(parts, 1035, 1245, 550, "INSERT JournalEntry(POSTED) + Lines: DR 1200 Raw Inv / CR 2100 GRNI")
    seq_msg(parts, 320, 1245, 584, "UPDATE PO status (PARTIALLY_RECEIVED | RECEIVED) + AuditLog")
    seq_msg(parts, 1245, 1245, 618, "DEFERRABLE TRIGGER: SUM(debit) == SUM(credit) & >=2 lines -> COMMIT", color=TEAL)
    seq_msg(parts, 320, 100, 652, "201 Created (Receipt + Updated PO + Balanced GL Entry)", dashed=True, color=TEAL)

    parts.append("</svg>")
    return "\n".join(parts)


def draw_act_node(parts: list[str], x: int, y: int, w: int, h: int, title: str, sub: str = "", fill: str = BG, stroke: str = BLUE) -> None:
    parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>')
    if sub:
        parts.append(f'<text x="{x+w//2}" y="{y+20}" text-anchor="middle" fill="{NAVY}" font-family="{FONT_SANS}" font-size="12.5" font-weight="600">{esc(title)}</text>')
        parts.append(f'<text x="{x+w//2}" y="{y+37}" text-anchor="middle" fill="{MUTED}" font-family="{FONT_MONO}" font-size="10">{esc(sub)}</text>')
    else:
        parts.append(f'<text x="{x+w//2}" y="{y+h//2+4}" text-anchor="middle" fill="{NAVY}" font-family="{FONT_SANS}" font-size="12.5" font-weight="600">{esc(title)}</text>')


def build_activity_diagram() -> str:
    w, h = 1280, 700
    parts = svg_header(
        w,
        h,
        "UML Activity Diagram — Requisition Approval & Purchase Order Conversion",
        "Swimlanes by RBAC role showing Separation of Duties guard (requester != approver) in service layer and DB CHECK constraint",
    )
    # 3 Swimlanes
    lanes = [
        (40, 390, "Swimlane 1: Requester (Procurement / Production)"),
        (430, 420, "Swimlane 2: Reviewer (Manager / Different Admin)"),
        (850, 390, "Swimlane 3: Procurement Buyer (PO Lifecycle)"),
    ]
    for lx, lw, title in lanes:
        parts.append(f'<rect x="{lx}" y="84" width="{lw}" height="580" fill="{PANEL if lx==430 else BG}" stroke="{BORDER}" stroke-width="1.2"/>')
        parts.append(f'<rect x="{lx}" y="84" width="{lw}" height="32" fill="{BLUE_TINT}" stroke="{BORDER}" stroke-width="1.2"/>')
        parts.append(f'<text x="{lx+lw//2}" y="105" text-anchor="middle" fill="{NAVY}" font-family="{FONT_SANS}" font-size="12.5" font-weight="600">{esc(title)}</text>')

    # Start circle
    parts.append(f'<circle cx="235" cy="148" r="11" fill="{NAVY}"/>')
    parts.append(f'<line x1="235" y1="159" x2="235" y2="188" stroke="{BLUE}" stroke-width="1.6" marker-end="url(#arrow)"/>')

    draw_act_node(parts, 115, 190, 240, 50, "Create Requisition (DRAFT)", "manual or propose_requisition_for_shortage()")
    parts.append(f'<line x1="235" y1="240" x2="235" y2="275" stroke="{BLUE}" stroke-width="1.6" marker-end="url(#arrow)"/>')
    draw_act_node(parts, 115, 277, 240, 48, "Submit Requisition", "status -> SUBMITTED + AuditLog")
    # To Reviewer decision diamond
    parts.append(f'<path d="M 355 301 L 540 301" fill="none" stroke="{BLUE}" stroke-width="1.6" marker-end="url(#arrow)"/>')

    # Diamond SoD check
    cx, cy = 640, 301
    parts.append(f'<polygon points="{cx},{cy-42} {cx+96},{cy} {cx},{cy+42} {cx-96},{cy}" fill="{AMBER_BG}" stroke="{AMBER_BD}" stroke-width="1.8"/>')
    parts.append(f'<text x="{cx}" y="{cy-4}" text-anchor="middle" fill="{NAVY}" font-family="{FONT_SANS}" font-size="11.5" font-weight="600">reviewer != requester?</text>')
    parts.append(f'<text x="{cx}" y="{cy+12}" text-anchor="middle" fill="{MUTED}" font-family="{FONT_MONO}" font-size="9.5">SoD + SELECT FOR UPDATE</text>')

    # Same user blocked
    parts.append(f'<path d="M 640 259 L 640 205" fill="none" stroke="{RED_BD}" stroke-width="1.6" marker-end="url(#arrow-red)"/>')
    parts.append(f'<text x="650" y="232" fill="{RED_BD}" font-family="{FONT_MONO}" font-size="10">[No]</text>')
    draw_act_node(parts, 520, 152, 240, 50, "403 / ValidationError", "SelfApprovalForbiddenError", fill=RED_BG, stroke=RED_BD)

    # Approve / Reject split
    parts.append(f'<path d="M 640 343 L 640 398" fill="none" stroke="{BLUE}" stroke-width="1.6" marker-end="url(#arrow)"/>')
    parts.append(f'<text x="650" y="375" fill="{TEAL}" font-family="{FONT_MONO}" font-size="10">[Yes: Lock Row]</text>')

    # Review Decision Diamond
    cx2, cy2 = 640, 440
    parts.append(f'<polygon points="{cx2},{cy2-38} {cx2+85},{cy2} {cx2},{cy2+38} {cx2-85},{cy2}" fill="{BG}" stroke="{BLUE}" stroke-width="1.6"/>')
    parts.append(f'<text x="{cx2}" y="{cy2+4}" text-anchor="middle" fill="{NAVY}" font-family="{FONT_SANS}" font-size="11.5" font-weight="600">Approve or Reject?</text>')

    # Reject path
    parts.append(f'<path d="M 640 478 L 640 538" fill="none" stroke="{RED_BD}" stroke-width="1.6" marker-end="url(#arrow-red)"/>')
    parts.append(f'<text x="650" y="510" fill="{RED_BD}" font-family="{FONT_MONO}" font-size="10">[Reject]</text>')
    draw_act_node(parts, 525, 540, 230, 48, "status -> REJECTED", "Terminal state + AuditLog", fill=RED_BG, stroke=RED_BD)
    # Stop circle for rejected
    parts.append(f'<line x1="640" y1="588" x2="640" y2="622" stroke="{MUTED}" stroke-width="1.4"/>')
    parts.append(f'<circle cx="640" cy="634" r="12" fill="none" stroke="{NAVY}" stroke-width="2"/><circle cx="640" cy="634" r="7" fill="{NAVY}"/>')

    # Approve -> Swimlane 3
    parts.append(f'<path d="M 725 440 L 920 440 L 920 242" fill="none" stroke="{TEAL}" stroke-width="1.6" marker-end="url(#arrow-teal)"/>')
    parts.append(f'<text x="790" y="432" fill="{TEAL}" font-family="{FONT_MONO}" font-size="10">[Approve -> APPROVED]</text>')

    draw_act_node(parts, 905, 190, 280, 50, "Convert to PurchaseOrder", "status -> CONVERTED, PO -> DRAFT", fill=GREEN_BG, stroke=GREEN_BD)
    parts.append(f'<line x1="1045" y1="240" x2="1045" y2="288" stroke="{BLUE}" stroke-width="1.6" marker-end="url(#arrow)"/>')
    draw_act_node(parts, 905, 290, 280, 50, "Issue Purchase Order", "PO status -> ISSUED + price snapshot")
    parts.append(f'<line x1="1045" y1="340" x2="1045" y2="390" stroke="{BLUE}" stroke-width="1.6" marker-end="url(#arrow)"/>')
    draw_act_node(parts, 905, 392, 280, 54, "Record Goods Receipts", "PARTIALLY_RECEIVED -> RECEIVED + GL", fill=TEAL_TINT, stroke=TEAL)
    parts.append(f'<line x1="1045" y1="446" x2="1045" y2="510" stroke="{NAVY}" stroke-width="1.6" marker-end="url(#arrow)"/>')
    parts.append(f'<circle cx="1045" cy="524" r="13" fill="none" stroke="{NAVY}" stroke-width="2"/><circle cx="1045" cy="524" r="8" fill="{NAVY}"/>')

    parts.append("</svg>")
    return "\n".join(parts)


def draw_node(parts: list[str], x: int, y: int, w: int, h: int, title: str, lines: list[str], bg: str = BG, bd: str = BLUE) -> None:
    # 3D UML Deployment Node look
    parts.append(f'<polygon points="{x},{y} {x+10},{y-10} {x+w+10},{y-10} {x+w},{y}" fill="{BLUE_TINT}" stroke="{bd}" stroke-width="1.2"/>')
    parts.append(f'<polygon points="{x+w},{y} {x+w+10},{y-10} {x+w+10},{y+h-10} {x+w},{y+h}" fill="{BORDER}" stroke="{bd}" stroke-width="1.2"/>')
    parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{bg}" stroke="{bd}" stroke-width="1.5"/>')
    parts.append(f'<text x="{x+w//2}" y="{y+22}" text-anchor="middle" fill="{NAVY}" font-family="{FONT_SANS}" font-size="13" font-weight="600">{esc(title)}</text>')
    cy = y + 40
    for ln in lines:
        parts.append(f'<text x="{x+14}" y="{cy}" fill="{TEXT}" font-family="{FONT_MONO}" font-size="10.5">{esc(ln)}</text>')
        cy += 16


def build_deployment_diagram() -> str:
    w, h = 1360, 760
    parts = svg_header(
        w,
        h,
        "UML Deployment Diagram — Docker Compose Stack with Replicas, TLS & Internal DB Network",
        "Non-root containers, TLS 1.2/1.3 termination (prod-tls), dual Gunicorn replicas behind Nginx failover, internal-only PostgreSQL 16 SPOF boundary",
    )
    # Client node
    draw_node(parts, 40, 260, 210, 115, "<<device>> Browser", ["HTTPS :8443 (prod-tls)", "HTTP :8080 (local dev)", "In-Memory JWT Access", "HttpOnly Refresh Cookie"], bg=PANEL)

    # Docker host outer boundary
    parts.append(f'<rect x="295" y="95" width="1025" height="630" rx="8" fill="{PANEL}" stroke="{NAVY}" stroke-width="1.6"/>')
    parts.append(f'<text x="315" y="120" fill="{NAVY}" font-family="{FONT_SANS}" font-size="13" font-weight="600">&lt;&lt;executionEnvironment&gt;&gt; Docker Compose Bridge Network (erp_internal — Non-Public DB)</text>')

    # TLS proxy
    draw_node(parts, 325, 250, 225, 130, "<<container>> tls-proxy", ["nginx:1.27.3-alpine", "Port 127.0.0.1:8443", "TLS 1.2/1.3 + HSTS", "Runtime self-signed certs", "(infra/tls/certs/ gitignored)"], bg=AMBER_BG, bd=AMBER_BD)

    # Frontend / LB
    draw_node(parts, 600, 250, 240, 135, "<<container>> frontend", ["nginx-unprivileged :8080", "React 18 SPA static dist/", "upstream erp_backend {", "  backend:8000", "  backend-replica:8000 }"], bg=BG, bd=BLUE)

    # Two backend replicas
    draw_node(parts, 900, 155, 255, 120, "<<container>> backend", ["python:3.12.8-slim (non-root)", "Gunicorn (6 sync workers)", "Django 5.2 + SimpleJWT", "CONN_MAX_AGE=60 + /health"], bg=BLUE_TINT, bd=BLUE)
    draw_node(parts, 900, 330, 255, 120, "<<container>> backend-replica", ["python:3.12.8-slim (non-root)", "Gunicorn (6 sync workers)", "Health-based failover", "zero-downtime rolling"], bg=BLUE_TINT, bd=BLUE)

    # PostgreSQL
    draw_node(parts, 900, 520, 295, 155, "<<database>> db (SPOF)", ["postgres:16.6-alpine", "NO host port exposed!", "Vol: postgres_data", "Least-priv user: erp_app", "Immutability & GL triggers", "Encrypted pg_dump backups"], bg=GREEN_BG, bd=GREEN_BD)

    # Monitoring
    draw_node(parts, 345, 515, 230, 125, "<<container>> prometheus", ["prom/prometheus:v3.0.1", "Port 127.0.0.1:9090", "Scrapes /metrics (Bearer)", "7 SLO Alert Rules"], bg=TEAL_TINT, bd=TEAL)
    draw_node(parts, 615, 515, 225, 125, "<<container>> grafana", ["grafana-oss:11.4.0", "Port 127.0.0.1:3000", "Provisioned Datasource", "6-panel ERP Dashboard"], bg=TEAL_TINT, bd=TEAL)

    # Connections
    edges = [
        ("M 250 315 L 325 315", BLUE, "HTTPS"),
        ("M 550 315 L 600 315", BLUE, "HTTP"),
        ("M 840 295 L 900 215", BLUE, "/api"),
        ("M 840 335 L 900 390", BLUE, "failover"),
        ("M 1025 275 L 1025 320 L 1045 320 L 1045 520", GREEN_BD, "SQL"),
        ("M 1025 450 L 1025 520", GREEN_BD, "SQL"),
        ("M 460 515 L 460 465 L 885 465 L 885 250 L 900 250", TEAL, "/metrics"),
        ("M 575 580 L 615 580", TEAL, "PromQL"),
    ]
    for d, col, lbl in edges:
        parts.append(f'<path d="{d}" fill="none" stroke="{col}" stroke-width="1.6" marker-end="url(#arrow)"/>')
        # Add concise midpoint annotation if horizontal/diagonal
    parts.append(f'<text x="287" y="305" text-anchor="middle" fill="{BLUE}" font-family="{FONT_MONO}" font-size="10">:8443</text>')
    parts.append(f'<text x="575" y="305" text-anchor="middle" fill="{BLUE}" font-family="{FONT_MONO}" font-size="10">proxy</text>')
    parts.append(f'<text x="1065" y="492" fill="{GREEN_BD}" font-family="{FONT_MONO}" font-size="10">5432/TCP</text>')
    parts.append(f'<text x="595" y="570" text-anchor="middle" fill="{TEAL}" font-family="{FONT_MONO}" font-size="10">PromQL</text>')

    parts.append("</svg>")
    return "\n".join(parts)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    diagrams = {
        "uml-class-domain.svg": build_class_diagram(),
        "uml-seq-order-idempotency.svg": build_seq_order_diagram(),
        "uml-seq-receipt-gl.svg": build_seq_receipt_gl_diagram(),
        "uml-activity-req-po.svg": build_activity_diagram(),
        "uml-deploy-docker-ha-tls.svg": build_deployment_diagram(),
    }
    for name, svg in diagrams.items():
        path = OUT_DIR / name
        path.write_text(svg, encoding="utf-8")
        print(f"Wrote {path} ({len(svg)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
