interface BadgeProps {
  label: string;
  tone?: "critical" | "warn" | "ok" | "info" | "neutral";
}

const TONE_MAP: Record<NonNullable<BadgeProps["tone"]>, { cls: string; icon: string }> = {
  critical: { cls: "bg-red-950/80 text-red-200 border-red-700", icon: "▲" },
  warn: { cls: "bg-amber-950/80 text-amber-200 border-amber-700", icon: "◆" },
  ok: { cls: "bg-emerald-950/80 text-emerald-200 border-emerald-700", icon: "●" },
  info: { cls: "bg-sky-950/80 text-sky-200 border-sky-700", icon: "■" },
  neutral: { cls: "bg-slate-800 text-slate-200 border-slate-700", icon: "○" },
};

export function AccessibleBadge({ label, tone = "neutral" }: BadgeProps) {
  const cfg = TONE_MAP[tone];
  return (
    <span
      className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-xs font-semibold tracking-wide ${cfg.cls}`}
    >
      <span aria-hidden="true">{cfg.icon}</span>
      <span>{label}</span>
    </span>
  );
}
