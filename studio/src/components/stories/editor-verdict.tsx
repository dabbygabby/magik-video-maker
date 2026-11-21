import { Badge } from "@/components/ui/badge";
import { EDITOR_SCORES, type ScriptAdvice, type ScriptEditor } from "@/lib/api/types";

const LABELS: Record<string, string> = {
  makes_sense: "Makes sense",
  no_contradictions: "No contradictions",
  one_arc: "One clear arc",
  cause_and_effect: "Cause and effect",
  every_line_earns: "Every line earns its place",
  ending_pays_off_hook: "Ending pays off the hook",
  would_post: "Would post it",
};

const where = (p: { part: number; scene: string; line: number }) =>
  `Part ${p.part}${p.scene ? `, scene ${p.scene}` : ""}${p.line >= 0 ? `, line ${p.line + 1}` : ""}`;

/** What the story editor said about the script: pass or not, the seven scores, the summary and the problems. */
export function EditorVerdict({ editor }: { editor: ScriptEditor }) {
  const { verdict, passed, rounds } = editor;
  return (
    <section aria-label="Story editor" className="mb-4 space-y-3 rounded-xl border p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold">Story editor</h3>
        <Badge variant={passed ? "secondary" : "destructive"}>{passed ? "Passed" : "Not passed"}</Badge>
        <span className="text-xs text-muted-foreground">
          {rounds === 1 ? "Written once" : `Rewritten from its notes ${rounds - 1} time${rounds === 2 ? "" : "s"}`}
        </span>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {EDITOR_SCORES.map((k) => {
          const v = verdict.scores[k];
          return (
            <Badge key={k} variant={v != null && v < 3 ? "destructive" : "outline"}>
              {LABELS[k]} {v ?? "-"}/5
            </Badge>
          );
        })}
      </div>
      {verdict.summary && <p className="text-sm">{verdict.summary}</p>}
      {verdict.problems.length > 0 && (
        <ul className="space-y-2">
          {verdict.problems.map((p, i) => (
            <li key={i} className="text-sm">
              <span className="text-xs font-medium text-muted-foreground">{where(p)}</span>
              <p>{p.what}</p>
              <p className="text-muted-foreground">Fix: {p.fix}</p>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** "Should" rules the script doesn't meet: advice, not blockers. */
export function AdviceList({ advice }: { advice: ScriptAdvice[] }) {
  return (
    <section aria-label="Rules to aim for" className="mb-4 space-y-2 rounded-xl border border-dashed p-4">
      <h3 className="text-sm font-semibold">Rules to aim for (advice)</h3>
      <ul className="space-y-1.5">
        {advice.map((a, i) => (
          <li key={i} className="text-sm">
            <span className="font-medium">{a.title ?? a.rule}</span>
            {a.problem && <span className="text-muted-foreground"> · {a.problem}</span>}
          </li>
        ))}
      </ul>
    </section>
  );
}
