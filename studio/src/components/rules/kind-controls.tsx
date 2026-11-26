import { OptionSelect } from "@/components/library/option-select";
import { Badge } from "@/components/ui/badge";
import { Label } from "@/components/ui/label";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { KIND_DIMENSIONS, dimensionLabel } from "@/lib/kinds";
import type { KindDimension, KindFilter, RuleKinds, RulesView } from "@/lib/api/types";

const ANY = "any";

/** "Kind of reel" filter: one Select per dimension, each with "Any". */
export function KindFilterBar({ values, filter, onChange }: { values: RulesView["kind_values"]; filter: KindFilter; onChange: (f: KindFilter) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-3">
      <span className="text-sm font-medium">Kind of reel</span>
      {KIND_DIMENSIONS.map((d) => (
        <OptionSelect
          key={d.key}
          className="w-44"
          items={[{ value: ANY, label: `Any ${d.title.toLowerCase()}` }, ...(values[d.key] ?? d.options.map((o) => o.value)).map((v) => ({ value: v, label: dimensionLabel(d.key, v) }))]}
          value={filter[d.key] ?? ANY}
          onValueChange={(v) => onChange({ ...filter, [d.key]: v === ANY ? undefined : v })}
        />
      ))}
    </div>
  );
}

/** "Applies to" chips: none ticked means every value. */
export function AppliesTo({ values, kinds, onChange }: { values: RulesView["kind_values"]; kinds: RuleKinds; onChange: (k: RuleKinds) => void }) {
  const set = (key: KindDimension, list: string[]) => {
    const next = { ...kinds, [key]: list };
    if (!list.length) delete next[key];
    onChange(next);
  };
  return (
    <div className="space-y-3">
      <div>
        <Label>Applies to</Label>
        <p className="text-xs text-muted-foreground">Tick nothing to apply to every reel.</p>
      </div>
      {KIND_DIMENSIONS.map((d) => (
        <div key={d.key} className="space-y-1">
          <p className="text-sm text-muted-foreground">{d.title}{!kinds[d.key]?.length && ` · ${d.every}`}</p>
          <ToggleGroup multiple variant="outline" size="sm" className="flex-wrap" value={kinds[d.key] ?? []} onValueChange={(v) => set(d.key, v)}>
            {(values[d.key] ?? d.options.map((o) => o.value)).map((v) => (
              <ToggleGroupItem key={v} value={v}>{dimensionLabel(d.key, v)}</ToggleGroupItem>
            ))}
          </ToggleGroup>
        </div>
      ))}
    </div>
  );
}

/** "Only: …" badges for each dimension a rule is limited to. */
export function KindBadges({ kinds }: { kinds: Record<string, string[] | undefined> }) {
  return KIND_DIMENSIONS.map(({ key }) => {
    const list = kinds[key];
    return list?.length ? <Badge key={key} variant="outline">Only: {list.map((v) => dimensionLabel(key, v)).join(", ")}</Badge> : null;
  });
}
