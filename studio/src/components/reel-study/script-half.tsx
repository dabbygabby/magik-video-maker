import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { EntryLink, fixed, span, text } from "@/components/reel-study/format";
import type { StudyScriptBeat, StudyScriptCheck, StudyScriptDoc, StudyScriptMetrics } from "@/lib/api/types";

interface Props {
  label: string;
  script: StudyScriptDoc | null;
  metrics: StudyScriptMetrics | null;
  checks: StudyScriptCheck[] | null | undefined;
  paceNote?: string | null;
  withRules: boolean;
  language: string;
}

function Stat({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="truncate text-sm font-medium tabular-nums">{value}</div>
    </div>
  );
}

function Metrics({ m }: { m: StudyScriptMetrics }) {
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        <Stat label="Beats" value={m.beats} />
        <Stat label="Words" value={m.words} />
        <Stat label="Seconds" value={fixed(m.seconds, 1)} />
        <Stat label="Spoken seconds" value={fixed(m.spoken_seconds, 1)} />
        <Stat label="Words a second" value={fixed(m.words_per_second, 2)} />
      </div>
      <Stat label="First words" value={<span className="whitespace-normal">{text(m.first_words)}</span>} />
      {m.problems.length > 0 && (
        <Alert>
          <AlertTitle>Problems</AlertTitle>
          <AlertDescription>
            <ul className="list-disc pl-4">
              {m.problems.map((p) => (
                <li key={p}>{p}</li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      )}
    </div>
  );
}

function Checks({ checks, paceNote }: { checks: StudyScriptCheck[]; paceNote?: string | null }) {
  return (
    <div className="space-y-2">
      <h4 className="text-sm font-medium">Checked against the winners</h4>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Check</TableHead>
            <TableHead>This script</TableHead>
            <TableHead>Winners</TableHead>
            <TableHead>Verdict</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {checks.map((c) => (
            <TableRow key={c.id}>
              <TableCell className="whitespace-normal">{c.label}</TableCell>
              <TableCell className="tabular-nums">{c.script}</TableCell>
              <TableCell className="whitespace-normal text-muted-foreground">{c.winners}</TableCell>
              <TableCell>
                <Badge
                  variant={c.ok ? "outline" : "secondary"}
                  className={c.ok ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-400" : "bg-destructive/10 text-destructive"}
                  title={c.verdict}
                >
                  {c.ok ? "ok" : "not ok"}
                </Badge>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      {paceNote && <p className="text-sm text-muted-foreground">{paceNote}</p>}
    </div>
  );
}

function BeatLine({ label, value }: { label: string; value: string }) {
  if (!value) return null;
  return (
    <p className="text-sm">
      <span className="text-muted-foreground">{label}: </span>
      {value}
    </p>
  );
}

function Beat({ beat, withRules, language }: { beat: StudyScriptBeat; withRules: boolean; language: string }) {
  return (
    <li className="space-y-1.5 rounded-lg border p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-xs tabular-nums text-muted-foreground">{span(beat.t0, beat.t1)}</span>
        <Badge variant="secondary">{beat.job}</Badge>
        {withRules &&
          beat.rules.map((id) => (
            <EntryLink key={id} id={id} />
          ))}
      </div>
      <div>
        <p className="text-sm font-medium">{beat.said || "(nothing said)"}</p>
        {language === "hindi" && beat.said_roman && <p className="text-sm text-muted-foreground">{beat.said_roman}</p>}
      </div>
      <BeatLine label="On screen" value={beat.on_screen} />
      <BeatLine label="Picture" value={beat.picture} />
      <BeatLine label="Camera" value={beat.camera} />
      <BeatLine label="Sound" value={beat.sound} />
      <BeatLine label="Delivery" value={beat.delivery} />
      {beat.note && <p className="text-sm text-muted-foreground">{beat.note}</p>}
    </li>
  );
}

function Rules({ title, items }: { title: string; items: { id: string; text: string }[] }) {
  if (items.length === 0) return null;
  return (
    <div className="space-y-1.5">
      <h4 className="text-sm font-medium">{title}</h4>
      <ul className="space-y-1 text-sm">
        {items.map((r) => (
          <li key={r.id}>
            <EntryLink id={r.id} /> <span className="text-muted-foreground">{r.text}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** One written script (with or without the playbook): its title, numbers, checks, beats and rules. */
export function ScriptHalf({ label, script, metrics, checks, paceNote, withRules, language }: Props) {
  return (
    <Card className="min-w-0">
      <CardHeader>
        <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{label}</p>
        <CardTitle className="text-lg">{script?.title || "Untitled"}</CardTitle>
        {script?.logline && <p className="text-sm text-muted-foreground">{script.logline}</p>}
        {script?.cover_text && (
          <p className="text-sm">
            <span className="text-muted-foreground">Cover text: </span>
            {script.cover_text}
          </p>
        )}
      </CardHeader>
      <CardContent className="space-y-5">
        {!script ? (
          <p className="text-sm text-muted-foreground">This half has no script.</p>
        ) : (
          <>
            {metrics && <Metrics m={metrics} />}
            {checks && checks.length > 0 && <Checks checks={checks} paceNote={paceNote} />}
            <Separator />
            <div className="space-y-2">
              <h4 className="text-sm font-medium">Beats</h4>
              <ol className="space-y-2">
                {script.beats.map((b, i) => (
                  <Beat key={`${b.t0}-${i}`} beat={b} withRules={withRules} language={language} />
                ))}
              </ol>
            </div>
            {withRules && (
              <>
                <Rules title="Rules followed" items={script.rules_followed.map((r) => ({ id: r.id, text: r.how }))} />
                <Rules title="Rules not followed" items={script.rules_not_followed.map((r) => ({ id: r.id, text: r.why }))} />
              </>
            )}
            {script.director_notes && (
              <div className="space-y-1.5">
                <h4 className="text-sm font-medium">Director notes</h4>
                <p className="text-sm whitespace-pre-line text-muted-foreground">{script.director_notes}</p>
              </div>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}
