import { useRef, useState } from "react";
import Link from "next/link";
import { Upload } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { OptionSelect } from "@/components/library/option-select";
import { megabytes } from "@/components/scoreboard/format";
import {
  useIgnoreRecordings,
  useReadRecordings,
  useRecordings,
  useSaveGlobalSettings,
  useScoreTasks,
  useUploadRecording,
} from "@/features/scoreboard/hooks";
import type { RecordingFile, RecordingsView, ScoreChannel } from "@/features/scoreboard/types";
import { relativeTime } from "@/lib/format";

const AUTO = "__auto";

function UploadBox({ channels }: { channels: ScoreChannel[] }) {
  const upload = useUploadRecording();
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [channel, setChannel] = useState(AUTO);
  const [progress, setProgress] = useState<number | null>(null);
  const go = () => {
    if (!file) return;
    setProgress(0);
    upload.mutate(
      { file, channel: channel === AUTO ? null : channel, onProgress: setProgress },
      {
        onSuccess: () => {
          setFile(null);
          if (fileRef.current) fileRef.current.value = "";
        },
        onSettled: () => setProgress(null),
      },
    );
  };
  return (
    <section className="space-y-2">
      <h3 className="font-medium">Upload a recording</h3>
      <div className="flex flex-wrap items-end gap-3">
        <div className="space-y-1">
          <Label htmlFor="rec-file">Screen recording</Label>
          <Input id="rec-file" ref={fileRef} type="file" accept="video/*,.mp4,.mov" className="w-64" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </div>
        <div className="space-y-1">
          <Label>Channel</Label>
          <OptionSelect
            className="w-56"
            value={channel}
            onValueChange={setChannel}
            items={[{ value: AUTO, label: "Find it from the recording" }, ...channels.map((c) => ({ value: c.id, label: c.name }))]}
          />
        </div>
        <Button disabled={!file || upload.isPending} onClick={go}>
          {upload.isPending ? <Spinner /> : <Upload />} Upload
        </Button>
      </div>
      {progress !== null && <Progress value={progress} />}
    </section>
  );
}

function StatusCell({ f }: { f: RecordingFile }) {
  const tasks = useScoreTasks();
  if (f.status === "reading") {
    const step = tasks.find((t) => t.id === f.task)?.step;
    return (
      <span className="inline-flex items-center gap-1.5 text-xs">
        <Spinner /> Reading{step ? ` · ${step}` : ""}
      </span>
    );
  }
  if (f.status === "read") {
    const cid = f.read?.split("/")[0];
    return cid ? (
      <Link href={`/scoreboard?channel=${encodeURIComponent(cid)}`} className="text-xs underline underline-offset-4">Read</Link>
    ) : (
      <Badge variant="secondary">Read</Badge>
    );
  }
  if (f.status === "failed") {
    return (
      <Tooltip>
        <TooltipTrigger render={<Badge variant="destructive" />}>Failed</TooltipTrigger>
        {f.error && <TooltipContent className="max-w-sm">{f.error}</TooltipContent>}
      </Tooltip>
    );
  }
  return <Badge variant={f.status === "new" ? "default" : "outline"}>{f.status === "new" ? "New" : "Ignored"}</Badge>;
}

function FolderForm({ data }: { data: RecordingsView }) {
  const save = useSaveGlobalSettings();
  const [folder, setFolder] = useState(data.folder);
  const [pattern, setPattern] = useState(data.pattern);
  const changed = folder !== data.folder || pattern !== data.pattern;
  return (
    <div className="flex flex-wrap items-end gap-3">
      <div className="min-w-48 flex-1 space-y-1">
        <Label htmlFor="rec-folder">Folder</Label>
        <Input id="rec-folder" value={folder} onChange={(e) => setFolder(e.target.value)} />
      </div>
      <div className="space-y-1">
        <Label htmlFor="rec-pattern">File names</Label>
        <Input id="rec-pattern" className="w-52" value={pattern} onChange={(e) => setPattern(e.target.value)} />
      </div>
      <Button variant="outline" disabled={!changed || !folder.trim() || !pattern.trim() || save.isPending} onClick={() => save.mutate({ watch_folder: folder.trim(), pattern: pattern.trim() })}>
        Save
      </Button>
    </div>
  );
}

function Folder({ channelId }: { channelId: string | null }) {
  const q = useRecordings();
  const read = useReadRecordings();
  const ignore = useIgnoreRecordings();
  const data = q.data;
  const fresh = data?.files.filter((f) => f.status === "new") ?? [];
  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-medium">From {data?.folder ?? "the folder"}</h3>
        <Button size="sm" disabled={!fresh.length || read.isPending} onClick={() => read.mutate({ paths: fresh.map((f) => f.path), channel: channelId })}>
          Read all new ({fresh.length})
        </Button>
      </div>
      {!data ? (
        <Skeleton className="h-24 w-full" />
      ) : (
        <>
          <FolderForm key={`${data.folder}|${data.pattern}`} data={data} />
          {!data.exists && <p className="text-sm text-destructive">That folder does not exist.</p>}
          {data.error && <p className="text-sm text-destructive">{data.error}</p>}
          <p className="text-xs text-muted-foreground">Recordings are read one at a time; each takes a minute or two.</p>
          {data.files.length === 0 ? (
            <p className="text-sm text-muted-foreground">No recordings match.</p>
          ) : (
            <ul className="divide-y rounded-lg border">
              {data.files.map((f) => (
                <li key={f.path} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-sm">
                  <span className="min-w-0 flex-1 truncate" title={f.path}>{f.name}</span>
                  <span className="text-xs text-muted-foreground">
                    {f.recorded_at ? relativeTime(f.recorded_at) : ""} · {megabytes(f.size)}
                  </span>
                  <span className="w-32"><StatusCell f={f} /></span>
                  <span className="flex gap-1">
                    {f.status !== "reading" && f.status !== "ignored" && (
                      <Button variant="outline" size="xs" disabled={read.isPending} onClick={() => read.mutate({ paths: [f.path], channel: channelId })}>
                        {f.status === "read" ? "Read again" : "Read"}
                      </Button>
                    )}
                    {f.status === "ignored" ? (
                      <Button variant="ghost" size="xs" onClick={() => ignore.mutate({ paths: [f.path], undo: true })}>Undo</Button>
                    ) : f.status !== "reading" ? (
                      <Button variant="ghost" size="xs" onClick={() => ignore.mutate({ paths: [f.path], undo: false })}>Ignore</Button>
                    ) : null}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  );
}

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  channels: ScoreChannel[];
  channelId: string | null;
}

export function AddRecordingDialog({ open, onOpenChange, channels, channelId }: Props) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>Add a recording</DialogTitle>
          <DialogDescription>
            Screen recordings of Instagram&apos;s Reel insights are read for their numbers.
          </DialogDescription>
        </DialogHeader>
        <UploadBox channels={channels} />
        <Folder channelId={channelId} />
      </DialogContent>
    </Dialog>
  );
}
