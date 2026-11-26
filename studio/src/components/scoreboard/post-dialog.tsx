import { useState } from "react";
import { Button } from "@/components/ui/button";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { OptionSelect } from "@/components/library/option-select";
import { FORMATS, MECHANICS, int } from "@/components/scoreboard/format";
import { useCreatePost, useDeletePost, useUpdatePost } from "@/features/scoreboard/hooks";
import type { Board, BoardPost, PostInput } from "@/features/scoreboard/types";
import { humanize } from "@/lib/format";

interface Form {
  title: string;
  story: string;
  job: string;
  format: string;
  mechanic: string;
  before: string;
  posted_at: string;
  ig: string;
  yt_pick: string;
  yt_text: string;
  notes: string;
}

const FROM_STORY = "__from_story";

function initial(p: BoardPost | null): Form {
  const set = p?.before_test_set;
  return {
    title: p?.title ?? "",
    story: p?.story?.id ?? "none",
    job: p?.job ?? "",
    format: p && p.format_from === "post" ? p.format : FROM_STORY,
    mechanic: p?.mechanic && p.mechanic !== "none" ? p.mechanic : p?.mechanic === "none" ? "none" : FROM_STORY,
    before: set === true ? "yes" : set === false ? "no" : "date",
    posted_at: (p?.posted_at ?? "").slice(0, 16),
    ig: p?.instagram.url ?? "",
    yt_pick: p?.youtube_id ?? "none",
    yt_text: "",
    notes: p?.notes ?? "",
  };
}

/** Only the fields that differ from the post as it was (null clears). */
function diff(a: Form, b: Form, create: boolean): PostInput {
  const out: PostInput = {};
  const on = <K extends keyof Form>(k: K) => create || a[k] !== b[k];
  if (on("title")) out.title = a.title.trim();
  if (on("story")) out.story = a.story === "none" ? null : a.story;
  if (on("job")) out.job = a.job.trim() || null;
  if (on("format")) out.format = a.format === FROM_STORY ? null : a.format;
  if (on("mechanic")) out.mechanic = a.mechanic === FROM_STORY ? null : a.mechanic;
  if (on("before")) out.before_test = a.before === "yes" ? true : a.before === "no" ? false : null;
  if (on("posted_at")) out.posted_at = a.posted_at || null;
  if (on("ig")) out.instagram = { url: a.ig.trim() || null };
  const yt = a.yt_text.trim() || (a.yt_pick === "none" ? "" : a.yt_pick);
  if (create || a.yt_text !== b.yt_text || a.yt_pick !== b.yt_pick) out.youtube = { id: yt || null };
  if (on("notes")) out.notes = a.notes;
  return out;
}

function Row({ label, htmlFor, children }: { label: string; htmlFor?: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1">
      <Label htmlFor={htmlFor}>{label}</Label>
      {children}
    </div>
  );
}

interface Props {
  board: Board;
  /** The post to edit, or null for a new one. */
  post: BoardPost | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function PostDialog(props: Props) {
  // remount per post so the form starts from its values
  return <PostForm key={props.post?.id ?? "new"} {...props} />;
}

function PostForm({ board, post, open, onOpenChange }: Props) {
  const cid = board.channel.id;
  const create = useCreatePost(cid);
  const update = useUpdatePost(cid);
  const del = useDeletePost(cid);
  const [start] = useState(() => initial(post));
  const [f, setF] = useState<Form>(start);
  const [confirm, setConfirm] = useState(false);
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setF((s) => ({ ...s, [k]: v }));
  const busy = create.isPending || update.isPending;

  const storyFormat = board.stories.find((s) => s.id === f.story);
  const linked = new Map(board.youtube_videos.filter((v) => v.post && v.post !== post?.id).map((v) => [v.id, v.post]));
  const videos = [
    { value: "none", label: "None" },
    ...board.youtube_videos.map((v) => ({
      value: v.id,
      label: `${v.title} · ${v.length_s === null ? "?" : Math.round(v.length_s)}s · ${int(v.views)} views${linked.has(v.id) ? " (linked to another reel)" : ""}`,
    })),
  ];
  if (post?.youtube_id && !videos.some((v) => v.value === post.youtube_id)) videos.push({ value: post.youtube_id, label: post.youtube_id });

  const body = diff(f, start, !post);
  const changed = Object.keys(body).length > 0;
  const save = () => {
    const done = { onSuccess: () => onOpenChange(false) };
    if (post) update.mutate({ pid: post.id, body }, done);
    else create.mutate(body, done);
  };

  return (
    <>
      <Dialog open={open} onOpenChange={onOpenChange}>
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-xl">
          <DialogHeader>
            <DialogTitle>{post ? "Edit reel" : "New reel"}</DialogTitle>
            <DialogDescription>Link a reel to its story, its Instagram post and its YouTube video.</DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            <Row label="Title" htmlFor="post-title">
              <Input id="post-title" value={f.title} onChange={(e) => set("title", e.target.value)} maxLength={120} />
            </Row>
            <div className="grid gap-3 sm:grid-cols-2">
              <Row label="Story">
                <OptionSelect
                  className="w-full"
                  value={f.story}
                  onValueChange={(v) => set("story", v)}
                  items={[{ value: "none", label: "No story" }, ...board.stories.map((s) => ({ value: s.id, label: s.title }))]}
                />
              </Row>
              <Row label="Older job" htmlFor="post-job">
                <Input id="post-job" placeholder="lucknow-series-p1" value={f.job} onChange={(e) => set("job", e.target.value)} />
              </Row>
              <Row label="Format">
                <OptionSelect
                  className="w-full"
                  value={f.format}
                  onValueChange={(v) => set("format", v)}
                  items={[
                    { value: FROM_STORY, label: storyFormat ? `From the story (${humanize(storyFormat.format)})` : "From the story" },
                    ...FORMATS.map((x) => ({ value: x, label: humanize(x) })),
                  ]}
                />
              </Row>
              <Row label="Mechanic">
                <OptionSelect
                  className="w-full"
                  value={f.mechanic}
                  onValueChange={(v) => set("mechanic", v)}
                  items={[{ value: FROM_STORY, label: "From the story" }, ...MECHANICS]}
                />
              </Row>
              <Row label="Before the test">
                <OptionSelect
                  className="w-full"
                  value={f.before}
                  onValueChange={(v) => set("before", v)}
                  items={[
                    { value: "date", label: "By date" },
                    { value: "yes", label: "Yes" },
                    { value: "no", label: "No" },
                  ]}
                />
              </Row>
              <Row label="Posted at" htmlFor="post-at">
                <Input id="post-at" type="datetime-local" value={f.posted_at} onChange={(e) => set("posted_at", e.target.value)} />
              </Row>
            </div>
            <Row label="Instagram link" htmlFor="post-ig">
              <Input id="post-ig" placeholder="https://www.instagram.com/reel/…" value={f.ig} onChange={(e) => set("ig", e.target.value)} />
            </Row>
            <div className="grid gap-3 sm:grid-cols-2">
              <Row label="YouTube video">
                <OptionSelect className="w-full" value={f.yt_pick} onValueChange={(v) => set("yt_pick", v)} items={videos} />
              </Row>
              <Row label="Or a pasted link or id" htmlFor="post-yt">
                <Input id="post-yt" placeholder="youtube.com/shorts/…" value={f.yt_text} onChange={(e) => set("yt_text", e.target.value)} />
              </Row>
            </div>
            <Row label="Notes" htmlFor="post-notes">
              <Textarea id="post-notes" rows={3} value={f.notes} onChange={(e) => set("notes", e.target.value)} maxLength={1000} />
            </Row>
          </div>
          <DialogFooter className="sm:justify-between">
            {post ? (
              <Button variant="destructive" onClick={() => setConfirm(true)}>Delete</Button>
            ) : (
              <span />
            )}
            <div className="flex gap-2">
              <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
              <Button disabled={busy || !f.title.trim() || !changed} onClick={save}>{post ? "Save" : "Add reel"}</Button>
            </div>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      {post && (
        <AlertDialog open={confirm} onOpenChange={setConfirm}>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>Delete {post.title}?</AlertDialogTitle>
              <AlertDialogDescription>Its Instagram readings stay but are no longer linked.</AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Keep it</AlertDialogCancel>
              <AlertDialogAction
                variant="destructive"
                onClick={() => del.mutate(post.id, { onSuccess: () => onOpenChange(false) })}
              >
                Delete
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      )}
    </>
  );
}
