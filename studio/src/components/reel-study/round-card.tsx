import { Check, X } from "lucide-react";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { ScrollArea, ScrollBar } from "@/components/ui/scroll-area";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { EntryLink, Lead, ResultBadge, clock, fixed, span, text } from "@/components/reel-study/format";
import type { StudyCandidate, StudyClaim, StudyRound } from "@/lib/api/types";

const ROLES: Record<string, string> = { book: "with the rulebook", twin: "without it", judge: "judge", briefer: "note-taker" };
const CAME_TRUE: Record<string, string> = { yes: "Yes", no: "No", cannot_tell: "Can't tell" };

function Line({ label, value }: { label: string; value: React.ReactNode }) {
  if (value == null || value === "") return null;
  return (
    <p className="text-sm">
      <span className="text-muted-foreground">{label}: </span>
      {value}
    </p>
  );
}

function Shots({ shots }: { shots: StudyRound["shots"] }) {
  if (!shots.length) return null;
  return (
    <ScrollArea className="w-full">
      <div className="flex gap-2 pb-3">
        {shots.map((s) => (
          <Dialog key={s.url}>
            <DialogTrigger className="shrink-0 cursor-zoom-in text-center" aria-label={`Screenshot at ${clock(s.t)}`}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={s.url} alt="" loading="lazy" className="h-28 rounded-md border" />
              <span className="text-xs text-muted-foreground">{clock(s.t)}</span>
            </DialogTrigger>
            <DialogContent className="w-auto max-w-[min(90vw,520px)]">
              <DialogTitle>Screenshot at {clock(s.t)}</DialogTitle>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={s.url} alt={`Screenshot at ${clock(s.t)}`} className="max-h-[75vh] rounded-md" />
            </DialogContent>
          </Dialog>
        ))}
      </div>
      <ScrollBar orientation="horizontal" />
    </ScrollArea>
  );
}

function Candidate({ c }: { c: StudyCandidate }) {
  return (
    <div className="space-y-1 rounded-lg border p-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="outline">{c.confidence ?? "—"}% sure</Badge>
        {c.job && <Badge variant="secondary">{c.job}</Badge>}
        {c.ends_right && (
          <Badge variant="outline" className="gap-1">
            <Check className="size-3" /> ending right
          </Badge>
        )}
        <span className="ml-auto text-sm font-medium tabular-nums">{fixed(c.total)}</span>
      </div>
      <p className="text-sm">{text(c.said)}</p>
      <Line label="Shown" value={c.shown} />
      <Line label="On screen" value={c.on_screen_text} />
      <Line label="Change" value={c.change} />
      <p className="text-xs text-muted-foreground tabular-nums">
        Job {fixed(c.s_job)} · Shape {fixed(c.s_shape)} · Picture {fixed(c.s_picture)} · Topic {fixed(c.s_topic)}
      </p>
      {c.note && <p className="text-xs text-muted-foreground">Judge: {c.note}</p>}
    </div>
  );
}

function Guesser({ title, list }: { title: string; list: StudyCandidate[] }) {
  const sorted = [...list].sort((a, b) => b.confidence - a.confidence);
  return (
    <div className="space-y-2">
      <h4 className="text-sm font-medium">{title}</h4>
      {sorted.length ? sorted.map((c) => <Candidate key={c.idx} c={c} />) : <p className="text-sm text-muted-foreground">No guesses yet.</p>}
    </div>
  );
}

function Claims({ claims }: { claims: StudyClaim[] }) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Belief</TableHead>
          <TableHead>Its claim</TableHead>
          <TableHead>Came true</TableHead>
          <TableHead>Result</TableHead>
          <TableHead>Why</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {claims.map((c, i) => (
          <TableRow key={i}>
            <TableCell className="align-top"><EntryLink id={c.entry_id} /></TableCell>
            <TableCell className="max-w-72 align-top whitespace-normal">
              {text(c.claim)}
              <div className="mt-1 flex flex-wrap gap-1">
                {c.follows && <Badge variant="outline">followed</Badge>}
                {c.inverted && <Badge variant="outline">inverted</Badge>}
                {c.twin_had_it && <Badge variant="outline">plain Claude had it</Badge>}
              </div>
            </TableCell>
            <TableCell className="align-top">{CAME_TRUE[c.came_true ?? ""] ?? text(c.came_true)}</TableCell>
            <TableCell className="align-top"><ResultBadge result={c.result} /></TableCell>
            <TableCell className="max-w-80 align-top whitespace-normal text-muted-foreground">{text(c.why)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

function Surprise({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return (
    <div>
      <h5 className="text-sm font-medium">{title}</h5>
      <ul className="list-disc pl-5 text-sm text-muted-foreground">
        {items.map((s, i) => <li key={i}>{s}</li>)}
      </ul>
    </div>
  );
}

function Pre({ children }: { children: string | null }) {
  return <p className="text-sm whitespace-pre-wrap">{children || "—"}</p>;
}

/** One round of a played reel: what was said, what each guesser thought, how it was judged. */
export function RoundCard({ round: r }: { round: StudyRound }) {
  const s = r.surprises;
  const surprised = s.both_missed.length + s.only_book.length + s.only_twin.length > 0;
  const audits = r.audits ?? [];
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          Round {r.round} · {span(r.t0, r.t1)}
          {r.is_hook && <Badge>Hook</Badge>}
          {!r.scored && <Badge variant="outline">not scored yet</Badge>}
          <span className="ml-auto text-sm font-normal tabular-nums">
            Book {fixed(r.book_expected)} vs plain Claude {fixed(r.twin_expected)} · <Lead value={r.lead} />
          </span>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-5">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h4 className="text-sm font-medium">What was really said</h4>
            {r.actual_job && <Badge variant="secondary">{r.actual_job}</Badge>}
          </div>
          <p className="text-sm">{text(r.actual_said)}</p>
          {r.actual_summary && <p className="text-sm text-muted-foreground">{r.actual_summary}</p>}
        </div>
        <Shots shots={r.shots} />
        <div className="grid gap-4 lg:grid-cols-2">
          <Guesser title="Book guesser (with the rulebook)" list={r.candidates.book} />
          <Guesser title="Plain Claude" list={r.candidates.twin} />
        </div>
        {r.claims.length > 0 && (
          <div className="space-y-2">
            <h4 className="text-sm font-medium">Claims from the rulebook</h4>
            <Claims claims={r.claims} />
          </div>
        )}
        {surprised && (
          <div className="grid gap-4 sm:grid-cols-3">
            <Surprise title="Both missed" items={s.both_missed} />
            <Surprise title="Only the book saw" items={s.only_book} />
            <Surprise title="Only plain Claude saw" items={s.only_twin} />
          </div>
        )}
        <Accordion>
          {r.notes && (
            <AccordionItem value="notes">
              <AccordionTrigger>What the guessers were told</AccordionTrigger>
              <AccordionContent><Pre>{r.notes}</Pre></AccordionContent>
            </AccordionItem>
          )}
          <AccordionItem value="book">
            <AccordionTrigger>Book’s reasoning</AccordionTrigger>
            <AccordionContent><Pre>{r.book_reasoning}</Pre></AccordionContent>
          </AccordionItem>
          <AccordionItem value="twin">
            <AccordionTrigger>Plain Claude’s reasoning</AccordionTrigger>
            <AccordionContent><Pre>{r.twin_reasoning}</Pre></AccordionContent>
          </AccordionItem>
          <AccordionItem value="audit">
            <AccordionTrigger>Fair-play check</AccordionTrigger>
            <AccordionContent className="space-y-1 text-sm">
              {audits.map((a) =>
                a.outside?.length ? (
                  <p key={a.role} className="flex items-center gap-1 text-destructive">
                    <X className="size-4" /> {ROLES[a.role] ?? a.role}: looked outside its folder: {a.outside.join(", ")}
                  </p>
                ) : (
                  <p key={a.role}>
                    {ROLES[a.role] ?? a.role}: read {a.files_read} file{a.files_read === 1 ? "" : "s"}, all inside its folder
                  </p>
                ),
              )}
              <p className="text-muted-foreground">
                Locked {text(r.locked_at)} · {r.sealed_when_locked ? "sealed when locked" : "not sealed when locked"} · book {r.book_sha?.slice(0, 8) ?? "—"} · plain Claude {r.twin_sha?.slice(0, 8) ?? "—"}
              </p>
            </AccordionContent>
          </AccordionItem>
        </Accordion>
      </CardContent>
    </Card>
  );
}
