import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useSetPlaybookItem } from "@/features/playbook/hooks";
import type { PlaybookItem, PlaybookMark } from "@/lib/api/types";
import { formatByLanguage, formatRow, KIND_ORDER, MARK_LABEL, NOT_MARKED } from "./format";

type Filter = "all" | "on" | "fits" | "review";

const FILTERS: { value: Filter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "on", label: "Switched on" },
  { value: "fits", label: "Fits" },
  { value: "review", label: "Needs review" },
];

const keep = (item: PlaybookItem, filter: Filter): boolean => {
  if (filter === "on") return Boolean(item.on);
  if (filter === "fits") return item.mark === "fits";
  if (filter === "review") return !item.mark || Boolean(item.changed);
  return true;
};

const MARK_ITEMS = [
  { value: NOT_MARKED, label: "Not marked" },
  ...(Object.entries(MARK_LABEL) as [PlaybookMark, string][]).map(([value, label]) => ({ value, label })),
];

function ItemRow({ item }: { item: PlaybookItem }) {
  const set = useSetPlaybookItem();
  const byLang = formatByLanguage(item);
  return (
    <TableRow>
      <TableCell className="align-top">
        <Switch
          size="sm"
          aria-label={`Switch on ${item.id}`}
          checked={Boolean(item.on)}
          disabled={set.isPending}
          onCheckedChange={(on) => set.mutate({ id: item.id, on })}
        />
      </TableCell>
      <TableCell className="max-w-xl align-top whitespace-normal">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-semibold">{item.id}</span>
          {item.applies_to && item.applies_to !== "all" && <Badge variant="outline">{item.applies_to}</Badge>}
          {item.changed && <Badge variant="secondary">changed</Badge>}
        </div>
        <p className="text-sm">{item.text}</p>
        {item.target && <p className="text-xs text-muted-foreground">{item.target}</p>}
        {item.evidence && <p className="text-xs text-muted-foreground">{item.evidence}</p>}
        {item.all && <p className="text-xs text-muted-foreground">{formatRow(item.all, item.unit)}</p>}
        {byLang.length > 0 && <p className="text-xs text-muted-foreground">{byLang.join(" · ")}</p>}
      </TableCell>
      <TableCell className="align-top">
        <Select
          items={MARK_ITEMS}
          value={item.mark ?? NOT_MARKED}
          onValueChange={(v) => v && v !== NOT_MARKED && set.mutate({ id: item.id, mark: v as PlaybookMark })}
        >
          <SelectTrigger size="sm" className="w-48" aria-label={`Mark for ${item.id}`}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent alignItemWithTrigger={false}>
            <SelectItem value={NOT_MARKED} disabled>Not marked</SelectItem>
            {(Object.entries(MARK_LABEL) as [PlaybookMark, string][]).map(([v, label]) => (
              <SelectItem key={v} value={v}>{label}</SelectItem>
            ))}
          </SelectContent>
        </Select>
        {item.mark && item.marked_by && (
          <p className="mt-1 text-xs text-muted-foreground">by {item.marked_by === "you" ? "you" : "Claude"}</p>
        )}
      </TableCell>
      <TableCell className="max-w-xs align-top text-xs whitespace-normal text-muted-foreground">{item.reason}</TableCell>
    </TableRow>
  );
}

/** The draft playbook, grouped by kind; each row has the on switch and the mark. */
export function ReviewTab({ items }: { items: PlaybookItem[] }) {
  const [filter, setFilter] = useState<Filter>("all");
  return (
    <div className="space-y-6">
      <ToggleGroup
        variant="outline"
        size="sm"
        value={[filter]}
        onValueChange={(v) => v[0] && setFilter(v[0] as Filter)}
        aria-label="Filter items"
      >
        {FILTERS.map((f) => (
          <ToggleGroupItem key={f.value} value={f.value}>{f.label}</ToggleGroupItem>
        ))}
      </ToggleGroup>
      {KIND_ORDER.map(({ kind, heading }) => {
        const rows = items.filter((i) => i.kind === kind && keep(i, filter));
        if (rows.length === 0) return null;
        return (
          <section key={kind} className="space-y-2">
            <h2 className="text-sm font-medium">{heading}</h2>
            <div className="rounded-xl border">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-16">On</TableHead>
                    <TableHead>Item</TableHead>
                    <TableHead>Mark</TableHead>
                    <TableHead>Reason</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.map((i) => (
                    <ItemRow key={i.id} item={i} />
                  ))}
                </TableBody>
              </Table>
            </div>
          </section>
        );
      })}
    </div>
  );
}
