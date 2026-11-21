import { useRef } from "react";
import { Upload } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { useSources, useUploadSource } from "@/features/stories/hooks";
import { toast } from "sonner";
import type { SourceFile } from "@/lib/api/types";

const MAX_BYTES = 2 * 1024 * 1024;

const formatSize = (bytes: number) => (bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`);

interface Props {
  value: string;
  onValueChange: (path: string) => void;
  id?: string;
  invalid?: boolean;
}

/** Pick a transcript from input/ or upload a new one (it becomes the selection). */
export function SourceSelect({ value, onValueChange, id, invalid }: Props) {
  const { data, isPending, isError, error } = useSources();
  const upload = useUploadSource();
  const fileInput = useRef<HTMLInputElement>(null);
  const files: SourceFile[] = data ?? [];
  const items = files.map((f) => ({ value: f.path, label: f.name }));

  const onFile = async (file: File | undefined) => {
    if (!file) return;
    if (file.size > MAX_BYTES) {
      toast.error("That file is over 2 MB");
      return;
    }
    const content = await file.text();
    upload.mutate({ filename: file.name, content }, { onSuccess: (saved) => onValueChange(saved.path) });
  };

  return (
    <div className="flex flex-col gap-2 sm:flex-row">
      <Select items={items} value={value || null} onValueChange={(v) => v && onValueChange(v)}>
        <SelectTrigger id={id} aria-invalid={invalid || undefined} className="w-full sm:flex-1">
          <SelectValue placeholder={isPending ? "Loading transcripts…" : isError ? error.message : "Choose a transcript"} />
        </SelectTrigger>
        <SelectContent alignItemWithTrigger={false}>
          {files.map((f) => (
            <SelectItem key={f.path} value={f.path}>
              <span className="truncate">{f.name}</span>
              <span className="text-xs text-muted-foreground">{formatSize(f.size)}</span>
              {f.video && <Badge variant="secondary">with video</Badge>}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Button type="button" variant="outline" disabled={upload.isPending} onClick={() => fileInput.current?.click()}>
        {upload.isPending ? <Spinner /> : <Upload />} Upload a transcript
      </Button>
      <input
        ref={fileInput}
        type="file"
        accept=".srt,.vtt,.json"
        className="hidden"
        onChange={(e) => {
          void onFile(e.target.files?.[0]);
          e.target.value = "";
        }}
      />
    </div>
  );
}
