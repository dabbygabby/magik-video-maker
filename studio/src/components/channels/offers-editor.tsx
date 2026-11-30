import { Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { slugify } from "@/features/channels/schemas";
import type { Offer } from "@/lib/api/types";

interface Props {
  value: Offer[];
  onChange: (offers: Offer[]) => void;
  /** Per-offer messages from validation. */
  errors?: ({ id?: { message?: string }; keyword?: { message?: string }; gives?: { message?: string } } | undefined)[];
}

/** Things a viewer can get by commenting a keyword. */
export function OffersEditor({ value, onChange, errors }: Props) {
  const set = (i: number, patch: Partial<Offer>) => onChange(value.map((o, j) => (j === i ? { ...o, ...patch } : o)));
  return (
    <div className="grid gap-3">
      {value.length === 0 && <p className="text-sm text-muted-foreground">No offers yet. Reels can only ask for a keyword once there is one.</p>}
      {value.map((o, i) => {
        const e = errors?.[i];
        const message = e?.keyword?.message ?? e?.gives?.message ?? e?.id?.message;
        return (
          <div key={i} className="grid gap-1">
            <div className="flex flex-wrap items-center gap-2">
              <Input
                aria-label="Keyword"
                placeholder="KEYWORD"
                className="w-32 uppercase"
                autoComplete="off"
                value={o.keyword}
                aria-invalid={!!e?.keyword}
                onChange={(ev) => {
                  const keyword = ev.target.value.replace(/[^A-Za-z0-9]/g, "").slice(0, 20);
                  // keep the id following the keyword until the creator changes it
                  set(i, { keyword, ...(o.id === slugify(o.keyword) ? { id: slugify(keyword) } : {}) });
                }}
              />
              <Input
                aria-label="What the viewer gets"
                placeholder="What the viewer gets"
                className="min-w-48 flex-1"
                maxLength={80}
                autoComplete="off"
                value={o.gives}
                aria-invalid={!!e?.gives}
                onChange={(ev) => set(i, { gives: ev.target.value })}
              />
              <Input
                aria-label="Offer id"
                placeholder="id"
                className="w-36 text-xs"
                autoComplete="off"
                value={o.id}
                aria-invalid={!!e?.id}
                onChange={(ev) => set(i, { id: ev.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "") })}
              />
              <Button type="button" variant="ghost" size="icon" aria-label="Remove offer" onClick={() => onChange(value.filter((_, j) => j !== i))}>
                <Trash2 />
              </Button>
            </div>
            {message && <p className="text-sm text-destructive">{message}</p>}
          </div>
        );
      })}
      <div>
        <Button type="button" variant="outline" size="sm" onClick={() => onChange([...value, { id: "", keyword: "", gives: "" }])}>
          <Plus /> Add an offer
        </Button>
      </div>
    </div>
  );
}
