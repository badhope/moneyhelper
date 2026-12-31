import { Card } from "@/components/ui/card";

/** 记账页统一卡片区块（标题 + 可选徽标）。 */
export function Section({
  title,
  badge,
  children,
}: {
  title: string;
  badge?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <Card className="p-[var(--card-pad)]">
      <div className="flex items-center justify-between mb-3">
        <div className="text-sm font-medium">{title}</div>
        {badge}
      </div>
      {children}
    </Card>
  );
}
