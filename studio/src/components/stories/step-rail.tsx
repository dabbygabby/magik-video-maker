import Link from "next/link";
import { isNotUsed, STATUSES, stepsFor, storyHref } from "@/features/stories/steps";
import type { Story, StepName } from "@/lib/api/types";
import { cn } from "cn";
import { StatusIcon } from "./status-badge";

interface Props {
  story: Story;
  selected: StepName;
}

/** The five steps with their status; the selected one is highlighted. */
export function StepRail({ story, selected }: Props) {
  const byName = new Map(story.steps.map((s) => [s.name, s]));
  return (
    <nav aria-label="Story steps" className="flex flex-col gap-1">
      {stepsFor(story).map((step, i) => {
        const state = byName.get(step.name);
        const status = state?.status ?? "not_started";
        const notUsed = isNotUsed(state?.note);
        const active = step.name === selected;
        return (
          <Link
            key={step.name}
            href={storyHref(story.id, step.name)}
            shallow
            aria-current={active ? "step" : undefined}
            className={cn(
              "flex items-center gap-3 rounded-lg px-3 py-2 text-sm outline-none transition-colors hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring",
              active && "bg-muted",
            )}
          >
            <span
              className={cn(
                "flex size-6 shrink-0 items-center justify-center",
                status === "approved" || status === "review" ? "text-foreground" : "text-muted-foreground",
              )}
            >
              <StatusIcon status={status} />
            </span>
            <span className="min-w-0">
              <span className={cn("block truncate", active ? "font-medium" : "text-foreground/80")}>
                {i + 1}. {step.label}
              </span>
              <span className="block truncate text-xs text-muted-foreground">{notUsed ? "Not used" : STATUSES[status].label}</span>
            </span>
          </Link>
        );
      })}
    </nav>
  );
}
