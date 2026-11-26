import { DASH, clock, int, pct } from "@/components/scoreboard/format";
import type { BoardPost, Num } from "@/features/scoreboard/types";
import { relativeTime } from "@/lib/format";

const day = (iso: string) => iso.slice(0, 16).replace("T", " ");
const cell = (v: Num) => int(v);

function Block({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1">
      <h4 className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">{title}</h4>
      {children}
    </div>
  );
}

export function ReelDetails({ post }: { post: BoardPost }) {
  const ig = post.ig;
  return (
    <div className="grid gap-4 py-2 text-sm md:grid-cols-2">
      {(post.caption || post.pinned_comment) && (
        <Block title="Posted with">
          {post.caption && <p className="whitespace-pre-line"><span className="text-muted-foreground">Caption: </span>{post.caption}</p>}
          {post.pinned_comment && <p><span className="text-muted-foreground">Pinned comment: </span>{post.pinned_comment}</p>}
        </Block>
      )}
      <Block title="Instagram readings">
        {post.ig_history.length ? (
          <table className="w-full text-xs tabular-nums">
            <thead className="text-muted-foreground">
              <tr>
                {["Read", "Views", "Viewers", "Sends", "Comments", "Saves", "Reposts", "Follows", "Skip"].map((h) => (
                  <th key={h} className="px-1 text-left font-normal">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {post.ig_history.map((h) => (
                <tr key={h.read_id}>
                  <td className="px-1" title={h.recorded_at}>{relativeTime(h.recorded_at)}</td>
                  <td className="px-1">{cell(h.views)}</td>
                  <td className="px-1">{cell(h.viewers)}</td>
                  <td className="px-1">{cell(h.shares)}</td>
                  <td className="px-1">{cell(h.comments)}</td>
                  <td className="px-1">{cell(h.saves)}</td>
                  <td className="px-1">{cell(h.reposts)}</td>
                  <td className="px-1">{cell(h.follows)}</td>
                  <td className="px-1">{pct(h.skip_pct)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="text-muted-foreground">None</p>
        )}
      </Block>
      <Block title="YouTube readings">
        {post.yt_history.length ? (
          <table className="w-full text-xs tabular-nums">
            <thead className="text-muted-foreground">
              <tr>
                {["Read", "Views", "Shares", "Comments", "Likes", "Stayed"].map((h) => (
                  <th key={h} className="px-1 text-left font-normal">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {post.yt_history.map((h) => (
                <tr key={h.read_id}>
                  <td className="px-1" title={h.read_at}>{relativeTime(h.read_at)}</td>
                  <td className="px-1">{cell(h.views)}</td>
                  <td className="px-1">{cell(h.shares)}</td>
                  <td className="px-1">{cell(h.comments)}</td>
                  <td className="px-1">{cell(h.likes)}</td>
                  <td className="px-1">{pct(h.stayed_pct)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="text-muted-foreground">None</p>
        )}
      </Block>
      {ig && (
        <>
          <Block title="How long people watched">
            <p className="text-xs tabular-nums">
              {ig.curve.length ? ig.curve.map(([t, p]) => `${clock(t)} ${Math.round(p)}%`).join(", ") : DASH}
            </p>
            <p className="text-xs text-muted-foreground">Read {day(ig.recorded_at)}</p>
          </Block>
          <Block title="Who watched">
            <p className="text-xs">Followers: {pct(ig.followers_pct)}</p>
            <p className="text-xs">
              Top sources:{" "}
              {Object.entries(ig.sources).sort((a, b) => b[1] - a[1]).slice(0, 3).map(([k, v]) => `${k.replace(/_/g, " ")} ${v}%`).join(", ") || DASH}
            </p>
            <p className="text-xs">Age: {Object.entries(ig.age).map(([k, v]) => `${k} ${v}%`).join(", ") || DASH}</p>
          </Block>
          <Block title="Checks">
            {ig.checks.length ? (
              <ul className="space-y-0.5 text-xs">
                {ig.checks.map((c, i) => (
                  <li key={i} className={c.ok || c.instagram ? "text-muted-foreground" : "text-amber-700 dark:text-amber-400"}>
                    {c.ok ? "✓" : c.instagram ? "≠" : "✗"} {c.what}{c.detail ? `: ${c.detail}` : ""}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-xs text-muted-foreground">None</p>
            )}
          </Block>
        </>
      )}
      {post.notes && (
        <Block title="Notes"><p className="text-xs whitespace-pre-wrap">{post.notes}</p></Block>
      )}
    </div>
  );
}
