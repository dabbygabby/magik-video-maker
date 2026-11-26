import { useEffect, useRef, useState } from "react";
import { Copy } from "lucide-react";
import { toast } from "sonner";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Spinner } from "@/components/ui/spinner";
import { OptionSelect } from "@/components/library/option-select";
import { useRefreshYoutube, useSaveScoreSettings, useScoreTasks, useSnippet } from "@/features/scoreboard/hooks";
import { isActiveTask } from "@/features/tasks/hooks";
import type { Board } from "@/features/scoreboard/types";
import { relativeTime } from "@/lib/format";

const BROWSERS = [
  { value: "chrome", label: "Chrome" },
  { value: "edge", label: "Edge" },
];

function Settings({ board }: { board: Board }) {
  const save = useSaveScoreSettings(board.channel.id);
  const yt = board.settings.youtube;
  const [id, setId] = useState(yt.channel_id ?? "");
  const [browser, setBrowser] = useState<string>(yt.browser ?? "chrome");
  const changed = id.trim() !== (yt.channel_id ?? "") || browser !== (yt.browser ?? "chrome");
  return (
    <div className="flex flex-wrap items-end gap-3">
      <div className="min-w-48 flex-1 space-y-1">
        <Label htmlFor="yt-id">YouTube channel id</Label>
        <Input id="yt-id" placeholder="UC…" value={id} onChange={(e) => setId(e.target.value)} />
      </div>
      <div className="space-y-1">
        <Label>Browser</Label>
        <OptionSelect className="w-32" value={browser} onValueChange={setBrowser} items={BROWSERS} />
      </div>
      <Button
        variant="outline"
        disabled={!changed || save.isPending}
        onClick={() => save.mutate({ youtube: { channel_id: id.trim() || null, browser: browser as "chrome" | "edge" } })}
      >
        Save
      </Button>
    </div>
  );
}

function Bookmarklet({ href }: { href: string }) {
  const ref = useRef<HTMLAnchorElement>(null);
  // React 19 refuses javascript: URLs in JSX, so it is set on the element
  useEffect(() => {
    ref.current?.setAttribute("href", href);
  }, [href]);
  return (
    <a
      ref={ref}
      draggable
      onClick={(e) => e.preventDefault()}
      className="inline-flex h-8 cursor-grab items-center rounded-lg border bg-muted px-3 text-sm font-medium"
    >
      ReelGen: read YouTube
    </a>
  );
}

function ReadYourself() {
  const snippet = useSnippet(typeof window === "undefined" ? null : window.location.origin);
  return (
    <section className="space-y-2">
      <h3 className="font-medium">Read it yourself</h3>
      {snippet.isError ? (
        <p className="text-sm text-destructive">{snippet.error.message}</p>
      ) : !snippet.data ? (
        <Spinner />
      ) : (
        <div className="space-y-2 text-sm">
          <p>Drag this to your bookmarks bar. Then open YouTube Studio for this channel and click it.</p>
          <div className="flex flex-wrap items-center gap-3">
            <Bookmarklet href={snippet.data.bookmarklet} />
            <Button
              variant="outline"
              onClick={() => navigator.clipboard.writeText(snippet.data.js).then(() => toast.success("Script copied"), () => toast.error("Could not copy"))}
            >
              <Copy /> Copy the script
            </Button>
          </div>
          <p className="text-xs text-muted-foreground">Or paste the script into the browser console on YouTube Studio. When it runs, Studio opens this studio&apos;s import page, which records the read.</p>
        </div>
      )}
    </section>
  );
}

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  board: Board | undefined;
}

export function YoutubeDialog({ open, onOpenChange, board }: Props) {
  const refresh = useRefreshYoutube(board?.channel.id ?? "");
  const task = useScoreTasks().find((t) => t.action === ("scoreboard_youtube" as string));
  const running = !!task && isActiveTask(task);
  const browser = board?.settings.youtube.browser === "edge" ? "Edge" : "Chrome";
  const last = board?.channel.last_yt_read;
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>Refresh YouTube</DialogTitle>
          <DialogDescription>
            {last ? `Last read ${relativeTime(last)}.` : "YouTube has not been read for this channel yet."}
          </DialogDescription>
        </DialogHeader>
        {board && <Settings key={`${board.settings.youtube.channel_id}|${board.settings.youtube.browser}`} board={board} />}
        <section className="space-y-2">
          <h3 className="font-medium">Read it now</h3>
          <p className="text-sm text-muted-foreground">Claude opens YouTube Studio in {browser} and reads it.</p>
          <Button disabled={!board || running || refresh.isPending} onClick={() => refresh.mutate()}>
            {running && <Spinner />} Read it now
          </Button>
          {task && running && <p className="text-xs text-muted-foreground">{task.step || "Starting"}</p>}
          {task?.status === "failed" && task.error && (
            <Alert variant="destructive"><AlertDescription>{task.error}</AlertDescription></Alert>
          )}
        </section>
        <ReadYourself />
      </DialogContent>
    </Dialog>
  );
}
