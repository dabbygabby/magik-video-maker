import type { LucideIcon } from "lucide-react";

interface Props {
  icon: LucideIcon;
  title: string;
  description?: React.ReactNode;
  /** Primary action(s), shown on the right. */
  actions?: React.ReactNode;
}

/** Icon tile, title and description at the top of a page; actions on the right. */
export function PageHeader({ icon: Icon, title, description, actions }: Props) {
  return (
    <div className="flex flex-wrap items-start gap-x-3 gap-y-2">
      <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-muted">
        <Icon className="size-5" />
      </div>
      {/* the actions wrap below the title on a narrow screen instead of squeezing the description */}
      <div className="min-w-48 flex-1">
        <h1 className="text-xl leading-tight font-semibold">{title}</h1>
        {description && <p className="text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="max-w-full">{actions}</div>}
    </div>
  );
}
