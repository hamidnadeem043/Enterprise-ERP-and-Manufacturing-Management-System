import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { formatMoney } from "../../lib/format";

export interface ValuationCategoryDatum {
  product_type: string;
  label: string;
  total_value: number;
}

const CHART_PALETTE = ["#1D4E89", "#0F8B8D", "#B45309", "#4B5563"];

export function ValuationBarChart({
  title,
  data,
}: {
  title: string;
  data: ValuationCategoryDatum[];
}) {
  return (
    <section className="rounded-panel border border-border bg-surface p-4" aria-label={title}>
      <h2 className="mt-0 mb-3 text-[15px] font-semibold text-ink">{title}</h2>
      <div className="h-52 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 8, right: 16, left: 8, bottom: 4 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--color-border)" vertical={false} />
            <XAxis
              dataKey="label"
              tick={{ fill: "var(--color-text-secondary)", fontSize: 12 }}
              axisLine={{ stroke: "var(--color-border)" }}
              tickLine={false}
            />
            <YAxis
              tick={{ fill: "var(--color-text-secondary)", fontSize: 12 }}
              axisLine={false}
              tickLine={false}
              tickFormatter={(v: number) => `$${v}`}
            />
            <Tooltip
              formatter={(value: number | string) => [formatMoney(value), "Value"]}
              contentStyle={{
                backgroundColor: "var(--color-surface)",
                borderColor: "var(--color-border)",
                borderRadius: "8px",
                color: "var(--color-text)",
              }}
            />
            <Bar dataKey="total_value" radius={[4, 4, 0, 0]} maxBarSize={56}>
              {data.map((_, idx) => (
                <Cell key={idx} fill={CHART_PALETTE[idx % CHART_PALETTE.length]} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </section>
  );
}
