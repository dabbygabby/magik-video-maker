import { useEffect, useRef } from "react";
import { Search } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type { ItemFilter, SortKey } from "@/features/library/filter";
import type { LookRef } from "@/lib/api/types";
import { OptionSelect } from "./option-select";

const SORTS: { value: SortKey; label: string }[] = [
  { value: "recent", label: "Recent" },
  { value: "used", label: "Most used" },
  { value: "name", label: "A–Z" },
];

interface Props {
  filter: ItemFilter;
  onChange: (next: ItemFilter) => void;
  looks: LookRef[];
  showLooks: boolean;
  shown: number;
  total: number;
  includeRetired: boolean;
  onIncludeRetiredChange: (value: boolean) => void;
  /** The kind's primary action (e.g. a dialog trigger), shown on the right. */
  actions?: React.ReactNode;
}

export function LibraryToolbar({ filter, onChange, looks, showLooks, shown, total, includeRetired, onIncludeRetiredChange, actions }: Props) {
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (e.key !== "/" || e.metaKey || e.ctrlKey || e.altKey) return;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable)) return;
      e.preventDefault();
      inputRef.current?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const lookItems = [{ value: "all", label: "All looks" }, ...looks.map((l) => ({ value: l.id, label: l.name }))];

  return (
    <div className="flex flex-wrap items-center gap-3">
      <div className="relative w-full sm:w-72">
        <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
        <Input
          ref={inputRef}
          type="search"
          placeholder="Search…  ( / )"
          value={filter.query}
          onChange={(e) => onChange({ ...filter, query: e.target.value })}
          className="pl-8"
        />
      </div>
      {showLooks && (
        <OptionSelect
          items={lookItems}
          value={filter.look}
          onValueChange={(look) => onChange({ ...filter, look })}
          className="min-w-36"
        />
      )}
      <ToggleGroup
        variant="outline"
        spacing={0}
        value={[filter.sort]}
        onValueChange={(v) => v[0] && onChange({ ...filter, sort: v[0] as SortKey })}
      >
        {SORTS.map((s) => (
          <ToggleGroupItem key={s.value} value={s.value}>{s.label}</ToggleGroupItem>
        ))}
      </ToggleGroup>
      <div className="flex items-center gap-2">
        <Switch id="show-retired" size="sm" checked={includeRetired} onCheckedChange={onIncludeRetiredChange} />
        <Label htmlFor="show-retired" className="text-muted-foreground">Show retired</Label>
      </div>
      <div className="ml-auto flex items-center gap-3">
        <span className="text-sm text-muted-foreground tabular-nums">
          {shown} of {total}
        </span>
        {actions}
      </div>
    </div>
  );
}
