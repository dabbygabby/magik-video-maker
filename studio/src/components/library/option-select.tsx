import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

export interface Option {
  value: string;
  label: string;
  disabled?: boolean;
}

interface Props {
  items: Option[];
  value: string | null;
  onValueChange: (value: string) => void;
  placeholder?: string;
  className?: string;
  id?: string;
  invalid?: boolean;
  disabled?: boolean;
}

/** A Select over {value,label} options. */
export function OptionSelect({ items, value, onValueChange, placeholder, className, id, invalid, disabled }: Props) {
  return (
    <Select items={items} value={value} onValueChange={(v) => v && onValueChange(v)} disabled={disabled}>
      <SelectTrigger id={id} aria-invalid={invalid || undefined} className={className}>
        <SelectValue placeholder={placeholder} />
      </SelectTrigger>
      <SelectContent alignItemWithTrigger={false}>
        {items.map((o) => (
          <SelectItem key={o.value} value={o.value} disabled={o.disabled}>{o.label}</SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
