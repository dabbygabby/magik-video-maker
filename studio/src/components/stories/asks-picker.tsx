import { OptionSelect } from "@/components/library/option-select";
import { Switch } from "@/components/ui/switch";
import type { AskChoice, Asks, Offer } from "@/lib/api/types";

type Place = "middle" | "end";
const PLACES: { at: Place; label: string }[] = [
  { at: "middle", label: "In the middle" },
  { at: "end", label: "At the end" },
];
const NONE = "none";

interface Props {
  value: Asks;
  offers: Offer[];
  onChange: (asks: Asks) => void;
  idPrefix?: string;
}

/** Edits what a reel asks the viewer to do: one ask at most in the middle and one at the end. */
export function AsksPicker({ value, offers, onChange, idPrefix = "asks" }: Props) {
  const writer = value === "writer";
  const list: AskChoice[] = writer ? [] : value;
  const put = (at: Place, next: AskChoice | null) =>
    onChange([...list.filter((a) => a.at !== at), ...(next ? [next] : [])]);
  const noOffers = offers.length === 0;

  return (
    <div className="grid gap-3">
      <label className="flex items-center gap-2 text-sm">
        <Switch size="sm" checked={writer} onCheckedChange={(on) => onChange(on ? "writer" : [])} />
        Let the writer decide
      </label>
      {!writer && (
        <div className="grid gap-2">
          {PLACES.map(({ at, label }) => {
            const ask = list.find((a) => a.at === at);
            const known = ask?.kind === "keyword" && offers.some((o) => o.id === ask.offer);
            const offerItems = [
              ...(ask?.kind === "keyword" && !known ? [{ value: ask.offer ?? "", label: ask.keyword ? `${ask.keyword}${ask.gives ? ` → ${ask.gives}` : ""}` : "Choose an offer" }] : []),
              ...offers.map((o) => ({ value: o.id, label: `${o.keyword} → ${o.gives}` })),
            ];
            return (
              <div key={at} className="flex flex-wrap items-center gap-2">
                <span className="w-28 text-sm text-muted-foreground">{label}</span>
                <OptionSelect
                  id={`${idPrefix}-${at}`}
                  className="w-52"
                  items={[
                    { value: NONE, label: "None" },
                    { value: "send", label: "Send to a friend" },
                    { value: "keyword", label: "Comment keyword", disabled: noOffers && ask?.kind !== "keyword" },
                  ]}
                  value={ask?.kind ?? NONE}
                  onValueChange={(v) => {
                    if (v === NONE) put(at, null);
                    else if (v === "send") put(at, { kind: "send", at });
                    else put(at, { kind: "keyword", at, offer: offers[0]?.id ?? null });
                  }}
                />
                {ask?.kind === "keyword" && (
                  <OptionSelect
                    className="w-64"
                    items={offerItems}
                    value={ask.offer ?? ""}
                    onValueChange={(v) => put(at, { kind: "keyword", at, offer: v })}
                  />
                )}
              </div>
            );
          })}
          {noOffers && <p className="text-xs text-muted-foreground">Comment keyword: add an offer to the channel first.</p>}
        </div>
      )}
    </div>
  );
}
