import { useState } from "react";
import { X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";

interface Props {
  id?: string;
  value: string[];
  onChange: (value: string[]) => void;
  placeholder?: string;
  max?: number;
  /** Cleans each tag before it is added (e.g. lowercase). */
  normalize?: (tag: string) => string;
}

/** Type a tag and press Enter or comma; Backspace on an empty box removes the last one. */
export function TagInput({ id, value, onChange, placeholder, max, normalize = (t) => t.trim() }: Props) {
  const [text, setText] = useState("");

  const commit = (raw: string) => {
    const parts = raw.split(",").map(normalize).filter(Boolean);
    const next = [...value];
    for (const p of parts) if (!next.includes(p) && (max === undefined || next.length < max)) next.push(p);
    if (next.length !== value.length) onChange(next);
    setText("");
  };

  return (
    <div className="space-y-2">
      {value.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {value.map((t) => (
            <Badge key={t} variant="secondary" className="h-6 gap-1 pr-1">
              {t}
              <button type="button" aria-label={`Remove ${t}`} className="rounded-full p-0.5 hover:bg-background/60" onClick={() => onChange(value.filter((x) => x !== t))}>
                <X />
              </button>
            </Badge>
          ))}
        </div>
      )}
      <Input
        id={id}
        value={text}
        placeholder={placeholder}
        autoComplete="off"
        onChange={(e) => (e.target.value.includes(",") ? commit(e.target.value) : setText(e.target.value))}
        onBlur={() => text.trim() && commit(text)}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            commit(text);
          } else if (e.key === "Backspace" && !text && value.length) onChange(value.slice(0, -1));
        }}
      />
    </div>
  );
}
