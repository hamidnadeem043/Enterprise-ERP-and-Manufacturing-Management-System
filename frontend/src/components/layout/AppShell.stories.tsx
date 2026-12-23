import { useEffect } from "react";
import type { Meta, StoryObj } from "@storybook/react";
import { useTranslation } from "react-i18next";
import { setDocumentDirection } from "../../i18n";
import { AppShell } from "./AppShell";
import { KpiCard } from "../ui/KpiCard";

const meta: Meta<typeof AppShell> = {
  title: "Layout/AppShell",
  component: AppShell,
  parameters: {
    layout: "fullscreen",
  },
};

export default meta;
type Story = StoryObj<typeof AppShell>;

function SampleDashboardBody() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="m-0 text-[24px] font-semibold text-page-title">Dashboard</h1>
        <p className="mt-1 mb-0 text-[13px] text-ink-secondary">
          Live operational snapshot for OakCraft Manufacturing.
        </p>
      </div>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard label="Open sales orders" value={14} subtitle="4 ready for dispatch" />
        <KpiCard
          label="Below reorder level"
          value={3}
          subtitle="OAK-PLANK-8FT below minimum"
          tone="warning"
        />
        <KpiCard
          label="Pending approvals"
          value={5}
          subtitle="3 requisitions awaiting review"
          tone="brand"
        />
        <KpiCard label="Receivables" value="$18,450.00" subtitle="6 open invoices" />
      </div>
    </div>
  );
}

export const ManagerLightLtr: Story = {
  args: {
    user: { username: "nadia.khan", full_name: "Nadia Khan", role: "manager" },
    theme: "light",
    children: <SampleDashboardBody />,
  },
};

export const SalesScopedNav: Story = {
  args: {
    user: { username: "omar.ali", full_name: "Omar Ali", role: "sales" },
    theme: "light",
    children: <SampleDashboardBody />,
  },
};

export const ManagerDarkTheme: Story = {
  render: () => {
    const DarkWrapper = () => {
      useEffect(() => {
        document.documentElement.classList.add("dark");
        return () => document.documentElement.classList.remove("dark");
      }, []);
      return (
        <AppShell
          user={{ username: "nadia.khan", full_name: "Nadia Khan", role: "manager" }}
          theme="dark"
        >
          <SampleDashboardBody />
        </AppShell>
      );
    };
    return <DarkWrapper />;
  },
};

export const UrduRtlProof: Story = {
  render: () => {
    const RtlWrapper = () => {
      const { i18n } = useTranslation();
      useEffect(() => {
        i18n.changeLanguage("ur");
        setDocumentDirection("ur");
        return () => {
          i18n.changeLanguage("en");
          setDocumentDirection("en");
        };
      }, [i18n]);
      return (
        <AppShell
          user={{ username: "nadia.khan", full_name: "Nadia Khan", role: "manager" }}
          theme="light"
        >
          <SampleDashboardBody />
        </AppShell>
      );
    };
    return <RtlWrapper />;
  },
};
