import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { CommentsSummary } from "@/components/reel-study/comments-summary";
import { useCandidateComments, useFetchCandidateComments } from "@/features/reel-study/finder-hooks";
import { COMMENT_WHY_LABELS, COMMENT_WHY_ORDER, type FinderCandidate } from "@/features/reel-study/finder-types";

const SHORT: Record<string, string> = { theory_or_question: "Theory", own_story: "Own story", tag_or_send: "Tagging" };

function topReasons(c: FinderCandidate): string {
  const s = c.comments_summary;
  if (!s || !s.count) return "";
  return COMMENT_WHY_ORDER.filter((w) => (s.why_counts[w] ?? 0) > 0)
    .sort((a, b) => s.why_counts[b] - s.why_counts[a])
    .slice(0, 3)
    .map((w) => `${SHORT[w] ?? COMMENT_WHY_LABELS[w].replace("Asking for a ", "").replace(/^./, (x) => x.toUpperCase())} ${Math.round((100 * s.why_counts[w]) / s.count)}%`)
    .join(" · ");
}

function Details({ cid, id, open, onClose }: { cid: string; id: string; open: boolean; onClose: () => void }) {
  const q = useCandidateComments(cid, id, open);
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader><DialogTitle>Why people commented</DialogTitle></DialogHeader>
        {q.isPending ? <Skeleton className="h-40 w-full" /> : q.isError ? (
          <p className="text-sm text-muted-foreground">No comments were kept for this reel.</p>
        ) : <CommentsSummary data={q.data} />}
      </DialogContent>
    </Dialog>
  );
}

export function ShortlistCommentsCell({ cid, cand }: { cid: string; cand: FinderCandidate }) {
  const fetchC = useFetchCandidateComments(cid);
  const [open, setOpen] = useState(false);
  if (cand.comments_state === "fetching") {
    return <span className="flex items-center gap-1.5 text-xs text-muted-foreground"><Spinner /> Reading…</span>;
  }
  if (cand.comments_state === "done") {
    return (
      <div className="space-y-1">
        <p className="text-xs">{topReasons(cand) || "Read"}</p>
        <Button variant="outline" size="xs" onClick={() => setOpen(true)}>Details</Button>
        <Details cid={cid} id={cand.id} open={open} onClose={() => setOpen(false)} />
      </div>
    );
  }
  if (cand.platform !== "youtube") return <span className="text-xs text-muted-foreground">—</span>;
  return (
    <Button variant="outline" size="xs" disabled={fetchC.isPending} onClick={() => fetchC.mutate(cand.id)}>
      {cand.comments_state === "failed" ? "Failed, try again" : "Read comments"}
    </Button>
  );
}
