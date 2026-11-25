import { CircleCheck, TriangleAlert } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import { humanize } from "@/lib/format";
import type { ScriptPart } from "@/lib/api/types";
import { LineRow } from "./script-line";
import type { LineTarget } from "./edit-line-dialog";

export type ScriptMode = "script" | "hooks";

function Block({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-2 rounded-xl border p-4">
      <h4 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{title}</h4>
      {children}
    </section>
  );
}

function Checks({ checks }: { checks: string[] }) {
  if (checks.length === 0) {
    return (
      <p className="flex items-center gap-2 text-sm">
        <CircleCheck className="size-4 text-muted-foreground" /> Every check passes
      </p>
    );
  }
  return (
    <ul className="space-y-1.5">
      {checks.map((c) => (
        <li key={c} className="flex items-start gap-2 text-sm text-destructive">
          <TriangleAlert className="mt-0.5 size-4 shrink-0" /> {c}
        </li>
      ))}
    </ul>
  );
}

/** A big outlined preview of an on-screen card. */
function CardPreview({ label, text }: { label: string; text: string }) {
  return (
    <div className="space-y-1.5">
      <p className="text-xs text-muted-foreground">{label}</p>
      <div className="rounded-xl border-2 px-4 py-6 text-center text-2xl leading-tight font-extrabold tracking-tight uppercase">{text}</div>
    </div>
  );
}

interface Props {
  part: ScriptPart;
  mode: ScriptMode;
  showMore: boolean; // Devanagari, delivery and pictures under each line
  onEdit?: (target: LineTarget) => void;
}

export function ScriptPartView({ part, mode, showMore, onEdit }: Props) {
  const withCards = mode !== "script";
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <h3 className="text-base font-medium">{part.title}</h3>
        <span className="text-sm text-muted-foreground tabular-nums">
          {part.words} words · ~{Math.round(part.seconds)} s{!part.cta_text && " before the hook and CTA"}
        </span>
        {part.target_seconds != null && (
          <span className="text-sm text-muted-foreground">
            written for {Math.round(part.target_seconds)} s{part.seconds_why && ` · ${part.seconds_why}`}
          </span>
        )}
        {part.hud && <Badge variant="outline">{part.hud.label} 0/{part.hud.total}</Badge>}
      </div>

      {part.plan && (
        <Block title="What keeps them watching">
          <dl className="space-y-1 text-sm">
            {([["Promise", part.plan.promise], ["Value", part.plan.value], ["Pull", part.plan.pull]] as const).map(([k, v]) => (
              <div key={k} className="flex flex-wrap gap-2"><dt className="text-muted-foreground">{k}</dt><dd>{v || "—"}</dd></div>
            ))}
            {part.plan.rehooks.length > 0 && (
              <div className="flex flex-wrap gap-2">
                <dt className="text-muted-foreground">Re-hooks</dt>
                <dd>{part.plan.rehooks.map((r) => <p key={r}>{r}</p>)}</dd>
              </div>
            )}
          </dl>
        </Block>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Block title="Checks">
          <Checks checks={part.checks} />
        </Block>
        <Block title="Send test">
          <dl className="space-y-1 text-sm">
            <div className="flex flex-wrap gap-2"><dt className="text-muted-foreground">Send to</dt><dd>{part.send_to || "—"}</dd></div>
            <div className="flex flex-wrap items-center gap-2">
              <dt className="text-muted-foreground">Because it is</dt>
              <dd>{part.send_reason ? <Badge variant="secondary">{humanize(part.send_reason)}</Badge> : "—"}</dd>
            </div>
            {part.takeaway && <div className="flex flex-wrap gap-2"><dt className="text-muted-foreground">Takeaway</dt><dd>{part.takeaway}</dd></div>}
          </dl>
        </Block>
      </div>

      {withCards && (part.hook_text || part.cta_text) && (
        <div className="grid gap-4 lg:grid-cols-2">
          {part.hook_text && <CardPreview label="Hook card" text={part.hook_text} />}
          {part.cta_text && <CardPreview label={`Closing card${part.cta_kind ? ` · ${part.cta_kind}` : ""}`} text={part.cta_text} />}
        </div>
      )}

      <div className="space-y-5">
        {part.scenes.map((scene) => (
          <section key={scene.id}>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-sm font-medium">{scene.id}</span>
              <span className="text-sm text-muted-foreground">{humanize(scene.place)}</span>
              {scene.characters.map((c) => (
                <Badge key={c} variant="outline">{c}</Badge>
              ))}
            </div>
            <Separator className="my-1" />
            <ul className="divide-y">
              {scene.lines.map((line) => (
                <LineRow
                  key={line.index}
                  line={line}
                  showMore={showMore}
                  showBefore={mode === "hooks"}
                  onEdit={onEdit && (() => onEdit({
                    part: part.part, scene: scene.id, line,
                    opening: mode === "script" && scene === part.scenes[0] && line.index === 0,
                  }))}
                />
              ))}
            </ul>
          </section>
        ))}
      </div>
    </div>
  );
}
