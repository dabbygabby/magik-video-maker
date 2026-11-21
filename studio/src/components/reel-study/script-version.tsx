import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Spinner } from "@/components/ui/spinner";
import { ScriptHalf } from "@/components/reel-study/script-half";
import { fixed } from "@/components/reel-study/format";
import { relativeTime } from "@/lib/format";
import type { StudyScriptVersion } from "@/lib/api/types";

function metaLine(v: StudyScriptVersion): string {
  const reels = v.playbook_reels;
  const parts = [
    `Rulebook v${v.rulebook_version} (${v.rulebook_active} active${v.rulebook_rules.length ? `, rules ${v.rulebook_rules.join(", ")}` : ""})`,
    v.playbook_version != null ? `playbook v${v.playbook_version}${reels != null ? ` from ${reels} reels` : ""}` : null,
    v.model,
    v.seconds != null ? `${fixed(v.seconds, 0)} s` : null,
    v.cost_usd != null ? `$${fixed(v.cost_usd, 2)}` : null,
  ];
  return parts.filter(Boolean).join(" · ");
}

function RetryBox({ retry }: { retry: NonNullable<NonNullable<StudyScriptVersion["checks"]>["retry"]> }) {
  return (
    <Alert>
      <AlertTitle>The first draft missed some checks, so it was rewritten once</AlertTitle>
      <AlertDescription>
        <p>Missed before: {retry.missed_before.join(", ") || "none"}.</p>
        <p>Missed after: {retry.missed_after ? retry.missed_after.join(", ") || "none" : "not checked"}.</p>
        {retry.problems_after.length > 0 && <p>Still a problem: {retry.problems_after.join("; ")}.</p>}
        <p>Kept: {retry.kept === "rewrite" ? "the rewrite" : "the first draft"}.</p>
      </AlertDescription>
    </Alert>
  );
}

/** One version of a script: its status, how it was written, and the two halves side by side. */
export function ScriptVersion({ version, language, halves = "both" }: { version: StudyScriptVersion; language: string; halves?: "both" | "with" }) {
  if (version.status === "writing") {
    return (
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <Spinner /> Writing… (started {relativeTime(version.created)})
      </p>
    );
  }
  if (version.status === "failed") {
    return (
      <Alert variant="destructive">
        <AlertTitle>This version failed</AlertTitle>
        <AlertDescription>{version.error || "No reason was given."}</AlertDescription>
      </Alert>
    );
  }
  const checks = version.checks;
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">{metaLine(version)}</p>
      {checks?.retry && <RetryBox retry={checks.retry} />}
      <div className={halves === "both" ? "grid gap-4 xl:grid-cols-2" : "grid gap-4"}>
        <ScriptHalf
          label="With the playbook"
          script={version.with_rules}
          metrics={version.metrics.with_rules}
          checks={checks?.with_rules}
          paceNote={checks?.pace_note}
          withRules
          language={language}
        />
        {halves === "both" && (
          <ScriptHalf
            label="Without it"
            script={version.without_rules}
            metrics={version.metrics.without_rules}
            checks={checks?.without_rules}
            withRules={false}
            language={language}
          />
        )}
      </div>
    </div>
  );
}
