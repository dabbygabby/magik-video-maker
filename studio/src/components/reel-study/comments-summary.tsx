import { Fragment } from "react";
import { COMMENT_WHY_LABELS, COMMENT_WHY_ORDER, type CommentsFile } from "@/features/reel-study/finder-types";
import { relativeTime } from "@/lib/format";

/** Why people commented on a reel: the summary, the shares by reason, what they ask for and the top comments. */
export function CommentsSummary({ data }: { data: CommentsFile }) {
  const byId = new Map(data.comments.map((c) => [c.id, c]));
  const rows = COMMENT_WHY_ORDER.filter((w) => (data.why_counts[w] ?? 0) > 0).sort(
    (a, b) => (data.why_counts[b] ?? 0) - (data.why_counts[a] ?? 0),
  );
  return (
    <div className="space-y-4 text-sm">
      <p className="text-xs text-muted-foreground">
        {data.count} top comments · read {relativeTime(data.fetched_at)}
      </p>
      {data.summary && <p>{data.summary}</p>}
      {rows.length > 0 && (
        <div className="space-y-1.5">
          {rows.map((w) => {
            const share = data.why_share[w] ?? 0;
            return (
              <div key={w} className="grid grid-cols-[14rem_1fr_6rem] items-center gap-3">
                <span>{COMMENT_WHY_LABELS[w]}</span>
                <div className="h-1.5 rounded-full bg-muted">
                  <div className="h-full rounded-full bg-primary" style={{ width: `${Math.round(share * 100)}%` }} />
                </div>
                <span className="text-right tabular-nums text-muted-foreground">
                  {Math.round(share * 100)}% · {data.why_counts[w]}
                </span>
              </div>
            );
          })}
        </div>
      )}
      {data.asks?.length > 0 && (
        <div className="space-y-1">
          <h3 className="font-medium">Viewers ask for</h3>
          <ul className="list-disc space-y-0.5 pl-5 text-muted-foreground">
            {data.asks.map((a, i) => <li key={i}>{a}</li>)}
          </ul>
        </div>
      )}
      {rows.map((w) => {
        const items = (data.top[w] ?? []).map((id) => byId.get(id)).filter((c) => !!c).slice(0, 3);
        if (!items.length) return null;
        return (
          <Fragment key={w}>
            <div className="space-y-1.5">
              <h3 className="font-medium">{COMMENT_WHY_LABELS[w]}</h3>
              {items.map((c) => (
                <blockquote key={c.id} className="border-l-2 pl-3 text-muted-foreground">
                  “{c.text}” <span className="tabular-nums">♥ {c.likes.toLocaleString("en-US")}</span>
                </blockquote>
              ))}
            </div>
          </Fragment>
        );
      })}
    </div>
  );
}
