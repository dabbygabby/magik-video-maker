import { useState } from "react";
import { Send } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { OptionSelect } from "@/components/library/option-select";
import { useMarkPosted, useStoryPosts, useUnlinkPost } from "@/features/scoreboard/hooks";
import type { StoryPostsView } from "@/features/scoreboard/types";

const NONE = "none";
const LIKELY = 0.72;

function today(): string {
  const d = new Date();
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

export function MarkPostedButton({ storyId }: { storyId: string }) {
  const [open, setOpen] = useState(false);
  const { data } = useStoryPosts(storyId);
  const count = data?.posts.length ?? 0;
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button variant="outline" size="sm" />}>
        <Send />
        {count === 0 ? "Mark posted" : "Posted"}
        {count > 1 && <Badge variant="secondary">· {count}</Badge>}
      </DialogTrigger>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Mark this reel posted</DialogTitle>
          <DialogDescription>Links the reel to the scoreboard, so its numbers count for this story and its template.</DialogDescription>
        </DialogHeader>
        {data ? <PostedForm key={open ? "open" : "closed"} storyId={storyId} view={data} /> : null}
      </DialogContent>
    </Dialog>
  );
}

function PostedForm({ storyId, view }: { storyId: string; view: StoryPostsView }) {
  const mark = useMarkPosted(storyId);
  const unlink = useUnlinkPost(storyId);
  const [channel, setChannel] = useState<string>(view.channels[0]?.id ?? "");
  const [ig, setIg] = useState("");
  const [yt, setYt] = useState("");
  // adding a second link to a reel already marked posted keeps its date
  const [date, setDate] = useState(() => view.posts.find((p) => p.posted_at)?.posted_at?.slice(0, 10) ?? today());
  const [post, setPost] = useState(NONE);
  const needChannel = view.story.channel === null;

  const candidates = [
    { value: NONE, label: "Find it by the link, or add a new post" },
    ...view.candidates.map((c) => ({
      value: c.id,
      label: `${c.title ?? c.id} · ${c.posted_at ? c.posted_at.slice(0, 10) : "no date"}${c.score >= LIKELY ? " (likely)" : ""}`,
    })),
  ];

  const submit = () => {
    mark.mutate({
      ...(needChannel ? { channel } : {}),
      post: post === NONE ? null : post,
      instagram_url: ig.trim() || null,
      youtube: yt.trim() || null,
      posted_at: date || null,
    });
  };

  return (
    <div className="space-y-4">
      {view.story.archived && (
        <p className="text-sm text-muted-foreground">This story is archived (removed from work/ on 28 Nov); its words are kept.</p>
      )}
      {view.posts.length > 0 && (
        <ul className="space-y-2">
          {view.posts.map((p) => (
            <li key={`${p.channel}/${p.id}`} className="flex items-center justify-between gap-2 rounded-md border p-2 text-sm">
              <div className="min-w-0 space-y-0.5">
                <div className="truncate font-medium">{p.title}</div>
                <div className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
                  <span>{p.channel}</span>
                  <span>{p.posted_at ? p.posted_at.slice(0, 10) : "no date"}</span>
                  {p.instagram.url && (
                    <a className="underline" href={p.instagram.url} target="_blank" rel="noreferrer">Instagram</a>
                  )}
                  {p.youtube.id && (
                    <a className="underline" href={`https://youtube.com/shorts/${p.youtube.id}`} target="_blank" rel="noreferrer">YouTube</a>
                  )}
                </div>
              </div>
              <Button
                variant="ghost"
                size="sm"
                disabled={unlink.isPending}
                onClick={() => unlink.mutate({ channel: p.channel, pid: p.id })}
              >
                Unlink
              </Button>
            </li>
          ))}
        </ul>
      )}
      <div className="space-y-3">
        {needChannel && (
          <div className="space-y-1">
            <Label>Channel</Label>
            <OptionSelect
              className="w-full"
              value={channel}
              onValueChange={setChannel}
              items={view.channels.map((c) => ({ value: c.id, label: c.name }))}
            />
          </div>
        )}
        <div className="space-y-1">
          <Label htmlFor="mp-ig">Instagram reel link</Label>
          <Input id="mp-ig" value={ig} onChange={(e) => setIg(e.target.value)} placeholder="https://www.instagram.com/reel/..." />
        </div>
        <div className="space-y-1">
          <Label htmlFor="mp-yt">YouTube link or id</Label>
          <Input id="mp-yt" value={yt} onChange={(e) => setYt(e.target.value)} placeholder="https://youtube.com/shorts/..." />
        </div>
        <div className="space-y-1">
          <Label htmlFor="mp-date">Posted on</Label>
          <Input id="mp-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        </div>
        <div className="space-y-1">
          <Label>Which post is it?</Label>
          <OptionSelect className="w-full" value={post} onValueChange={setPost} items={candidates} />
        </div>
      </div>
      {mark.error && (
        <Alert variant="destructive">
          <AlertDescription>{mark.error.message}</AlertDescription>
        </Alert>
      )}
      <div className="flex justify-end">
        <Button onClick={submit} disabled={mark.isPending || (needChannel && !channel)}>
          Mark posted
        </Button>
      </div>
    </div>
  );
}
