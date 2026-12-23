import {
  BarChart3,
  BookOpen,
  Boxes,
  ClipboardCheck,
  Factory,
  FileText,
  LayoutDashboard,
  ShieldCheck,
  ShoppingCart,
  Users,
  type LucideIcon,
} from "lucide-react";

export type UserRole =
  | "sales"
  | "warehouse"
  | "procurement"
  | "production"
  | "finance"
  | "manager"
  | "admin";

export interface NavItemConfig {
  id: string;
  labelKey: string;
  to: string;
  icon: LucideIcon;
  roles: readonly UserRole[];
}

export interface NavGroupConfig {
  id: string;
  labelKey?: string;
  items: NavItemConfig[];
}

const ALL_ROLES: readonly UserRole[] = [
  "sales",
  "warehouse",
  "procurement",
  "production",
  "finance",
  "manager",
  "admin",
];

export const NAV_GROUPS: NavGroupConfig[] = [
  {
    id: "overview",
    items: [
      {
        id: "dashboard",
        labelKey: "nav.dashboard",
        to: "/",
        icon: LayoutDashboard,
        roles: ALL_ROLES,
      },
    ],
  },
  {
    id: "sales",
    labelKey: "nav.groups.sales",
    items: [
      {
        id: "orders",
        labelKey: "nav.orders",
        to: "/sales/orders",
        icon: ShoppingCart,
        roles: ["sales", "warehouse", "finance", "manager", "admin"],
      },
      {
        id: "customers",
        labelKey: "nav.customers",
        to: "/sales/customers",
        icon: Users,
        roles: ["sales", "finance", "manager", "admin"],
      },
    ],
  },
  {
    id: "operations",
    labelKey: "nav.groups.operations",
    items: [
      {
        id: "stock",
        labelKey: "nav.stock",
        to: "/inventory/stock",
        icon: Boxes,
        roles: ALL_ROLES,
      },
      {
        id: "requisitions",
        labelKey: "nav.requisitions",
        to: "/procurement/requisitions",
        icon: ClipboardCheck,
        roles: ["warehouse", "procurement", "production", "finance", "manager", "admin"],
      },
      {
        id: "workOrders",
        labelKey: "nav.workOrders",
        to: "/manufacturing/work-orders",
        icon: Factory,
        roles: ["warehouse", "procurement", "production", "finance", "manager", "admin"],
      },
    ],
  },
  {
    id: "finance",
    labelKey: "nav.groups.finance",
    items: [
      {
        id: "invoices",
        labelKey: "nav.invoices",
        to: "/finance/invoices",
        icon: FileText,
        roles: ["finance", "manager", "admin"],
      },
      {
        id: "journalEntries",
        labelKey: "nav.journalEntries",
        to: "/finance/journals",
        icon: BookOpen,
        roles: ["finance", "manager", "admin"],
      },
      {
        id: "reports",
        labelKey: "nav.reports",
        to: "/finance/reports",
        icon: BarChart3,
        roles: ["finance", "manager", "admin"],
      },
    ],
  },
  {
    id: "admin",
    labelKey: "nav.groups.admin",
    items: [
      {
        id: "usersAudit",
        labelKey: "nav.usersAudit",
        to: "/admin/users",
        icon: ShieldCheck,
        roles: ["manager", "admin"],
      },
    ],
  },
];

export function getNavGroupsForRole(role: UserRole): NavGroupConfig[] {
  return NAV_GROUPS.map((group) => ({
    ...group,
    items: group.items.filter((item) => item.roles.includes(role)),
  })).filter((group) => group.items.length > 0);
}
