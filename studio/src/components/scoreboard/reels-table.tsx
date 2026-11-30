import { Fragment, useState } from "react";
import Link from "next/link";
import { ChevronDown, ChevronRight, Pencil, TriangleAlert } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { XBadge } from "@/components/scoreboard/x-badge";
import { useMakeTemplate } from "@/features/scoreboard/hooks";
import { Counted, DASH, int, pct, secs, youtubeUrl } from "@/components/scoreboard/format";
import { ReelDetails } from "@/components/scoreboard/reel-details";
import type { BoardPost, IgNow } from "@/features/scoreboard/types";
import { cn } from "cn";

function Cover({ post }: { post: BoardPost }) {
  const url = post.ig?.cover_url;
  return url ? (
    // eslint-disable-next-line @next/next/no-img-element
    <img src={url} alt={post.title} loading="lazy" className="aspect-[9/16] w-12 rounded object-cover" />
  ) : (
    <div className="aspect-[9/16] w-12 rounded bg-muted" />
  );
}

function Warning({ ig }: { ig: IgNow }) {
  if (!ig.checks_failed && !ig.conflicts.length) return null;
  const failed = ig.checks.filter((c) => !c.ok && !c.instagram);
  return (
    <Tooltip>
      <TooltipTrigger render={<span className="inline-flex text-amber-600" tabIndex={0} />}>
        <TriangleAlert className="size-4" />
      </TooltipTrigger>
      <TooltipContent className="max-w-sm space-y-1">
        {failed.map((c, i) => <p key={i}>{c.what}: {c.detail}</p>)}
        {ig.conflicts.map((c, i) => (
          <p key={`c${i}`}>{c.field}: read as {c.values.map(([v, n]) => `${v} (${n}x)`).join(" or ")}, kept {String(c.kept)}</p>
        ))}
      </TooltipContent>
    </Tooltip>
  );
}

function Skip({ ig }: { ig: IgNow | null }) {
  if (!ig || ig.skip_pct === null) return <>{DASH}</>;
  const l = ig.skip_label;
  return (
    <div>
      <div className="tabular-nums">{pct(ig.skip_pct)}</div>
      {l && (
        <div className={cn("text-xs", l === "lower" && "text-green-600", l === "higher" && "text-red-600", l === "typical" && "text-muted-foreground")}>
          {l === "lower" ? "lower ↓" : l === "higher" ? "higher ↑" : "typical"}
        </div>
      )}
    </div>
  );
}

function IgCells({ ig }: { ig: IgNow | null }) {
  if (!ig) return <TableCell colSpan={9} className="text-muted-foreground">No Instagram numbers yet</TableCell>;
  const visits = ig.profile_visits === null ? DASH : `${int(ig.profile_visits)} → ${int(ig.follows)}`;
  return (
    <>
      <TableCell className="text-right tabular-nums">
        {int(ig.viewers)}
        <div className="text-xs text-muted-foreground">{int(ig.views)} views</div>
      </TableCell>
      <TableCell className="text-right"><Skip ig={ig} /></TableCell>
      <TableCell className="text-right tabular-nums">
        {pct(ig.end_pct)}
        {ig.end_t !== null && <div className="text-xs text-muted-foreground">at {secs(ig.end_t)}</div>}
      </TableCell>
      <TableCell className="text-right tabular-nums">
        {secs(ig.avg_watch_s)}
        {ig.watched_pct !== null && <div className="text-xs text-muted-foreground">{pct(ig.watched_pct)}</div>}
      </TableCell>
      <TableCell className="text-right"><Counted value={ig.per_1k.sends} count={ig.shares} /></TableCell>
      <TableCell className="text-right"><Counted value={ig.per_1k.comments} count={ig.comments} /></TableCell>
      <TableCell className="text-right"><Counted value={ig.per_1k.saves} count={ig.saves} /></TableCell>
      <TableCell className="text-right"><Counted value={ig.per_1k.reposts} count={ig.reposts} /></TableCell>
      <TableCell className="text-right tabular-nums">{visits}</TableCell>
    </>
  );
}

function YtCells({ post }: { post: BoardPost }) {
  const yt = post.yt;
  if (!yt) return <TableCell colSpan={4} className="text-muted-foreground">{post.youtube_id ? "Not read yet" : DASH}</TableCell>;
  return (
    <>
      <TableCell className="text-right tabular-nums">{int(yt.views)}</TableCell>
      <TableCell className="text-right tabular-nums">{pct(yt.stayed_pct)}</TableCell>
      <TableCell className="text-right tabular-nums">{int(yt.shares)}</TableCell>
      <TableCell className="text-right tabular-nums">{int(yt.subs)}</TableCell>
    </>
  );
}

function UsualCell({ post, cid }: { post: BoardPost; cid: string }) {
  const make = useMakeTemplate(cid);
  const l = post.loop;
  return (
    <TableCell className="text-right" onClick={(e) => e.stopPropagation()}>
      <XBadge state={l.state} x={l.x} text={l.text} />
      {l.state === "winner" && (
        <div className="mt-1 text-xs">
          {l.own_template ? (
            <Link href={`/templates/${encodeURIComponent(l.own_template)}`} className="underline underline-offset-4">Template</Link>
          ) : (
            <Button
              variant="outline"
              size="xs"
              disabled={!l.link || make.isPending}
              title={l.link ? undefined : "This post has no public link to read the reel from"}
              onClick={() => make.mutate(post.id)}
            >
              Make it a template
            </Button>
          )}
        </div>
      )}
    </TableCell>
  );
}

interface Props {
  cid: string;
  posts: BoardPost[];
  onEdit: (p: BoardPost) => void;
}

export function ReelsTable({ cid, posts, onEdit }: Props) {
  const [open, setOpen] = useState<Set<string>>(new Set());
  const toggle = (id: string) =>
    setOpen((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id); else n.add(id);
      return n;
    });

  // a grid box keeps the wide table's width from stretching the page (it scrolls sideways instead)
  return (
    <div className="grid grid-cols-1">
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Reel</TableHead>
          <TableHead className="text-right">x usual</TableHead>
          <TableHead className="text-right">Viewers</TableHead>
          <TableHead className="text-right">Skip</TableHead>
          <TableHead className="text-right">Still watching at the end</TableHead>
          <TableHead className="text-right">Avg watch</TableHead>
          <TableHead className="text-right">Sends /1k</TableHead>
          <TableHead className="text-right">Comments /1k</TableHead>
          <TableHead className="text-right">Saves /1k</TableHead>
          <TableHead className="text-right">Reposts /1k</TableHead>
          <TableHead className="text-right">Visits → follows</TableHead>
          <TableHead className="text-right">YT views</TableHead>
          <TableHead className="text-right">YT stayed</TableHead>
          <TableHead className="text-right">YT shares</TableHead>
          <TableHead className="text-right">YT subs</TableHead>
          <TableHead className="w-10" />
        </TableRow>
      </TableHeader>
      <TableBody>
        {posts.map((p) => {
          const isOpen = open.has(p.id);
          return (
            <Fragment key={p.id}>
              <TableRow className="cursor-pointer align-top" onClick={() => toggle(p.id)}>
                <TableCell className="min-w-72">
                  <div className="flex gap-3">
                    <Cover post={p} />
                    <div className="min-w-0 space-y-1">
                      <div className="flex items-start gap-1.5 font-medium">
                        {isOpen ? <ChevronDown className="mt-0.5 size-4 shrink-0" /> : <ChevronRight className="mt-0.5 size-4 shrink-0" />}
                        <span>{p.title}</span>
                        {p.ig && <Warning ig={p.ig} />}
                      </div>
                      <div className="flex flex-wrap gap-1">
                        <Badge variant="secondary">{p.group_label}</Badge>
                        {p.before_test && <Badge variant="outline">Before the test</Badge>}
                      </div>
                      <div className="text-xs" onClick={(e) => e.stopPropagation()}>
                        {p.story ? (
                          <Link href={`/stories/${p.story.id}`} className="underline underline-offset-4">{p.story.title}</Link>
                        ) : p.job ? (
                          <span className="text-muted-foreground">{p.job}</span>
                        ) : null}
                        <span className="ml-2 space-x-2 text-muted-foreground">
                          {p.instagram.url && <a href={p.instagram.url} target="_blank" rel="noreferrer" className="underline underline-offset-4">Instagram</a>}
                          {p.youtube_id && <a href={youtubeUrl(p.youtube_id)} target="_blank" rel="noreferrer" className="underline underline-offset-4">YouTube</a>}
                        </span>
                      </div>
                    </div>
                  </div>
                </TableCell>
                <UsualCell post={p} cid={cid} />
                <IgCells ig={p.ig} />
                <YtCells post={p} />
                <TableCell>
                  <Button variant="ghost" size="icon-sm" aria-label={`Edit ${p.title}`} onClick={(e) => { e.stopPropagation(); onEdit(p); }}>
                    <Pencil />
                  </Button>
                </TableCell>
              </TableRow>
              {isOpen && (
                <TableRow className="bg-muted/30 hover:bg-muted/30">
                  <TableCell colSpan={16}><ReelDetails post={p} /></TableCell>
                </TableRow>
              )}
            </Fragment>
          );
        })}
      </TableBody>
    </Table>
    </div>
  );
}
