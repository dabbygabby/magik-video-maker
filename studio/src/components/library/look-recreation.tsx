import { useState } from "react";
import { Check, Maximize2, Plus, Wand2 } from "lucide-react";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Spinner } from "@/components/ui/spinner";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useApproveRecreation, useLookRecreation, useRecreateLook } from "@/features/library/mutations";
import type { LibraryItem, LookRecreation as Recreation, RecreationCheck, RecreationRegion, RecreationRound, Task } from "@/lib/api/types";
import { ImageDialog } from "./image-dialog";
import { PaletteSwatches } from "./palette-swatches";
import { RedrawDialog } from "./redraw-dialog";

function Heading({ children }: { children: React.ReactNode }) {
  return <h4 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{children}</h4>;
}

function List({ title, items, ordered }: { title: string; items: string[]; ordered?: boolean }) {
  if (items.length === 0) return null;
  const Tag = ordered ? "ol" : "ul";
  return (
    <div className="space-y-1">
      <Heading>{title}</Heading>
      <Tag className={`space-y-1 pl-5 text-sm ${ordered ? "list-decimal" : "list-disc"}`}>
        {items.map((text, i) => (
          <li key={i}>{text}</li>
        ))}
      </Tag>
    </div>
  );
}

const humanize = (id: string) => {
  const t = id.replace(/[-_]+/g, " ").trim();
  return t.charAt(0).toUpperCase() + t.slice(1);
};

/** What each failing checklist item means, in the creator's words. */
const CHECK_LABELS: Record<string, string> = {
  sharp_corners: "Sharp corners",
  stiff: "Too stiff",
  expression: "Expression off",
  invented: "Invented details",
  simplified: "Over-simplified",
  proportions: "Proportions off",
  gaps: "Gaps missing",
};
const checkLabel = (item: string) => CHECK_LABELS[item] ?? humanize(item);

/** The critic's checklist: failures as highlighted badges with their note, passes as subtle check badges. */
function Checklist({ checks }: { checks?: RecreationCheck[] }) {
  if (!checks?.length) return null;
  const failed = checks.filter((c) => !c.ok);
  const passed = checks.filter((c) => c.ok);
  return (
    <div className="space-y-1.5">
      {failed.length > 0 && (
        <ul className="space-y-1">
          {failed.map((c) => (
            <li key={c.item} className="text-xs">
              <Badge variant="destructive">{checkLabel(c.item)}</Badge>
              {c.note && <span className="ml-1.5 text-muted-foreground">{c.note}</span>}
            </li>
          ))}
        </ul>
      )}
      {passed.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {passed.map((c) => (
            <Badge key={c.item} variant="outline" className="text-muted-foreground">
              <Check /> {checkLabel(c.item)}
            </Badge>
          ))}
        </div>
      )}
    </div>
  );
}

/** The reference | recreation image (or where it differs), with a button that opens it large. */
function CompareImage({ round }: { round: RecreationRound }) {
  const [open, setOpen] = useState(false);
  const [view, setView] = useState("compare");
  const showDiff = view === "diff" && !!round.diff;
  const src = showDiff && round.diff ? round.diff : round.compare;
  return (
    <div className="space-y-1">
      {round.diff && (
        <Tabs value={view} onValueChange={(v) => setView(String(v))}>
          <TabsList>
            <TabsTrigger value="compare">Side by side</TabsTrigger>
            <TabsTrigger value="diff">Where it differs</TabsTrigger>
          </TabsList>
        </Tabs>
      )}
      <div className="grid grid-cols-2 text-xs text-muted-foreground">
        <span>{showDiff ? "Red where it differs most" : "Original"}</span>
        <span className="flex items-center justify-between">
          {showDiff ? "" : "Recreation"}
          <Button variant="ghost" size="icon-xs" aria-label="Open large" onClick={() => setOpen(true)}>
            <Maximize2 />
          </Button>
        </span>
      </div>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={src} alt={showDiff ? "Where the recreation differs" : "Original (left) and recreation (right)"} className="w-full rounded-md border bg-muted" />
      <ImageDialog srcs={[src]} title="Original and recreation" open={open} onOpenChange={setOpen} />
    </div>
  );
}

/** One refined part: the two close-ups, its score, failed checks and what is still off. */
function RegionCard({ region }: { region: RecreationRegion }) {
  const [open, setOpen] = useState(false);
  const [all, setAll] = useState(false);
  const diffs = region.differences ?? [];
  const shown = all ? diffs : diffs.slice(0, 3);
  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle>{humanize(region.id)}</CardTitle>
        <CardDescription>{region.what}</CardDescription>
        <CardAction className="flex items-center gap-1.5">
          {region.score === null ? (
            <Badge variant="outline">check failed</Badge>
          ) : (
            <>
              {region.before != null && <span className="text-xs text-muted-foreground">was {region.before}</span>}
              <Badge variant="secondary">{region.score} / 10</Badge>
            </>
          )}
        </CardAction>
      </CardHeader>
      <CardContent className="space-y-3">
        <button type="button" className="grid w-full cursor-zoom-in grid-cols-2 gap-2 text-left" onClick={() => setOpen(true)}>
          {[
            ["Original", region.reference],
            ["Ours", region.ours],
          ].map(([label, src]) => (
            <span key={label} className="space-y-1">
              <span className="block text-xs text-muted-foreground">{label}</span>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={src} alt={`${label}: ${region.what}`} className="w-full rounded-md border bg-muted" />
            </span>
          ))}
        </button>
        <ImageDialog srcs={[region.reference, region.ours]} title={`${humanize(region.id)}: original and ours`} open={open} onOpenChange={setOpen} />
        <Checklist checks={region.checklist} />
        {diffs.length > 0 && (
          <div className="space-y-1">
            <ul className="list-disc space-y-0.5 pl-5 text-xs text-muted-foreground">
              {shown.map((d, i) => (
                <li key={i}>{d}</li>
              ))}
            </ul>
            {diffs.length > 3 && (
              <Button variant="link" size="xs" className="h-auto p-0" onClick={() => setAll(!all)}>
                {all ? "Show fewer" : `Show all ${diffs.length}`}
              </Button>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function RoundView({ round }: { round: RecreationRound }) {
  const regions = round.regions ?? [];
  return (
    <div className="space-y-4">
      <CompareImage round={round} />
      {regions.length > 0 && (
        <div className="@container space-y-2">
          <Heading>Close-ups</Heading>
          <div className="grid gap-3 @lg:grid-cols-2">
            {regions.map((r) => (
              <RegionCard key={r.id} region={r} />
            ))}
          </div>
        </div>
      )}
      {round.overall === null ? (
        <p className="text-sm text-muted-foreground">The comparison failed for this round.</p>
      ) : (
        <>
          <Badge variant={round.verdict === "off" ? "destructive" : "secondary"} className="h-6 px-2.5 text-sm">
            {round.overall} / 10 · {round.verdict}
          </Badge>
          <Checklist checks={round.checklist} />
          <div className="space-y-2">
            {round.scores.map((s) => (
              <div key={s.layer} className="space-y-0.5">
                <Progress value={s.score * 10} className="gap-1">
                  <span className="text-sm capitalize">{s.layer}</span>
                  <span className="ml-auto text-sm tabular-nums">{s.score}</span>
                </Progress>
                <p className="text-xs text-muted-foreground">{s.note}</p>
              </div>
            ))}
          </div>
          <List title="Still off" items={round.differences} ordered />
          <List title="Already matching" items={round.keep} />
        </>
      )}
      {round.note && <p className="text-sm">Your note: {round.note}</p>}
      {round.notes && <p className="text-sm text-muted-foreground">{round.notes}</p>}
    </div>
  );
}

const LAYER_TITLES: Record<string, string> = { line: "Line and corners", attitude: "Pose and attitude" };

function Findings({ rec }: { rec: Recreation }) {
  return (
    <Accordion>
      <AccordionItem value="findings">
        <AccordionTrigger>What Claude sees in this look</AccordionTrigger>
        <AccordionContent className="space-y-3">
          {rec.summary && <p className="text-sm">{rec.summary}</p>}
          {rec.why && <p className="text-sm text-muted-foreground">Recreated screenshot: {rec.why}</p>}
          <List title="Must capture" items={rec.must_capture} />
          <List title="Not in this look" items={rec.absent ?? []} />
          <PaletteSwatches colors={rec.palette} size="md" />
          {rec.layers.map((l) => (
            <List key={l.name} title={LAYER_TITLES[l.name] ?? humanize(l.name)} items={l.findings} />
          ))}
        </AccordionContent>
      </AccordionItem>
    </Accordion>
  );
}

interface Props {
  item: LibraryItem;
  /** The running look task, if any. */
  running?: Task;
}

/** A draft look learned by recreating one reference screenshot: every round next to the original, then approve one or ask for another. */
export function LookRecreation({ item, running }: Props) {
  const recreating = running?.action === "recreate_look";
  const { data: rec } = useLookRecreation(item.id, true, recreating);
  const recreate = useRecreateLook();
  const approve = useApproveRecreation();
  const [tab, setTab] = useState<string | null>(null);
  const [noteOpen, setNoteOpen] = useState(false);
  const busy = !!running || recreate.isPending || approve.isPending;

  const rounds = rec?.rounds ?? [];
  const open = tab ?? String(rec?.best_round ?? rounds[rounds.length - 1]?.n ?? "");
  const openRound = Number(open);

  return (
    <div className="space-y-4">
      {recreating && (
        <Alert>
          <Spinner />
          <AlertTitle>{running.label}…</AlertTitle>
          <AlertDescription>{running.step || "Queued"}</AlertDescription>
        </Alert>
      )}

      {rec?.stage === "none" && !recreating && (
        <Alert>
          <Wand2 />
          <AlertTitle>Learn this look from a screenshot</AlertTitle>
          <AlertDescription>
            Claude redraws one of your screenshots and compares it with the original, up to 3 rounds, so the look is learned from the picture, not from a
            description. About 10-15 minutes.
            <div className="mt-2">
              <Button size="sm" disabled={busy} onClick={() => recreate.mutate({ id: item.id, note: null })}>
                <Wand2 /> Recreate a screenshot
              </Button>
            </div>
          </AlertDescription>
        </Alert>
      )}

      {rec?.stage === "approved" && (
        <Alert>
          <Check />
          <AlertTitle>Round {rec.approved_round} approved</AlertTitle>
          <AlertDescription>
            Next, the look’s kit (characters, backgrounds, titles, effects) is pulled out of this drawing; that step is being built.
          </AlertDescription>
        </Alert>
      )}

      {rec && rounds.length > 0 && (
        <>
          <Tabs value={open} onValueChange={(v) => setTab(String(v))}>
            <TabsList>
              {rounds.map((r) => (
                <TabsTrigger key={r.n} value={String(r.n)}>
                  Round {r.n} · {r.kind === "detail" ? "details" : "layout"}
                  {r.n === rec.best_round && " · best"}
                  {r.n === rec.approved_round && <Check />}
                </TabsTrigger>
              ))}
            </TabsList>
            {rounds.map((r) => (
              <TabsContent key={r.n} value={String(r.n)} className="pt-3">
                <RoundView round={r} />
              </TabsContent>
            ))}
          </Tabs>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" disabled={busy || rec.approved_round === openRound} onClick={() => approve.mutate({ id: item.id, round: openRound })}>
              <Check /> Use round {openRound}
            </Button>
            <Button size="sm" variant="outline" disabled={busy} onClick={() => setNoteOpen(true)}>
              <Plus /> Another round
            </Button>
          </div>
          <RedrawDialog item={item} recreate open={noteOpen} onOpenChange={setNoteOpen} />
          <Findings rec={rec} />
        </>
      )}
    </div>
  );
}
