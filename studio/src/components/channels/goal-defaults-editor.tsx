import { OptionSelect } from "@/components/library/option-select";
import { AsksPicker } from "@/components/stories/asks-picker";
import { Switch } from "@/components/ui/switch";
import { PACES, builtinGoal } from "@/features/stories/goals";
import { GOALS } from "@/lib/kinds";
import type { Goal, GoalDefaults, Offer } from "@/lib/api/types";

type Value = Partial<Record<Goal, GoalDefaults>>;

/** For each goal: the built-in asks and pace, or the channel's own. */
export function GoalDefaultsEditor({ value, offers, onChange }: { value: Value; offers: Offer[]; onChange: (v: Value) => void }) {
  return (
    <div className="grid gap-4">
      {GOALS.map((g) => {
        const goal = g.value as Goal;
        const own = value[goal];
        const set = (patch: Partial<GoalDefaults>) => own && onChange({ ...value, [goal]: { ...own, ...patch } });
        return (
          <div key={goal} className="grid gap-2 rounded-lg border p-3">
            <div className="flex items-center justify-between gap-2">
              <div>
                <p className="text-sm font-medium">{g.label}</p>
                {g.hint && <p className="text-xs text-muted-foreground">{g.hint}</p>}
              </div>
              <label className="flex items-center gap-2 text-sm">
                <Switch
                  size="sm"
                  checked={!own}
                  onCheckedChange={(builtin) => {
                    const next = { ...value };
                    if (builtin) delete next[goal];
                    else next[goal] = builtinGoal(goal, offers);
                    onChange(next);
                  }}
                />
                Use the built-in defaults
              </label>
            </div>
            {own && (
              <>
                <AsksPicker idPrefix={`goal-${goal}`} value={own.asks} offers={offers} onChange={(asks) => set({ asks })} />
                <div className="flex items-center gap-2">
                  <span className="w-28 text-sm text-muted-foreground">Pace</span>
                  <OptionSelect
                    className="w-52"
                    items={PACES.map((p) => ({ value: p.value, label: p.label }))}
                    value={own.pace}
                    onValueChange={(pace) => set({ pace: pace as GoalDefaults["pace"] })}
                  />
                </div>
              </>
            )}
          </div>
        );
      })}
    </div>
  );
}
