import i18n from "i18next";
import { initReactI18next } from "react-i18next";

export const resources = {
  en: {
    translation: {
      appName: "Apex ERP",
      nav: {
        dashboard: "Dashboard",
        groups: {
          sales: "SALES",
          operations: "OPERATIONS",
          finance: "FINANCE",
          admin: "ADMIN",
        },
        orders: "Orders",
        customers: "Customers",
        stock: "Stock",
        requisitions: "Requisitions",
        workOrders: "Work orders",
        invoices: "Invoices",
        journalEntries: "Journal entries",
        reports: "Reports",
        usersAudit: "Users & Audit",
      },
      topbar: {
        searchLabel: "Search workspace",
        searchPlaceholder: "Orders, SKUs, invoices",
        toggleTheme: "Toggle light or dark theme",
        switchLanguage: "Switch language",
        signOut: "Sign out",
        openMenu: "Open navigation menu",
      },
      common: {
        retry: "Retry",
        cancel: "Cancel",
        confirm: "Confirm",
        copyTraceId: "Copy trace ID",
        copied: "Copied",
        traceId: "Trace ID",
        loading: "Loading",
        exportCsv: "Export CSV",
        columns: "Columns",
        previous: "Previous",
        next: "Next",
        noResults: "No records match the current filters.",
        accessDeniedTitle: "Access Denied",
        accessDeniedBody: "Your current role does not have permission to view or modify this resource.",
      },
      dashboard: {
        title: "Dashboard",
        openOrders: "Open sales orders",
        belowReorder: "Below reorder level",
        pendingApprovals: "Pending approvals",
        receivables: "Receivables",
        pipelineTitle: "Order-to-cash pipeline",
        attentionTitle: "Needs attention",
        valuationTitle: "Inventory valuation by category",
      },
      stepper: {
        reserved: "Reserved",
        procurement: "Procurement",
        production: "Production",
        dispatched: "Dispatched",
        invoiced: "Invoiced",
      },
    },
  },
  ur: {
    translation: {
      appName: "ایپکس ای آر پی",
      nav: {
        dashboard: "ڈیش بورڈ",
        groups: {
          sales: "فروخت",
          operations: "آپریشنز",
          finance: "مالیات",
          admin: "انتظامیہ",
        },
        orders: "آرڈرز",
        customers: "صارفین",
        stock: "اسٹاک",
        requisitions: "درخواستیں",
        workOrders: "ورک آرڈرز",
        invoices: "انوائسز",
        journalEntries: "جرنل اندراجات",
        reports: "رپورٹس",
        usersAudit: "صارفین اور آڈٹ",
      },
      topbar: {
        searchLabel: "تلاش کریں",
        searchPlaceholder: "آرڈرز، ایس کے یو، انوائسز",
        toggleTheme: "تھیم تبدیل کریں",
        switchLanguage: "زبان تبدیل کریں",
        signOut: "لاگ آؤٹ",
        openMenu: "نیویگیشن مینو کھولیں",
      },
    },
  },
} as const;

i18n.use(initReactI18next).init({
  resources,
  lng: "en",
  fallbackLng: "en",
  interpolation: {
    escapeValue: false,
  },
});

export function setDocumentDirection(lang: "en" | "ur"): void {
  if (typeof document !== "undefined") {
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "ur" ? "rtl" : "ltr";
  }
}

export default i18n;
