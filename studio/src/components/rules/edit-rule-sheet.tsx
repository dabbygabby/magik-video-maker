import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Sheet, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Spinner } from "@/components/ui/spinner";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { useSaveRule } from "@/features/rules/hooks";
import { humanize } from "@/lib/format";
import type { Rule, RuleSection, RuleSource, RuleStrength, RuleView, RulesView } from "@/lib/api/types";
import { AppliesTo } from "./kind-controls";
import { SOURCE_LABELS, STRENGTH_LABELS } from "./rule-card";

export const SOURCE_ITEMS = Object.entries(SOURCE_LABELS).map(([value, label]) => ({ value, label }));

const STRENGTH_ITEMS = Object.entries(STRENGTH_LABELS).map(([value, label]) => ({ value, label }));

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1.5">
      <Label>{label}</Label>
      {children}
    </div>
  );
}

export function SourceSelect({ value, onChange }: { value: RuleSource; onChange: (s: RuleSource) => void }) {
  return (
    <Select items={SOURCE_ITEMS} value={value} onValueChange={(v) => v && onChange(v as RuleSource)}>
      <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
      <SelectContent>
        {SOURCE_ITEMS.map((i) => <SelectItem key={i.value} value={i.value}>{i.label}</SelectItem>)}
      </SelectContent>
    </Select>
  );
}

function EditForm({ rule, sections, kindValues, onClose }: { rule: RuleView; sections: Record<string, RuleSection>; kindValues: RulesView["kind_values"]; onClose: () => void }) {
  const [draft, setDraft] = useState<Rule>(() => {
    // eslint-disable-next-line @typescript-eslint/no-unused-vars
    const { steps, state, ...plain } = rule;
    return structuredClone(plain);
  });
  const save = useSaveRule();
  const patch = (p: Partial<Rule>) => setDraft((d) => ({ ...d, ...p }));
  const check = draft.check;

  return (
    <>
      <ScrollArea className="min-h-0 flex-1">
        <div className="space-y-4 px-4 pb-4">
          <Field label="Title"><Input value={draft.title} onChange={(e) => patch({ title: e.target.value })} /></Field>
          <Field label="Where it comes from"><SourceSelect value={draft.source} onChange={(source) => patch({ source })} /></Field>
          <Field label="How strong">
            <Select items={STRENGTH_ITEMS} value={draft.strength ?? "must"} onValueChange={(v) => v && patch({ strength: v as RuleStrength })}>
              <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
              <SelectContent>
                {STRENGTH_ITEMS.map((i) => <SelectItem key={i.value} value={i.value}>{i.label}</SelectItem>)}
              </SelectContent>
            </Select>
            <p className="text-xs text-muted-foreground">
              Must: a hard check that sends a script back. Should: guidance, a clear story comes first. Idea: optional.
            </p>
          </Field>
          <Field label="Evidence">
            <Textarea rows={3} value={draft.evidence} onChange={(e) => patch({ evidence: e.target.value })} />
          </Field>
          <AppliesTo values={kindValues} kinds={draft.kinds} onChange={(kinds) => patch({ kinds })} />
          {draft.placements.map((p, i) => (
            <Field key={p.section + p.order} label={sections[p.section]?.title ?? humanize(p.section)}>
              <Textarea
                rows={8}
                value={p.text}
                onChange={(e) => patch({ placements: draft.placements.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)) })}
              />
            </Field>
          ))}
          {draft.settings.map((s, i) => {
            const set = (value: number | boolean | string) =>
              patch({ settings: draft.settings.map((x, j) => (j === i ? { ...x, value } : x)) });
            const label = s.unit ? `${s.label} (${s.unit})` : s.label;
            return (
              <Field key={s.key} label={label}>
                {typeof s.value === "boolean" ? (
                  <Switch checked={s.value} onCheckedChange={set} />
                ) : typeof s.value === "number" ? (
                  <Input type="number" value={s.value} onChange={(e) => e.target.value !== "" && set(Number(e.target.value))} />
                ) : (
                  <Input value={s.value} onChange={(e) => set(e.target.value)} />
                )}
              </Field>
            );
          })}
          {check && (
            <>
              {/* a retention check's numbers live in params; a measured check's in row (what winning reels showed) */}
              {Object.entries((check.engine === "measure" ? check.row : check.params) ?? {})
                .filter(([, v]) => typeof v === "number")
                .map(([k, v]) => (
                  <Field key={k} label={humanize(k)}>
                    <Input
                      type="number"
                      value={v as number}
                      onChange={(e) => {
                        if (e.target.value === "") return;
                        const n = Number(e.target.value);
                        patch({
                          check: check.engine === "measure"
                            ? { ...check, row: { ...check.row, [k]: n } }
                            : { ...check, params: { ...check.params, [k]: n } },
                        });
                      }}
                    />
                  </Field>
                ))}
              {check.engine !== "measure" && (
                <Field label="What to do when this check is broken">
                  <Textarea rows={3} value={check.fix ?? ""} onChange={(e) => patch({ check: { ...check, fix: e.target.value } })} />
                </Field>
              )}
            </>
          )}
        </div>
      </ScrollArea>
      <SheetFooter className="flex-row justify-end border-t">
        <Button variant="outline" onClick={onClose}>Cancel</Button>
        <Button disabled={save.isPending || !draft.title.trim()} onClick={() => save.mutate(draft, { onSuccess: onClose })}>
          {save.isPending && <Spinner />} Save
        </Button>
      </SheetFooter>
    </>
  );
}

/** Edit one rule in the draft, from the right. */
export function EditRuleSheet({ rule, sections, kindValues, onClose }: { rule: RuleView | null; sections: Record<string, RuleSection>; kindValues: RulesView["kind_values"]; onClose: () => void }) {
  return (
    <Sheet open={rule !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full gap-0 sm:max-w-xl">
        <SheetHeader>
          <SheetTitle>Edit rule</SheetTitle>
          <SheetDescription>Saved to the draft only. Publish a version to use it.</SheetDescription>
        </SheetHeader>
        {rule && <EditForm key={rule.id} rule={rule} sections={sections} kindValues={kindValues} onClose={onClose} />}
      </SheetContent>
    </Sheet>
  );
}
