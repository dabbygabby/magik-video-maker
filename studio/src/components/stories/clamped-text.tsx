import { useState } from "react";
import { Button } from "@/components/ui/button";
import { cn } from "cn";

/** Text cut to a few lines, with a "Show more" toggle. */
export function ClampedText({ text, lines = 3, className }: { text: string; lines?: 2 | 3 | 4; className?: string }) {
  const [open, setOpen] = useState(false);
  const clamp = { 2: "line-clamp-2", 3: "line-clamp-3", 4: "line-clamp-4" }[lines];
  const long = text.length > lines * 45;
  return (
    <div className={className}>
      <p className={cn(!open && clamp)}>{text}</p>
      {long && (
        <Button variant="link" size="xs" className="h-auto px-0" onClick={() => setOpen((o) => !o)}>
          {open ? "Show less" : "Show more"}
        </Button>
      )}
    </div>
  );
}
