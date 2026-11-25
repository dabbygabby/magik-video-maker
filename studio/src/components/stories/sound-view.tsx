import { Check, Music, TriangleAlert } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PlayButton } from "@/components/library/play-button";
import { useChooseSound, useStorySound } from "@/features/stories/hooks";
import { formatDuration, humanize } from "@/lib/format";
import type { SoundMatchRow, SoundReference, SoundSlot } from "@/lib/api/types";
import { CheckSection } from "./check-list";
import { LoadError } from "./load-error";

interface Props {
  storyId: string;
  live: boolean;
  canEdit: boolean;
  onRemix?: () => void;
}

/** One place in the mix: its candidates, with a choice (or no sound). */
function SlotCard({ slot, storyId, canEdit }: { slot: SoundSlot; storyId: string; canEdit: boolean }) {
  const choose = useChooseSound(storyId);
  const pick = (freesoundId: number | null) => choose.mutate({ slotId: slot.id, freesoundId });
  const disabled = !canEdit || choose.isPending;
  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          {slot.label}
          <Badge variant="outline">{slot.role}</Badge>
        </CardTitle>
        <p className="truncate text-xs text-muted-foreground" title={slot.query}>{slot.query}</p>
      </CardHeader>
      <CardContent className="space-y-1">
        {slot.candidates.length === 0 && <p className="text-sm text-muted-foreground">No options found.</p>}
        {slot.candidates.map((c) => {
          const chosen = slot.chosen === c.freesound_id;
          return (
            <div key={c.freesound_id} className="flex items-center gap-2">
              <PlayButton src={c.preview} />
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm" title={c.name}>{c.name}</div>
                <div className="text-xs text-muted-foreground">{formatDuration(c.duration)}</div>
              </div>
              <Badge variant="outline" className="hidden sm:inline-flex">{c.license}</Badge>
              <Button size="sm" variant={chosen ? "default" : "outline"} disabled={disabled} onClick={() => pick(c.freesound_id)}>
                {chosen ? <Check /> : null} {chosen ? "Using" : "Use"}
              </Button>
            </div>
          );
        })}
        <div className="flex items-center gap-2 pt-1">
          <span className="min-w-0 flex-1 text-sm text-muted-foreground">No sound</span>
          <Button size="sm" variant={slot.chosen === null ? "default" : "outline"} disabled={disabled} onClick={() => pick(null)}>
            {slot.chosen === null && <Check />} {slot.chosen === null ? "Using" : "Use"}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

function shortViews(n: number): string {
  if (n >= 1_000_000) return `${+(n / 1_000_000).toFixed(1)}M views`;
  if (n >= 1_000) return `${Math.round(n / 1_000)}K views`;
  return `${n} views`;
}

function mmss(ms: number): string {
  const s = Math.floor(ms / 1000);   // round down: start the song no later than the reel does
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** The reels the sound was learnt from and what it set. */
function ReferenceCard({ reference }: { reference: SoundReference }) {
  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle>Matched to reference reels</CardTitle>
        <p className="text-sm text-muted-foreground">Learnt from {reference.label}</p>
      </CardHeader>
      <CardContent className="space-y-3">
        {reference.reels.length > 0 && (
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
            {reference.reels.map((r) => {
              const name = r.creator ? `@${r.creator}` : r.id;
              return (
                <span key={r.id} className="break-all">
                  {r.url ? (
                    <a href={r.url} target="_blank" rel="noreferrer" className="underline underline-offset-2">{name}</a>
                  ) : name}
                  {r.views != null && <span className="text-muted-foreground"> · {shortViews(r.views)}</span>}
                </span>
              );
            })}
          </div>
        )}
        {reference.applied.length > 0 && (
          <dl className="divide-y rounded-lg border text-sm">
            {reference.applied.map((a, i) => (
              <div key={`${a.label}:${i}`} className="flex flex-wrap justify-between gap-x-4 gap-y-0.5 px-3 py-1.5">
                <dt className="text-muted-foreground">{a.label}</dt>
                <dd className="break-words">{a.value}</dd>
              </div>
            ))}
          </dl>
        )}
        {reference.notes.map((n, i) => (
          <p key={i} className="text-xs text-muted-foreground">{n}</p>
        ))}
      </CardContent>
    </Card>
  );
}

/** The Instagram tracks the reference reels use: added when posting, never in our file. */
function TrackAlerts({ reference, music, storyId, canEdit }: {
  reference: SoundReference; music: SoundSlot | null; storyId: string; canEdit: boolean;
}) {
  const choose = useChooseSound(storyId);
  return (
    <>
      {reference.tracks.map((t, i) => (
        <Alert key={`${t.reel}:${t.title}:${i}`}>
          <Music />
          <AlertTitle>On Instagram, add: {t.artist ? `${t.title} by ${t.artist}` : t.title}</AlertTitle>
          <AlertDescription>
            <p>Add it from Instagram&apos;s music library when you post. It&apos;s never in our file.</p>
            {t.start_ms != null && <p>The reel starts the song at {mmss(t.start_ms)}.</p>}
            {t.url && (
              <a href={t.url} target="_blank" rel="noreferrer" className="underline underline-offset-2">Open the reel</a>
            )}
            {i === 0 && music && (
              <div className="space-y-1 pt-2">
                {music.chosen !== null ? (
                  <>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={!canEdit || choose.isPending}
                      onClick={() => choose.mutate({ slotId: music.id, freesoundId: null })}
                    >
                      Leave out our music bed
                    </Button>
                    <p className="text-xs">So the two don&apos;t play together. Then update the mix.</p>
                  </>
                ) : (
                  <p className="text-xs">Our music bed is left out for it.</p>
                )}
              </div>
            )}
          </AlertDescription>
        </Alert>
      ))}
    </>
  );
}

/** Our mix measured like the reference. */
function MatchTable({ rows }: { rows: SoundMatchRow[] }) {
  return (
    <section className="space-y-2">
      <h4 className="text-sm font-semibold">Our mix next to the reference</h4>
      <div className="overflow-x-auto rounded-xl border">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b text-left text-xs text-muted-foreground">
              <th className="px-3 py-1.5 font-medium">Measure</th>
              <th className="px-3 py-1.5 font-medium">Reference</th>
              <th className="px-3 py-1.5 font-medium">Ours</th>
              <th className="w-8 px-3 py-1.5" aria-label="Status" />
            </tr>
          </thead>
          <tbody className="divide-y">
            {rows.map((r) => (
              <tr key={r.id}>
                <td className="px-3 py-1.5">{r.label}</td>
                <td className="whitespace-nowrap px-3 py-1.5">{r.reference}</td>
                <td className="whitespace-nowrap px-3 py-1.5">{r.ours}</td>
                <td className="px-3 py-1.5">
                  {r.ok === true && <Check className="size-4 text-green-600" aria-label="Matches" />}
                  {r.ok === false && <TriangleAlert className="size-4 text-amber-500" aria-label="Off" />}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

const GRID = "grid grid-cols-1 gap-3 xl:grid-cols-2";

/** The sound step's content: the music bed, the turn hits, and each part's ambience and effects. */
export function SoundView({ storyId, live, canEdit, onRemix }: Props) {
  const sound = useStorySound(storyId, true, live);

  if (sound.isPending) {
    return (
      <div className="space-y-3">
        <Skeleton className="h-48 w-full rounded-xl" />
        <Skeleton className="h-48 w-full rounded-xl" />
      </div>
    );
  }
  if (sound.isError) {
    return <LoadError what="the sound" error={sound.error} onRetry={() => sound.refetch()} retrying={sound.isFetching} />;
  }

  const { music, hits, parts, mix_stale, reference } = sound.data;
  const slot = (s: SoundSlot) => <SlotCard key={s.id} slot={s} storyId={storyId} canEdit={canEdit} />;

  return (
    <div className="space-y-6">
      {mix_stale && (
        <Alert>
          <TriangleAlert />
          <AlertTitle>Your picks changed since the last mix</AlertTitle>
          <AlertDescription>The parts still play the old mix until you update it.</AlertDescription>
          <div className="col-start-2 pt-2">
            <Button size="sm" disabled={!onRemix} onClick={onRemix}>Update the mix</Button>
          </div>
        </Alert>
      )}

      {reference && (
        <section className="space-y-3">
          <ReferenceCard reference={reference} />
          <TrackAlerts reference={reference} music={music} storyId={storyId} canEdit={canEdit} />
        </section>
      )}

      {music && (
        <section className="space-y-2">
          <h3 className="text-sm font-semibold">Music bed</h3>
          <div className={GRID}>{slot(music)}</div>
        </section>
      )}

      {hits.length > 0 && (
        <section className="space-y-2">
          <h3 className="text-sm font-semibold">{reference ? "Hits" : "Turn hits"}</h3>
          <div className={GRID}>{hits.map(slot)}</div>
        </section>
      )}

      {parts.length > 0 && (
        <Tabs defaultValue={String(parts[0].part)}>
          <TabsList className="flex-wrap group-data-horizontal/tabs:h-auto">
            {parts.map((p) => (
              <TabsTrigger key={p.part} value={String(p.part)}>Part {p.part}</TabsTrigger>
            ))}
          </TabsList>
          {parts.map((p) => (
            <TabsContent key={p.part} value={String(p.part)} className="space-y-4 pt-3">
              {p.audio && (
                <div className="flex items-center gap-2">
                  <PlayButton src={p.audio} />
                  <span className="text-sm">Play the mix</span>
                </div>
              )}
              <CheckSection title="Reel study sound numbers (advice)" checks={p.checks} />
              {p.match.length > 0 && <MatchTable rows={p.match} />}
              {p.slots.length > 0 && <div className={GRID}>{p.slots.map(slot)}</div>}
              {p.hits.length > 0 && (
                <ul className="divide-y rounded-xl border">
                  {p.hits.map((h) => (
                    <li key={`${h.at}:${h.scene}:${h.line}:${h.t}`} className="flex items-center gap-2 px-3 py-2">
                      <span className="min-w-0 flex-1 text-sm">
                        {h.at !== "line" && (
                          <span className="text-xs text-muted-foreground">
                            {h.at === "cut" ? `Cut at ${h.t != null ? h.t.toFixed(1) : "?"} s` : "The end"}
                            {h.text ? " · " : ""}
                          </span>
                        )}
                        {h.text}
                      </span>
                      <Badge variant="secondary">{humanize(h.type)}</Badge>
                    </li>
                  ))}
                </ul>
              )}
            </TabsContent>
          ))}
        </Tabs>
      )}
    </div>
  );
}
