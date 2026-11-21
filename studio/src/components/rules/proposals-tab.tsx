import { useState } from "react";
import { FlaskConical, RefreshCw } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { ClampedText } from "@/components/stories/clamped-text";
import { LoadError } from "@/components/stories/load-error";
import { useApproveProposal, useProposals, useRefreshProposals, useReopenProposal, useRejectProposal } from "@/features/rules/hooks";
import { relativeDate, relativeTime } from "@/lib/format";
import type { LessonNote, Proposal, RuleKinds, RulesView } from "@/lib/api/types";
import { AppliesTo, KindBadges } from "./kind-controls";
import { settingText } from "./rule-card";
import { STEP_LABELS } from "./step-tab";
import { TrialDialog, TrialList, TryDialog } from "./trials";

const ACTION_LABEL = { add: "Add a rule", change: "Change a rule", retire: "Retire a rule" } as const;

function checkLine(c: NonNullable<Proposal["check"]>) {
  const { low, high, median, n } = c.row;
  const range = [low !== undefined && `low ${low}`, median !== undefined && `typical ${median}`, high !== undefined && `high ${high}`].filter(Boolean).join(", ");
  return `Check: ${c.measure} · passes when ${c.pass}${range ? ` · winning reels: ${range}` : ""}${n ? ` (${n} reels)` : ""}`;
}

/** Approve: edit the wording and who it applies to first (retire is just a confirm). */
function ApproveDialog({ proposal, view, onClose }: { proposal: Proposal; view: RulesView; onClose: () => void }) {
  const approve = useApproveProposal();
  const retire = proposal.action === "retire";
  const [title, setTitle] = useState(proposal.title);
  const [text, setText] = useState(proposal.text);
  const [kinds, setKinds] = useState<RuleKinds>(proposal.kinds);
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{retire ? `Retire “${proposal.target_title}”?` : "Approve this proposal"}</DialogTitle>
          <DialogDescription>
            {retire ? "The rule is retired in your Rules draft. You still publish a version as usual." : "Edit it if you like. It goes into your Rules draft; you still publish a version as usual."}
          </DialogDescription>
        </DialogHeader>
        {!retire && (
          <div className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="proposal-title">Title</Label>
              <Input id="proposal-title" value={title} onChange={(e) => setTitle(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="proposal-text">Rule</Label>
              <Textarea id="proposal-text" rows={6} value={text} onChange={(e) => setText(e.target.value)} />
            </div>
            <AppliesTo values={view.kind_values} kinds={kinds} onChange={setKinds} />
          </div>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button
            disabled={approve.isPending || (!retire && (!title.trim() || !text.trim()))}
            onClick={() => approve.mutate(retire ? { id: proposal.id } : { id: proposal.id, title, text, kinds: kinds as Record<string, string[]> }, { onSuccess: onClose })}
          >
            {approve.isPending && <Spinner />} {retire ? "Retire it" : "Approve"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function ProposalCard({ p, ticked, onTick, onApprove }: { p: Proposal; ticked: boolean; onTick: (on: boolean) => void; onApprove: () => void }) {
  const reject = useRejectProposal();
  return (
    <Card size="sm">
      <CardContent className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <Badge>{ACTION_LABEL[p.action]}</Badge>
          <span className="text-sm font-semibold">{p.action === "add" ? p.title : p.target_title}</span>
          <Badge variant={p.recommendation === "approve" ? "secondary" : "outline"}>Claude: {p.recommendation}</Badge>
          {p.overturns_your_decision && <Badge variant="destructive">Overturns your decision</Badge>}
          <KindBadges kinds={p.kinds} />
        </div>
        <ClampedText text={p.why} lines={3} className="text-sm" />
        {p.came_back && <p className="text-xs text-muted-foreground">{p.came_back}</p>}
        <div className="space-y-1 rounded-lg bg-muted/50 p-3 text-xs text-muted-foreground">
          <p className="font-medium">From the reel study{p.lesson.applies_to && ` · ${p.lesson.applies_to}`}</p>
          <ClampedText text={p.lesson.text} lines={2} />
          {p.lesson.evidence && <ClampedText text={p.lesson.evidence} lines={2} />}
        </div>
        {p.action === "add" ? (
          <ClampedText text={p.text} lines={4} className="text-sm whitespace-pre-wrap" />
        ) : (
          <div className="grid gap-3 md:grid-cols-2">
            <div className="space-y-1">
              <p className="text-xs font-medium text-muted-foreground uppercase">Now</p>
              {p.before.map((b) => (
                <ClampedText key={b.section} text={b.text} lines={4} className="text-sm whitespace-pre-wrap" />
              ))}
            </div>
            <div className="space-y-1">
              <p className="text-xs font-medium text-muted-foreground uppercase">Proposed</p>
              {p.action === "retire" ? <p className="text-sm">Retire this rule.</p> : <ClampedText text={p.text} lines={4} className="text-sm whitespace-pre-wrap" />}
            </div>
          </div>
        )}
        {p.settings.length > 0 && (
          <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
            {p.settings.map((s) => (
              <li key={s.key}>
                <span className="text-muted-foreground">{s.label}:</span> {s.before !== null && `${settingText(s.before)} → `}
                {settingText(s.value)}{s.unit && ` ${s.unit}`}
              </li>
            ))}
          </ul>
        )}
        {p.check && <p className="text-sm text-muted-foreground">{checkLine(p.check)}</p>}
        <div className="flex flex-wrap items-center gap-3">
          <Label className="gap-2 font-normal">
            <Switch size="sm" checked={ticked} onCheckedChange={onTick} /> Include in a try
          </Label>
          <div className="ml-auto flex gap-2">
            <Button variant="outline" size="sm" disabled={reject.isPending} onClick={() => reject.mutate(p.id)}>Reject</Button>
            <Button size="sm" onClick={onApprove}>Approve</Button>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

const noteLine = (n: LessonNote, extra: string) => (
  <li key={n.lesson.id} className="py-2 text-sm">
    <ClampedText text={n.lesson.text} lines={2} />
    {extra && <p className="text-xs text-muted-foreground">{extra}</p>}
  </li>
);

/** The reel study's proposed changes to the rulebook, with Claude's recommendation on each. */
export function ProposalsTab({ view }: { view: RulesView }) {
  const q = useProposals();
  const refresh = useRefreshProposals();
  const reopen = useReopenProposal();
  const [ticked, setTicked] = useState<Set<string>>(new Set());
  const [approving, setApproving] = useState<Proposal | null>(null);
  const [trying, setTrying] = useState(false);
  const [viewing, setViewing] = useState<string | null>(null);

  if (q.isPending) return <Skeleton className="h-64 w-full rounded-xl" />;
  if (q.isError) return <LoadError what="the proposals" error={q.error} onRetry={() => q.refetch()} retrying={q.isFetching} />;
  const d = q.data;
  const running = d.running !== null;
  const tick = (id: string, on: boolean) =>
    setTicked((s) => {
      const next = new Set(s);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });
  const steps = view.steps.filter((s) => d.open.some((p) => p.steps.includes(s)));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <Button disabled={running || refresh.isPending} onClick={() => refresh.mutate()}>
          {running ? <Spinner /> : <RefreshCw />} {running ? `Checking · ${d.running?.step}` : "Check for new proposals"}
        </Button>
        <span className="text-sm text-muted-foreground">
          {d.made_at ? `Last checked ${relativeTime(d.made_at)}` : "Not checked yet"}
          {d.study_version !== null && ` · reel study pass ${d.study_version}`}
        </span>
        <Button variant="outline" className="ml-auto" disabled={ticked.size === 0} onClick={() => setTrying(true)}>
          <FlaskConical /> Try on a story{ticked.size > 0 && ` (${ticked.size})`}
        </Button>
      </div>

      {d.open.length === 0 ? (
        <Empty className="border">
          <EmptyHeader>
            <EmptyTitle>No open proposals</EmptyTitle>
            <EmptyDescription>When the reel study learns something new from winning reels, its suggested rule changes show up here.</EmptyDescription>
          </EmptyHeader>
        </Empty>
      ) : (
        steps.map((s) => (
          <section key={s} className="space-y-2">
            <h3 className="text-sm font-semibold">{STEP_LABELS[s]}</h3>
            {d.open.filter((p) => p.steps[0] === s || (!steps.includes(p.steps[0]) && p.steps.includes(s))).map((p) => (
              <ProposalCard key={p.id} p={p} ticked={ticked.has(p.id)} onTick={(on) => tick(p.id, on)} onApprove={() => setApproving(p)} />
            ))}
          </section>
        ))
      )}

      <TrialList trials={d.trials} onOpen={setViewing} />

      <Accordion multiple className="rounded-xl border px-4">
        <AccordionItem value="covered">
          <AccordionTrigger>Already in your rules ({d.covered.length})</AccordionTrigger>
          <AccordionContent>
            <ul className="divide-y">{d.covered.map((n) => noteLine(n, n.rule_title ? `Covered by: ${n.rule_title}` : ""))}</ul>
          </AccordionContent>
        </AccordionItem>
        <AccordionItem value="no_step">
          <AccordionTrigger>Not for ReelGen’s steps ({d.no_step.length})</AccordionTrigger>
          <AccordionContent>
            <ul className="divide-y">{d.no_step.map((n) => noteLine(n, n.note))}</ul>
          </AccordionContent>
        </AccordionItem>
        <AccordionItem value="decided">
          <AccordionTrigger>Decided ({d.decided.length})</AccordionTrigger>
          <AccordionContent>
            <ul className="divide-y">
              {d.decided.map((p) => (
                <li key={p.id} className="flex flex-wrap items-center gap-2 py-2 text-sm">
                  <Badge variant={p.status === "approved" ? "secondary" : "outline"}>{p.status === "approved" ? "Approved" : "Rejected"}</Badge>
                  <span>{p.action === "add" ? p.title : p.target_title}</span>
                  <span className="text-xs text-muted-foreground">{ACTION_LABEL[p.action]} · {relativeDate(p.made_at)}</span>
                  {p.status === "rejected" && (
                    <Button variant="outline" size="sm" className="ml-auto" disabled={reopen.isPending} onClick={() => reopen.mutate(p.id)}>Bring back</Button>
                  )}
                </li>
              ))}
            </ul>
          </AccordionContent>
        </AccordionItem>
      </Accordion>

      {approving && <ApproveDialog proposal={approving} view={view} onClose={() => setApproving(null)} />}
      <TryDialog open={trying} onClose={() => setTrying(false)} proposals={[...ticked]} />
      <TrialDialog id={viewing} onClose={() => setViewing(null)} />
    </div>
  );
}
