import { useState } from "react";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import { useMakeVariant, useRenderVideo } from "@/features/variants/hooks";
import type { HookVariant, PartVariants, Render, VariantStatus } from "@/lib/api/types";

const ANGLES: Record<string, string> = { pain: "Pain", number: "Number", question: "Question", surprise: "Surprise", claim: "Bold claim" };
export const angleLabel = (a: string) => ANGLES[a] ?? a;

const STATUS: Record<VariantStatus, string> = {
  not_made: "Not made yet",
  making: "Making…",
  made: "Ready",
  failed: "Failed",
  stale: "Out of date",
};

const madeAt = (iso: string | null) => (iso ? new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "");

/** Render video button, then the download link and when it was made. */
export function RenderControl({ render, pending, disabled, onRender }: { render: Render | null; pending?: boolean; disabled?: boolean; onRender: () => void }) {
  const rendering = pending || render?.status === "rendering";
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button size="sm" variant="outline" disabled={disabled || rendering} onClick={onRender}>
        {rendering && <Spinner />} {rendering ? "Rendering…" : render?.status === "done" ? "Render again" : "Render video"}
      </Button>
      {!rendering && render?.status === "done" && render.url && (
        <>
          <Button size="sm" nativeButton={false} render={<a href={render.url} download />}>Download video</Button>
          {(["instagram", "youtube"] as const).map((p) =>
            render.cuts?.[p] ? (
              <Button key={p} size="sm" variant="outline" nativeButton={false} render={<a href={render.cuts[p]} download />}>
                {p === "instagram" ? "Instagram cut" : "YouTube cut"}
              </Button>
            ) : null,
          )}
          {render.made_at && <span className="text-xs text-muted-foreground">Made {madeAt(render.made_at)}</span>}
        </>
      )}
      {!rendering && render?.status === "failed" && <span className="text-xs text-destructive">The render failed. Try again.</span>}
    </div>
  );
}

/** A read-only box of text with a Copy button (the Instagram caption, the pinned comment). */
export function CopyBox({ label, text }: { label: string; text: string }) {
  const [copied, setCopied] = useState(false);
  const copy = () => {
    navigator.clipboard?.writeText(text).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    });
  };
  return (
    <div className="space-y-1">
      <div className="flex items-center gap-2">
        <span className="text-xs font-medium">{label}</span>
        <Button size="xs" variant="outline" onClick={copy}>{copied ? "Copied" : "Copy"}</Button>
      </div>
      <Textarea readOnly rows={3} value={text} aria-label={label} className="text-sm" />
    </div>
  );
}

interface Props {
  storyId: string;
  data: PartVariants;
  viewing: number | null; // index of the version in the player (null = main)
  onView: (index: number | null) => void;
}

/** The other hooks of a part as full versions of the video: make, play, render, download. */
export function HookVariants({ storyId, data, viewing, onView }: Props) {
  const make = useMakeVariant(storyId);
  const render = useRenderVideo(storyId);
  if (data.variants.length === 0) return null;

  const card = (v: HookVariant) => {
    const making = v.status === "making" || (make.isPending && make.variables?.part === data.part && make.variables.index === v.index);
    const ready = v.status === "made";
    return (
      <Card key={v.index} size="sm">
        <CardContent className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="secondary">{angleLabel(v.angle)}</Badge>
            <Badge variant={v.status === "failed" ? "destructive" : "outline"}>{STATUS[v.status]}</Badge>
            {viewing === v.index && <Badge>Playing</Badge>}
          </div>
          <p className="text-base font-semibold leading-snug">{v.hook_text}</p>
          {v.opening_text && <p className="text-sm text-muted-foreground">{v.opening_text}</p>}
          {v.error && <p className="text-xs text-destructive">{v.error}</p>}
          <div className="flex flex-wrap items-center gap-2">
            {v.status !== "made" && (
              <Button size="sm" disabled={making} onClick={() => make.mutate({ part: data.part, index: v.index })}>
                {making && <Spinner />} {making ? "Making…" : v.status === "stale" ? "Out of date: make again" : "Make this version"}
              </Button>
            )}
            {ready && (
              <Button size="sm" variant={viewing === v.index ? "secondary" : "outline"} onClick={() => onView(viewing === v.index ? null : v.index)}>
                {viewing === v.index ? "Back to main" : "Play"}
              </Button>
            )}
          </div>
          {ready && (
            <RenderControl
              render={v.render}
              pending={render.isPending && render.variables?.part === data.part && render.variables.variant === v.index}
              onRender={() => render.mutate({ part: data.part, variant: v.index })}
            />
          )}
        </CardContent>
      </Card>
    );
  };

  return (
    <section className="space-y-2">
      <h3 className="text-sm font-medium">Hook variants</h3>
      <p className="text-xs text-muted-foreground">Each version reuses the rest of the video; only its start is re-made.</p>
      <div className="grid gap-2 md:grid-cols-2">{data.variants.map(card)}</div>
    </section>
  );
}
