import { useState } from "react";
import { Check, Sparkles } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { useChooseOutline, useStoryOutline } from "@/features/stories/hooks";
import type { OutlineAngle, StoryOutline } from "@/lib/api/types";
import { cn } from "cn";
import { LoadError } from "./load-error";

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs font-medium text-muted-foreground">{label}</dt>
      <dd className="text-sm">{children}</dd>
    </div>
  );
}

/** The angle as plain text to start an edit from. */
function angleText(a: OutlineAngle): string {
  return [
    `${a.title}: ${a.logline}`,
    `Who: ${a.who}`,
    `Wants: ${a.want}`,
    `What goes wrong: ${a.what_goes_wrong}`,
    `Turns: ${a.turns.join("; ")}`,
    `Payoff: ${a.payoff}`,
    `Ending: ${a.ending}`,
  ].join("\n");
}

interface Props {
  storyId: string;
  /** Nothing is running and the step before is approved, so the pick can change. */
  canEdit: boolean;
}

/** The outline step: three angles on the brief, pick one and optionally rewrite it in your own words. */
export function OutlineView({ storyId, canEdit }: Props) {
  const outline = useStoryOutline(storyId, true);

  if (outline.isPending) {
    return (
      <div className="grid gap-4 lg:grid-cols-3">
        {Array.from({ length: 3 }, (_, i) => (
          <Skeleton key={i} className="h-72 w-full rounded-xl" />
        ))}
      </div>
    );
  }
  if (outline.isError) {
    return <LoadError what="the outline" error={outline.error} onRetry={() => outline.refetch()} retrying={outline.isFetching} />;
  }
  // keyed by what is saved, so the form starts over from the server's copy after a save or a new run
  const key = `${outline.data.chosen}|${outline.data.edited ?? ""}|${outline.data.angles[0]?.title}`;
  return <OutlineForm key={key} storyId={storyId} data={outline.data} canEdit={canEdit} />;
}

function OutlineForm({ storyId, data, canEdit }: { storyId: string; data: StoryOutline; canEdit: boolean }) {
  const save = useChooseOutline(storyId);
  const [chosen, setChosen] = useState(data.chosen);
  const [editing, setEditing] = useState(data.edited != null);
  const [text, setText] = useState(data.edited ?? "");

  const { angles, recommended, why } = data;
  const edited = editing && text.trim() ? text.trim() : null;
  const dirty = chosen !== data.chosen || edited !== (data.edited ?? null);
  const pick = (i: number) => {
    if (!canEdit) return;
    setChosen(i);
    if (editing && !data.edited) setText(angleText(angles[i]));
  };

  return (
    <div className="space-y-4">
      {why && <p className="text-sm text-muted-foreground">Claude recommends “{angles[recommended]?.title}”: {why}</p>}
      <div role="radiogroup" aria-label="Outline angles" className="grid gap-4 lg:grid-cols-3">
        {angles.map((a, i) => {
          const selected = i === chosen;
          return (
            <Card
              key={i}
              role="radio"
              aria-checked={selected}
              tabIndex={canEdit ? 0 : -1}
              onClick={() => pick(i)}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  pick(i);
                }
              }}
              className={cn(
                "outline-none transition-shadow focus-visible:ring-2 focus-visible:ring-ring",
                canEdit && "cursor-pointer",
                selected && "ring-2 ring-primary",
              )}
            >
              <CardHeader>
                <div className="flex flex-wrap items-center gap-2">
                  <CardTitle className="text-base">{a.title}</CardTitle>
                  {i === recommended && (
                    <Badge variant="secondary">
                      <Sparkles /> Claude recommends
                    </Badge>
                  )}
                  {selected && (
                    <Badge>
                      <Check /> Your pick
                    </Badge>
                  )}
                </div>
                <CardDescription>{a.logline}</CardDescription>
              </CardHeader>
              <CardContent>
                <dl className="space-y-2">
                  <Field label="Who">{a.who}</Field>
                  <Field label="Wants">{a.want}</Field>
                  <Field label="What goes wrong">{a.what_goes_wrong}</Field>
                  <Field label="Turns">
                    <ol className="list-decimal space-y-0.5 pl-4">
                      {a.turns.map((t, n) => (
                        <li key={n}>{t}</li>
                      ))}
                    </ol>
                  </Field>
                  <Field label="Payoff">{a.payoff}</Field>
                  <Field label="Ending">{a.ending}</Field>
                </dl>
              </CardContent>
            </Card>
          );
        })}
      </div>

      <div className="space-y-2">
        {!editing ? (
          <Button
            variant="outline"
            size="sm"
            disabled={!canEdit}
            onClick={() => {
              setText(angleText(angles[chosen]));
              setEditing(true);
            }}
          >
            Edit this outline
          </Button>
        ) : (
          <>
            <Label htmlFor="outline-edit">Your version of the outline</Label>
            <Textarea
              id="outline-edit"
              rows={9}
              value={text}
              disabled={!canEdit}
              onChange={(e) => setText(e.target.value)}
              placeholder="Write the story the way you want it told. The script follows this instead of the card above."
            />
            <Button
              variant="ghost"
              size="sm"
              disabled={!canEdit}
              onClick={() => {
                setEditing(false);
                setText("");
              }}
            >
              Use the card as it is
            </Button>
          </>
        )}
      </div>

      <div className="flex items-center gap-3">
        <Button disabled={!canEdit || !dirty || save.isPending} onClick={() => save.mutate({ chosen, edited })}>
          {save.isPending && <Spinner />} Save my pick
        </Button>
        {dirty ? (
          <span className="text-sm text-muted-foreground">Save before you approve.</span>
        ) : (
          <span className="text-sm text-muted-foreground">Saved. Approve when the outline is right.</span>
        )}
      </div>
    </div>
  );
}
