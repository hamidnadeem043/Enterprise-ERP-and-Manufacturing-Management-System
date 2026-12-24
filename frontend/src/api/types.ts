import type { components } from "./schema";

export type Schema<K extends keyof components["schemas"]> = components["schemas"][K];

export type Paginated<T> = {
  count: number;
  next?: string | null;
  previous?: string | null;
  results: T[];
};

export type DashboardSummary = Schema<"DashboardSummary">;
export type NeedsAttentionItem = Schema<"NeedsAttentionItem">;
export type GlobalSearchResponse = Schema<"GlobalSearchResponse">;
export type SearchMatch = Schema<"SearchMatch">;
export type EntityTimelineResponse = Schema<"EntityTimelineResponse">;
export type EntityTimelineEntry = Schema<"EntityTimelineEntry">;

export type UserPublic = Schema<"UserPublic">;
export type AuditLog = Schema<"AuditLog">;

export type Customer = Schema<"Customer">;
export type SalesOrder = Schema<"SalesOrder">;
export type SalesOrderLifecycle = Schema<"SalesOrderLifecycle">;

export type Warehouse = Schema<"Warehouse">;
export type Product = Schema<"Product">;
export type StockBalance = Schema<"StockBalance">;
export type InventoryTransaction = Schema<"InventoryTransaction">;

export type Supplier = Schema<"Supplier">;
export type PurchaseRequisition = Schema<"PurchaseRequisition">;
export type PurchaseOrder = Schema<"PurchaseOrder">;
export type GoodsReceipt = Schema<"GoodsReceipt">;

export type BillOfMaterials = Schema<"BillOfMaterials">;
export type WorkOrder = Schema<"WorkOrder">;
export type ProductionRecord = Schema<"ProductionRecord">;

export type Account = Schema<"Account">;
export type AccountingPeriod = Schema<"AccountingPeriod">;
export type Invoice = Schema<"Invoice">;
export type CustomerPayment = Schema<"CustomerPayment">;
export type JournalEntry = Schema<"JournalEntry">;
