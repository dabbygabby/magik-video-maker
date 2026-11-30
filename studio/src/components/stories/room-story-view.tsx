import { useState } from "react";
import Link from "next/link";
import { PullBadge } from "@/components/stories/pull-badge";
import { Check, Sparkles } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { useChooseTake, useStoryRoom } from "@/features/stories/hooks";
import type { RoomModel, StoryRoom } from "@/lib/api/types";
import { cn } from "cn";
import { LoadError } from "./load-error";

function Line({ label, children }: { label: string; children: React.ReactNode }) {
  return children ? (
    <p className="text-xs text-muted-foreground">
      <span className="font-medium">{label}:</span> {children}
    </p>
  ) : null;
}

function List({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null;
  return (
    <div>
      <h4 className="text-xs font-medium text-muted-foreground">{title}</h4>
      <ul className="list-disc space-y-0.5 pl-4 text-sm">
        {items.map((t, i) => (
          <li key={i}>{t}</li>
        ))}
      </ul>
    </div>
  );
}

function ModelReel({ model, names }: { model: RoomModel; names: Map<string, string> }) {
  if (model.mode === "template") {
    return (
      <section aria-label="Templates" className="space-y-2 rounded-xl border p-4">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="text-sm font-semibold">The skeletons to write on</h3>
          {(model.templates ?? []).map((id, i) => (
            <Badge key={`${id}-${i}`} variant="outline" render={<Link href={`/templates/${encodeURIComponent(id)}`} />}>
              {names.get(id) ?? id}
            </Badge>
          ))}
        </div>
        {model.why && <p className="text-sm">{model.why}</p>}
        {(model.fit ?? []).map((f) => <Line key={f.id} label={names.get(f.id) ?? f.id}>{f.why}</Line>)}
      </section>
    );
  }
  return (
    <section aria-label="Model reel" className="space-y-2 rounded-xl border p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold">The winning reel to model on</h3>
        <Badge variant="outline">{model.reel}</Badge>
        <Badge variant="secondary">{model.format}</Badge>
        <Badge variant="secondary">{model.language}</Badge>
        <span className="text-xs text-muted-foreground">
          {model.views.toLocaleString()} views · {Math.round(model.duration)} s
        </span>
      </div>
      <p className="text-sm">{model.why}</p>
      <Line label="Structure">{model.structure}</Line>
    </section>
  );
}

function Research({ room }: { room: StoryRoom }) {
  const { facts, situations, terms, risks } = room;
  if (!facts.length && !situations.length && !terms.length && !risks.length) return null;
  return (
    <details className="rounded-xl border p-4">
      <summary className="cursor-pointer text-sm font-semibold">What the research found</summary>
      <div className="mt-3 space-y-3">
        {facts.length > 0 && (
          <div>
            <h4 className="text-xs font-medium text-muted-foreground">Facts</h4>
            <ul className="space-y-1.5 text-sm">
              {facts.map((f, i) => (
                <li key={i}>
                  {f.fact}{" "}
                  {/^https?:\/\//.test(f.source) && (
                    <a href={f.source} target="_blank" rel="noreferrer" className="text-xs underline underline-offset-2">
                      source
                    </a>
                  )}
                  {f.use && <span className="block text-xs text-muted-foreground">Use: {f.use}</span>}
                </li>
              ))}
            </ul>
          </div>
        )}
        <List title="Situations" items={situations} />
        <List title="Terms" items={terms} />
        <List title="Risks" items={risks} />
      </div>
    </details>
  );
}

/** The story step of a writers'-room story: the model reel, three takes to pick from, and the research behind them. */
export function RoomStoryView({ storyId, canEdit }: { storyId: string; canEdit: boolean }) {
  const room = useStoryRoom(storyId);
  if (room.isPending) {
    return (
      <div className="grid gap-4 lg:grid-cols-3">
        {Array.from({ length: 3 }, (_, i) => (
          <Skeleton key={i} className="h-72 w-full rounded-xl" />
        ))}
      </div>
    );
  }
  if (room.isError) {
    return <LoadError what="the takes" error={room.error} onRetry={() => room.refetch()} retrying={room.isFetching} />;
  }
  // keyed by what is saved, so the form starts over from the server's copy after a save or a new run
  const key = `${room.data.chosen}|${room.data.edited ?? ""}|${room.data.takes[0]?.title}`;
  return <TakesForm key={key} storyId={storyId} room={room.data} canEdit={canEdit} />;
}

function TakesForm({ storyId, room, canEdit }: { storyId: string; room: StoryRoom; canEdit: boolean }) {
  const save = useChooseTake(storyId);
  const [text, setText] = useState(room.edited ?? room.takes[room.chosen ?? -1]?.story ?? "");
  const { takes, chosen, recommended } = room;
  const names = new Map<string, string>(takes.filter((t) => t.template).map((t) => [t.template as string, t.template_name || (t.template as string)]));
  const edited = chosen != null && text.trim() && text.trim() !== takes[chosen]?.story ? text.trim() : null;
  const dirty = chosen != null && edited !== (room.edited ?? null);

  return (
    <div className="space-y-4">
      {room.model && <ModelReel model={room.model} names={names} />}
      {room.why && (
        <p className="text-sm text-muted-foreground">
          The room recommends “{takes[recommended]?.title}”: {room.why}
        </p>
      )}
      <div className="grid gap-4 lg:grid-cols-3">
        {takes.map((t, i) => {
          const selected = i === chosen;
          return (
            <Card key={i} className={cn(selected && "ring-2 ring-primary")}>
              <CardHeader>
                <CardTitle className="text-base">{t.title}</CardTitle>
                {(i === recommended || selected) && (
                  <div className="flex flex-wrap gap-1.5">
                    {i === recommended && (
                      <Badge variant="secondary">
                        <Sparkles /> Recommended
                      </Badge>
                    )}
                    {selected && (
                      <Badge>
                        <Check /> Your pick
                      </Badge>
                    )}
                  </div>
                )}
                {t.template && (
                  <p className="text-xs">
                    <Link href={`/templates/${encodeURIComponent(t.template)}`} className="underline underline-offset-2">
                      On: {t.template_name || t.template}
                    </Link>
                  </p>
                )}
                {t.pull && <PullBadge pull={t.pull} />}
                <p className="text-xs text-muted-foreground">
                  {t.angle}
                  {t.tone && <> · {t.tone}</>}
                </p>
              </CardHeader>
              <CardContent className="space-y-3">
                {selected ? (
                  <div className="space-y-2">
                    <Label htmlFor="take-edit" className="text-xs text-muted-foreground">Edit this take’s story</Label>
                    <Textarea id="take-edit" rows={9} value={text} disabled={!canEdit} onChange={(e) => setText(e.target.value)} />
                  </div>
                ) : (
                  <p className="text-sm">{t.story}</p>
                )}
                <div className="space-y-0.5">
                  <Line label="The skeleton">{t.map}</Line>
                  <Line label="Point">{t.point}</Line>
                  <Line label="Value">{t.value}</Line>
                  <Line label="Send to">{t.send_to}</Line>
                </div>
                {selected ? (
                  <Button size="sm" disabled={!canEdit || !dirty || save.isPending} onClick={() => save.mutate({ chosen: i, edited })}>
                    {save.isPending && <Spinner />} Save
                  </Button>
                ) : (
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={!canEdit || save.isPending}
                    onClick={() => save.mutate({ chosen: i, edited: null })}
                  >
                    Use this take
                  </Button>
                )}
              </CardContent>
            </Card>
          );
        })}
      </div>
      <p className="text-sm text-muted-foreground">
        {chosen == null ? "Pick a take before you approve." : dirty ? "Save your edit before you approve." : "Saved. Approve when the take is right."}
      </p>
      <Research room={room} />
    </div>
  );
}
