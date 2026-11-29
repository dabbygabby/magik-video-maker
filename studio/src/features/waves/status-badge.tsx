import { Badge } from "@/components/ui/badge";
import { WAVE_STATUS_LABELS } from "./types";

export function WaveStatusBadge({ status }: { status: string }) {
  const variant = status === "failed" ? "destructive" : status === "scripts_ready" ? "default" : "secondary";
  return <Badge variant={variant}>{WAVE_STATUS_LABELS[status] ?? status}</Badge>;
}
