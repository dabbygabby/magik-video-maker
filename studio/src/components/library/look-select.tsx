import { useLibrarySummary } from "@/features/library/hooks";
import { OptionSelect } from "./option-select";

interface Props {
  value: string | null;
  onValueChange: (value: string) => void;
  id?: string;
  invalid?: boolean;
  className?: string;
}

/** OptionSelect over the library's looks: every look that is written, drafts marked as such. */
export function LookSelect({ value, onValueChange, ...rest }: Props) {
  const { data } = useLibrarySummary();
  const items = (data?.looks ?? []).map((l) => ({ value: l.id, label: l.status === "draft" ? `${l.name} (draft)` : l.name }));
  return <OptionSelect items={items} value={value || null} onValueChange={onValueChange} placeholder="Choose a look" {...rest} />;
}
