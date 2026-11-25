import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty";
import { appliesTo } from "@/lib/kinds";
import type { KindFilter, RuleStep, RuleView, RulesView } from "@/lib/api/types";
import { RuleCard } from "./rule-card";
import { AddRuleDialog, ShowPromptDialog } from "./step-actions";

export const STEP_LABELS: Record<RuleStep, string> = {
  script: "Script",
  hooks: "Hooks and CTA",
  retention: "Retention check",
  cast: "Cast drawings",
  storyboard: "Storyboard",
  voices: "Voices",
  sound: "Sound",
  animation: "Animation",
};

function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-2">
      <h3 className="text-sm font-semibold">{title}</h3>
      <div className="space-y-2">{children}</div>
    </section>
  );
}

/** The rules one step follows: in its prompt, as numbers and as checks (the reel study's lessons are rules too). */
export function StepTab({ step, view, filter, onEdit }: { step: RuleStep; view: RulesView; filter: KindFilter; onEdit: (r: RuleView) => void }) {
  const mine = view.rules.filter((r) => r.steps.includes(step) && appliesTo(r.kinds, filter));
  const sections = Object.entries(view.sections).filter(([, s]) => s.step === step);
  const promptGroups = sections
    .map(([key, s]) => ({
      key,
      title: s.title,
      rules: mine
        .filter((r) => r.placements.some((p) => p.section === key))
        .sort((a, b) => (a.placements.find((p) => p.section === key)?.order ?? 0) - (b.placements.find((p) => p.section === key)?.order ?? 0)),
    }))
    .filter((g) => g.rules.length > 0);
  const numbers = mine.filter((r) => r.settings.some((s) => s.step === step));
  const checks = mine.filter((r) => r.check?.step === step);
  const count = mine.filter((r) => r.status === "active").length;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-sm text-muted-foreground">{count} active {count === 1 ? "rule" : "rules"} in this step.</p>
        <div className="ml-auto flex gap-2">
          {sections.length > 0 && <ShowPromptDialog step={step} kind={filter} />}
          {sections.length > 0 && <AddRuleDialog step={step} sections={sections} count={mine.length} />}
        </div>
      </div>
      {promptGroups.map((g) => (
        <Group key={g.key} title={`In the ${STEP_LABELS[step].toLowerCase()} prompt · ${g.title}`}>
          {g.rules.map((r) => <RuleCard key={r.id} rule={r} section={g.key} onEdit={onEdit} />)}
        </Group>
      ))}
      {numbers.length > 0 && (
        <Group title="Numbers">{numbers.map((r) => <RuleCard key={r.id} rule={r} onEdit={onEdit} />)}</Group>
      )}
      {checks.length > 0 && (
        <Group title="Checks">{checks.map((r) => <RuleCard key={r.id} rule={r} onEdit={onEdit} />)}</Group>
      )}
      {mine.length === 0 && (
        <Empty className="border">
          <EmptyHeader>
            <EmptyTitle>No rules for this step yet</EmptyTitle>
            <EmptyDescription>Rules that shape this step will show up here.</EmptyDescription>
          </EmptyHeader>
        </Empty>
      )}
    </div>
  );
}
