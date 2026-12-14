import { cn } from "@/lib/utils";

type PageHeaderProps = {
  title: string;
  /** Secondary page name under the primary title (workspace pages). */
  subtitle?: string;
  description?: string;
  /** Small label above the title, e.g. the parent module. */
  eyebrow?: string;
  /** Rendered next to the title, e.g. a StatusBadge. */
  status?: React.ReactNode;
  /** Right-aligned page actions. */
  actions?: React.ReactNode;
  className?: string;
};

export function PageHeader({
  title,
  subtitle,
  description,
  eyebrow,
  status,
  actions,
  className,
}: PageHeaderProps) {
  return (
    <div
      className={cn(
        "flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between",
        className,
      )}
    >
      <div className="min-w-0 space-y-1">
        {eyebrow && (
          <p className="text-xs font-semibold tracking-wider text-muted-foreground uppercase">
            {eyebrow}
          </p>
        )}
        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          {status}
        </div>
        {subtitle ? (
          <p className="text-base font-medium tracking-tight text-foreground/90">{subtitle}</p>
        ) : null}
        {description && (
          <p className="max-w-3xl text-sm text-muted-foreground">{description}</p>
        )}
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
    </div>
  );
}
