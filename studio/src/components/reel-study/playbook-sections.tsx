import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { DASH, EntryBadge, EntryLink, ReelLink, count, isNum, percent, text } from "@/components/reel-study/format";
import type { StudyNumberRow, StudyNumbers, StudyPattern, StudyPlaybook, StudyPlaybookEntry } from "@/lib/api/types";

export function EmptyNote({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <Empty className="border">
      <EmptyHeader>
        <EmptyTitle>{title}</EmptyTitle>
        {children && <EmptyDescription>{children}</EmptyDescription>}
      </EmptyHeader>
    </Empty>
  );
}

export function Section({ title, hint, children }: { title: string; hint?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="space-y-3">
      <div>
        <h2 className="text-base font-semibold">{title}</h2>
        {hint && <p className="text-sm text-muted-foreground">{hint}</p>}
      </div>
      {children}
    </section>
  );
}

function tally(e: StudyPlaybookEntry) {
  const t = e.tally;
  return `${t.wins} wins · ${t.obvious} obvious · ${t.losses} losses`;
}

/** How often a belief held up when the game checked it, in plain words. */
function Held({ e }: { e: StudyPlaybookEntry }) {
  return (
    <span className="text-muted-foreground">
      held {percent(e.held_share)} of {count(e.checks)} checks
    </span>
  );
}

function EntryRows({ entries, empty }: { entries: StudyPlaybookEntry[]; empty: string }) {
  if (entries.length === 0) return <EmptyNote title={empty} />;
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead className="w-20">Id</TableHead>
          <TableHead>What it says</TableHead>
          <TableHead className="w-28">Standing</TableHead>
          <TableHead className="w-72">How it did</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {entries.map((e) => (
          <TableRow key={e.id}>
            <TableCell><EntryLink id={e.id} /></TableCell>
            <TableCell className="whitespace-normal">
              {e.statement}
              <span className="ml-2 text-xs text-muted-foreground">({e.applies_to})</span>
            </TableCell>
            <TableCell><EntryBadge {...e} /></TableCell>
            <TableCell className="whitespace-normal text-sm">
              {tally(e)} · <Held e={e} />
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

export function ProvenRules({ entries }: { entries: StudyPlaybookEntry[] }) {
  return (
    <Section title="Proven rules" hint="Beliefs that kept holding up when the game checked them against real reels.">
      <EntryRows entries={entries} empty="No proven rules yet" />
    </Section>
  );
}

export function ConfirmedByGame({ entries }: { entries: StudyPlaybookEntry[] }) {
  return (
    <Section title="Confirmed by the game" hint="Patterns that were turned into beliefs and then held when the game played them.">
      {entries.length === 0 ? (
        <EmptyNote title="Nothing confirmed yet" />
      ) : (
        <ul className="space-y-1.5 text-sm">
          {entries.map((e) => (
            <li key={e.id} className="flex flex-wrap items-baseline gap-2 rounded-lg border p-3">
              <EntryLink id={e.id} />
              <span>{e.statement}</span>
              <span className="text-muted-foreground">· {count(e.checks)} checks, held {percent(e.held_share)}</span>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

const STRENGTH: Record<string, string> = { "nearly all": "Nearly all", most: "Most", "about half": "About half" };

function ReelChips({ ids, muted }: { ids: string[]; muted?: boolean }) {
  return (
    <>
      {ids.map((id) => (
        <Badge key={id} variant={muted ? "outline" : "secondary"} className={muted ? "text-muted-foreground" : undefined}>
          <ReelLink id={id} />
        </Badge>
      ))}
    </>
  );
}

function PatternCard({ p, backing }: { p: StudyPattern; backing: string[] }) {
  const changes = p.history.filter((h) => h.what !== "added" || h.pass !== p.pass || h.was || h.why);
  return (
    <Card size="sm">
      <CardHeader className="gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-xs">{p.id}</span>
          <Badge variant="outline">{p.aspect}</Badge>
          <Badge variant="secondary">{p.applies_to === "all" ? "all formats" : p.applies_to}</Badge>
          <Badge>{STRENGTH[p.strength] ?? p.strength} · {percent(p.support)}</Badge>
          {backing.length > 0 && (
            <Tooltip>
              <TooltipTrigger render={<Badge variant="outline" />}>creators say so too ({backing.length})</TooltipTrigger>
              <TooltipContent className="max-w-sm">
                <ul className="space-y-1">{backing.map((b) => <li key={b}>{b}</li>)}</ul>
              </TooltipContent>
            </Tooltip>
          )}
        </div>
        <p className="text-sm font-medium">{p.statement}</p>
        {p.number && <p className="text-sm text-muted-foreground">The number: {p.number}</p>}
      </CardHeader>
      <CardContent className="space-y-2 text-sm">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-muted-foreground">Seen in {p.evidence.length} of {p.scope_reels}:</span>
          <ReelChips ids={p.evidence} />
        </div>
        {p.against.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-muted-foreground">Not in:</span>
            <ReelChips ids={p.against} muted />
          </div>
        )}
        <Accordion>
          <AccordionItem value="history">
            <AccordionTrigger className="py-1 text-xs text-muted-foreground">
              Added in pass {p.pass}, last looked at in pass {p.last_pass}
            </AccordionTrigger>
            <AccordionContent>
              {changes.length === 0 ? (
                <p className="text-muted-foreground">No changes since it was added.</p>
              ) : (
                <ul className="space-y-1">
                  {changes.map((h, i) => (
                    <li key={i}>
                      <strong>Pass {h.pass} {h.what}</strong>
                      {h.why && <> — {h.why}</>}
                      {h.was && <span className="text-muted-foreground"> (was: {h.was})</span>}
                    </li>
                  ))}
                </ul>
              )}
            </AccordionContent>
          </AccordionItem>
        </Accordion>
      </CardContent>
    </Card>
  );
}

export function Patterns({ patterns, backing }: { patterns: StudyPattern[]; backing: Record<string, string[]> }) {
  return (
    <Section title="Patterns" hint="What most winning reels have in common, found by the research passes across all reels taken apart.">
      {patterns.length === 0 ? (
        <EmptyNote title="No patterns yet">Run a research pass once a few reels are taken apart.</EmptyNote>
      ) : (
        <div className="grid gap-3 lg:grid-cols-2">
          {patterns.map((p) => <PatternCard key={p.id} p={p} backing={backing[p.id] ?? []} />)}
        </div>
      )}
    </Section>
  );
}

export function DroppedPatterns({ patterns }: { patterns: StudyPattern[] }) {
  if (patterns.length === 0) return null;
  return (
    <Accordion>
      <AccordionItem value="dropped">
        <AccordionTrigger>Dropped patterns ({patterns.length})</AccordionTrigger>
        <AccordionContent>
          <ul className="space-y-2 text-sm">
            {patterns.map((p) => {
              const why = [...p.history].reverse().find((h) => h.what === "dropped")?.why;
              return (
                <li key={p.id} className="rounded-lg border p-3">
                  <span className="mr-2 font-mono text-xs">{p.id}</span>
                  {p.statement}
                  <p className="text-muted-foreground">{why ? `Dropped: ${why}` : "Dropped by a later research pass."}</p>
                </li>
              );
            })}
          </ul>
        </AccordionContent>
      </AccordionItem>
    </Accordion>
  );
}

/** 0.27 s / 45% / 1.50 by unit. */
export function numVal(v: number | null | undefined, unit: string): string {
  if (!isNum(v)) return DASH;
  if (unit === "s") return `${v.toFixed(2)} s`;
  if (unit === "%") return percent(v);
  return v.toFixed(2);
}

function NumberCells({ r }: { r: StudyNumberRow | undefined }) {
  if (!r || r.n === 0)
    return <TableCell colSpan={4} className="text-muted-foreground">{DASH}</TableCell>;
  return (
    <>
      <TableCell className="font-medium tabular-nums">{numVal(r.median, r.unit)}</TableCell>
      <TableCell className="tabular-nums">{numVal(r.low, r.unit)} to {numVal(r.high, r.unit)}</TableCell>
      <TableCell className="tabular-nums">{numVal(r.min, r.unit)} to {numVal(r.max, r.unit)}</TableCell>
      <TableCell className="tabular-nums">{r.n}</TableCell>
    </>
  );
}

function NumbersTable({ numbers, other }: { numbers: StudyNumbers; other?: StudyNumbers }) {
  const heads = ["Median", "Middle half", "Full range", "Reels"];
  const group = (label: string) => (
    <>
      {heads.map((h, i) => (
        <TableHead key={label + h}>{i === 0 ? `${label}: ${h}` : h}</TableHead>
      ))}
    </>
  );
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>What was measured</TableHead>
          {group(numbers.scope)}
          {other && group(other.scope)}
        </TableRow>
      </TableHeader>
      <TableBody>
        {numbers.rows.map((r) => (
          <TableRow key={r.id}>
            <TableCell className="whitespace-normal">{r.label}</TableCell>
            <NumberCells r={r} />
            {other && <NumberCells r={other.rows.find((o) => o.id === r.id)} />}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

export function NumbersTab({ playbook }: { playbook: StudyPlaybook }) {
  const filtered = playbook.format !== "all" && playbook.format !== "";
  const { numbers, numbers_all, choices } = playbook;
  return (
    <div className="space-y-8">
      <Section
        title="Numbers"
        hint={`Measured on ${numbers.reels} ${filtered ? `${numbers.scope} ` : ""}reels. The middle half is where most reels sit; the full range shows the extremes.`}
      >
        {numbers.rows.length === 0 ? (
          <EmptyNote title="No numbers yet" />
        ) : (
          <NumbersTable numbers={numbers} other={filtered ? numbers_all : undefined} />
        )}
      </Section>
      {choices.length > 0 && (
        <Section title="What reels choose" hint="How often each option was used.">
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {choices.map((c) => {
              const max = Math.max(1, ...c.counts.map(([, n]) => n));
              return (
                <Card key={c.label} size="sm">
                  <CardHeader>
                    <h3 className="text-sm font-medium">{c.label} <span className="font-normal text-muted-foreground">· {c.reels} reels</span></h3>
                  </CardHeader>
                  <CardContent className="space-y-1.5">
                    {c.counts.map(([value, n]) => (
                      <div key={value} className="grid grid-cols-[10rem_1fr_2rem] items-center gap-2 text-sm">
                        <span className="truncate">{text(value).replace(/_/g, " ")}</span>
                        <div className="h-2 rounded-full bg-muted">
                          <div className="h-2 rounded-full bg-primary" style={{ width: `${(100 * n) / max}%` }} />
                        </div>
                        <span className="text-right tabular-nums">{n}</span>
                      </div>
                    ))}
                  </CardContent>
                </Card>
              );
            })}
          </div>
        </Section>
      )}
    </div>
  );
}

export function TechniquesTab({ playbook }: { playbook: StudyPlaybook }) {
  const { techniques, families } = playbook;
  return (
    <div className="space-y-8">
      <p className="text-sm text-muted-foreground">
        Techniques are moves seen in winning reels that are too specific to test; the writer gets them as ideas, not rules.
      </p>
      <Section title="Families" hint="Close beliefs folded into one.">
        {families.length === 0 ? (
          <EmptyNote title="No families yet" />
        ) : (
          <ul className="space-y-2">
            {families.map((f) => (
              <li key={f.id} className="space-y-1 rounded-lg border p-3 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <EntryLink id={f.id} />
                  <EntryBadge {...f} />
                  <span>{f.statement}</span>
                </div>
                {(f.family_of ?? []).length > 0 && (
                  <p className="flex flex-wrap items-center gap-2 text-muted-foreground">
                    Made from: {f.family_of!.map((m) => <EntryLink key={m} id={m} />)}
                  </p>
                )}
              </li>
            ))}
          </ul>
        )}
      </Section>
      <Section title="Techniques">
        {techniques.length === 0 ? (
          <EmptyNote title="No techniques yet" />
        ) : (
          <ul className="space-y-2">
            {techniques.map((t) => (
              <li key={t.id} className="space-y-1 rounded-lg border p-3 text-sm">
                <p className="font-medium">{t.technique ?? t.statement}</p>
                <p className="flex flex-wrap items-center gap-2 text-muted-foreground">
                  From belief <EntryLink id={t.id} />
                  {t.merged_into && <>, folded into <EntryLink id={t.merged_into} /></>}
                </p>
              </li>
            ))}
          </ul>
        )}
      </Section>
    </div>
  );
}

export function TestingTab({ entries }: { entries: StudyPlaybookEntry[] }) {
  if (entries.length === 0) return <EmptyNote title="Nothing is being tested right now" />;
  const sorted = [...entries].sort((a, b) => Number(!!a.waiting) - Number(!!b.waiting));
  return (
    <Section title="Being tested" hint="Hypotheses the game is still checking. Some are waiting for a reel of the right kind.">
      <ul className="space-y-2">
        {sorted.map((e) => (
          <li key={e.id} className="space-y-1 rounded-lg border p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <EntryLink id={e.id} />
              <Badge variant="outline">{e.applies_to}</Badge>
              {e.waiting && <Badge variant="secondary">waiting for a {e.applies_to} reel</Badge>}
              <span>{e.statement}</span>
            </div>
            <p className="text-muted-foreground">{tally(e)}{e.checks > 0 && <> · <Held e={e} /></>}</p>
          </li>
        ))}
      </ul>
    </Section>
  );
}
