import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Badge } from "@/components/ui/badge";
import { DASH, EntryLink, dateOnly, fixed } from "@/components/reel-study/format";
import { AdviceItem } from "@/components/reel-study/advice-item";
import { EmptyNote } from "@/components/reel-study/playbook-sections";
import type { StudyAdviceItem, StudyPass, StudyPlaybook } from "@/lib/api/types";

function Ids({ label, ids }: { label: string; ids: string[] }) {
  if (ids.length === 0) return null;
  return (
    <p className="flex flex-wrap items-center gap-2">
      <span className="w-20 text-muted-foreground">{label}</span>
      {ids.map((id) => <EntryLink key={id} id={id} />)}
    </p>
  );
}

function PassBody({ pass, aspects, advice }: { pass: StudyPass; aspects: Map<string, string>; advice: StudyAdviceItem[] }) {
  const c = pass.compress;
  return (
    <div className="space-y-4 text-sm">
      <div className="space-y-1.5">
        {pass.findings.map((f, i) => (
          <p key={i}>
            <Badge variant="outline" className="mr-2">{aspects.get(f.aspect) ?? f.aspect}</Badge>
            {f.finding}
          </p>
        ))}
      </div>
      <div className="space-y-1">
        <Ids label="Kept" ids={pass.kept} />
        <Ids label="Changed" ids={pass.changed} />
        <Ids label="New" ids={pass.new} />
        <Ids label="Dropped" ids={pass.dropped} />
        <Ids label="Tested" ids={pass.hypotheses} />
      </div>
      {c && (
        <div className="space-y-1">
          <p className="font-medium">Tidying up the beliefs</p>
          {c.families.map((f) => (
            <p key={f.id} className="flex flex-wrap items-center gap-2">
              <EntryLink id={f.id} /> {f.statement}
              <span className="text-muted-foreground">made from</span>
              {f.members.map((m) => <EntryLink key={m} id={m} />)}
            </p>
          ))}
          <Ids label="Techniques" ids={c.techniques} />
          <Ids label="Kept" ids={c.kept} />
          {c.left_out.map((l, i) => <p key={i} className="text-muted-foreground">Left out: {l}</p>)}
        </div>
      )}
      {advice.length > 0 && (
        <div className="space-y-2">
          <p className="font-medium">Creator advice checked in this pass</p>
          {advice.map((a) => <AdviceItem key={a.id} item={a} showReel showVerdict />)}
        </div>
      )}
      {pass.left_out.map((l, i) => <p key={i} className="text-muted-foreground">Left out: {l}</p>)}
    </div>
  );
}

export function ResearchPasses({ playbook }: { playbook: StudyPlaybook }) {
  const { passes, research } = playbook;
  const aspects = new Map(research.aspects);
  return (
    <div className="space-y-4">
      <Accordion>
        <AccordionItem value="aspects">
          <AccordionTrigger>What each pass looks at ({research.aspects.length} things)</AccordionTrigger>
          <AccordionContent>
            <ul className="space-y-1 text-sm">
              {research.aspects.map(([id, text]) => <li key={id}>{text}</li>)}
            </ul>
          </AccordionContent>
        </AccordionItem>
      </Accordion>
      {passes.length === 0 ? (
        <EmptyNote title="No research passes yet">Press “Run a research pass” once some reels are taken apart.</EmptyNote>
      ) : (
        <Accordion>
          {[...passes].reverse().map((p) => (
            <AccordionItem key={p.n} value={String(p.n)}>
              <AccordionTrigger>
                Pass {p.n} · {dateOnly(p.at)} · {p.reels.length} reels · {p.seconds == null ? DASH : Math.round(p.seconds)} s · ${fixed(p.cost_usd)}
              </AccordionTrigger>
              <AccordionContent>
                <PassBody
                  pass={p}
                  aspects={aspects}
                  advice={playbook.advice.items.filter((a) => a.verdict?.pass === p.n)}
                />
              </AccordionContent>
            </AccordionItem>
          ))}
        </Accordion>
      )}
    </div>
  );
}
