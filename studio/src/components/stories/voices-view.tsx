import { useState } from "react";
import { Wand2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { OptionSelect } from "@/components/library/option-select";
import { PlayButton } from "@/components/library/play-button";
import { useKeepVoice, useSetCharacterVoice, useSetNarrator, useStoryVoices } from "@/features/stories/hooks";
import { formatDuration } from "@/lib/format";
import type { CharacterVoice, SceneRef, VoicedScene, VoiceRef } from "@/lib/api/types";
import { DesignVoiceDialog } from "./design-voice-dialog";
import { CheckSection } from "./check-list";
import { LoadError } from "./load-error";

const NARRATOR = "__narrator__"; // the "no voice of their own" choice

interface Props {
  storyId: string;
  live: boolean;
  canEdit: boolean;
  onRedoScene?: (item: { ref: SceneRef; label: string }) => void;
}

function PreviewRow({ storyId, character }: { storyId: string; character: CharacterVoice }) {
  const keep = useKeepVoice(storyId);
  const previews = character.design?.previews ?? [];
  if (previews.length === 0) return null;
  return (
    <div className="space-y-2 bg-muted/40 px-3 py-3">
      <div className="text-sm font-medium">New voices to try</div>
      <ul className="flex flex-wrap gap-3">
        {previews.map((p, i) => {
          const keeping = keep.isPending && keep.variables?.generated_voice_id === p.generated_voice_id;
          return (
            <li key={p.generated_voice_id} className="flex items-center gap-2 rounded-lg border bg-background p-2">
              <PlayButton src={p.audio} />
              <span className="text-sm">Option {i + 1}</span>
              <Button size="sm" variant="outline" disabled={keep.isPending} onClick={() => keep.mutate({ characterId: character.id, generated_voice_id: p.generated_voice_id })}>
                {keeping && <Spinner />} Keep
              </Button>
            </li>
          );
        })}
      </ul>
      <p className="text-xs text-muted-foreground">These come from ElevenLabs Voice Design. Keeping one saves it to your library and gives it to {character.name}.</p>
    </div>
  );
}

function SceneRow({ part, scene, audio, onRedo }: { part: number; scene: VoicedScene; audio: string | null; onRedo?: Props["onRedoScene"] }) {
  const label = `part ${part} · ${scene.id}`;
  return (
    <li className="space-y-2 p-3">
      <div className="flex flex-wrap items-center gap-2">
        {audio && <PlayButton src={`${audio}#t=${scene.start},${scene.end}`} />}
        <span className="text-sm font-medium">{scene.id}</span>
        <span className="text-xs text-muted-foreground">{scene.place}</span>
        {scene.note && <Badge variant="secondary">Direction: {scene.note}</Badge>}
        {scene.takes > 0 && <Badge variant="outline">Take {scene.takes + 1}</Badge>}
        {onRedo && (
          <Button size="sm" variant="outline" className="ml-auto" onClick={() => onRedo({ ref: { kind: "scene", part, id: scene.id }, label })}>
            Redo scene
          </Button>
        )}
      </div>
      <ul className="space-y-1 pl-1">
        {scene.lines.map((l, i) => (
          <li key={i} className="text-sm">
            <span className="mr-2 text-xs text-muted-foreground">{l.speaker}</span>
            {l.hinglish}
          </li>
        ))}
      </ul>
    </li>
  );
}

/** The voices step's content: who speaks in which voice, and the narrated parts scene by scene. */
export function VoicesView({ storyId, live, canEdit, onRedoScene }: Props) {
  const voices = useStoryVoices(storyId, true, live);
  const setNarrator = useSetNarrator(storyId);
  const setCharacter = useSetCharacterVoice(storyId);
  const [designing, setDesigning] = useState<CharacterVoice | null>(null);
  const [designOpen, setDesignOpen] = useState(false);

  if (voices.isPending) {
    return (
      <div className="space-y-3">
        <Skeleton className="h-40 w-full rounded-xl" />
        <Skeleton className="h-64 w-full rounded-xl" />
      </div>
    );
  }
  if (voices.isError) {
    return <LoadError what="the voices" error={voices.error} onRetry={() => voices.refetch()} retrying={voices.isFetching} />;
  }

  const { narrator, characters, parts, library } = voices.data;
  const libraryOptions = (current: VoiceRef | null) => {
    const all = current && !library.some((v) => v.library_id === current.library_id) ? [current, ...library] : library;
    return all.map((v) => ({ value: v.library_id, label: v.name }));
  };
  const characterOptions = (c: CharacterVoice) => [{ value: NARRATOR, label: "Narrator reads it" }, ...libraryOptions(c.voice)];
  const voiced = parts.some((p) => p.audio);

  return (
    <div className="space-y-6">
      <section className="space-y-2">
        <h3 className="text-sm font-semibold">Who speaks</h3>
        <ul className="divide-y overflow-hidden rounded-xl border">
          <li className="flex flex-wrap items-center gap-3 px-3 py-2">
            {narrator.sample ? <PlayButton src={narrator.sample} /> : <span className="size-7" />}
            <div className="min-w-32 flex-1">
              <div className="text-sm font-medium">Narrator</div>
              <div className="text-xs text-muted-foreground">Reads the story and anyone without a voice</div>
            </div>
            <OptionSelect
              items={libraryOptions(narrator)}
              value={narrator.library_id}
              onValueChange={(id) => setNarrator.mutate(id)}
              disabled={!canEdit || setNarrator.isPending}
              className="w-56"
            />
          </li>
          {characters.map((c) => (
            <li key={c.id}>
              <div className="flex flex-wrap items-center gap-3 px-3 py-2">
                {c.voice?.sample ? <PlayButton src={c.voice.sample} /> : <span className="size-7" />}
                <div className="min-w-32 flex-1">
                  <div className="text-sm font-medium">{c.name}</div>
                  <div className="text-xs text-muted-foreground">
                    {c.role} · {c.lines} {c.lines === 1 ? "line" : "lines"}
                  </div>
                </div>
                <OptionSelect
                  items={characterOptions(c)}
                  value={c.voice?.library_id ?? NARRATOR}
                  onValueChange={(id) => setCharacter.mutate({ characterId: c.id, libraryId: id === NARRATOR ? null : id })}
                  disabled={!canEdit || setCharacter.isPending}
                  className="w-56"
                />
                <Button
                  variant="outline"
                  size="sm"
                  disabled={!canEdit}
                  onClick={() => {
                    setDesigning(c);
                    setDesignOpen(true);
                  }}
                >
                  <Wand2 /> Design a voice
                </Button>
              </div>
              <PreviewRow storyId={storyId} character={c} />
            </li>
          ))}
        </ul>
      </section>

      <section className="space-y-2">
        <h3 className="text-sm font-semibold">Narration</h3>
        {!voiced && <p className="text-sm text-muted-foreground">Run the step to narrate the parts.</p>}
        {voiced && (
          <Tabs defaultValue={String(parts[0]?.part ?? 1)}>
            <TabsList className="flex-wrap group-data-horizontal/tabs:h-auto">
              {parts.map((p) => (
                <TabsTrigger key={p.part} value={String(p.part)}>Part {p.part}</TabsTrigger>
              ))}
            </TabsList>
            {parts.map((p) => (
              <TabsContent key={p.part} value={String(p.part)} className="space-y-3 pt-3">
                {p.audio ? (
                  <div className="flex items-center gap-2">
                    <PlayButton src={p.audio} />
                    <span className="text-sm">Whole part{p.duration != null && <span className="text-muted-foreground"> · {formatDuration(p.duration)}</span>}</span>
                  </div>
                ) : (
                  <p className="text-sm text-muted-foreground">This part is not narrated yet.</p>
                )}
                <CheckSection title="Reel study voice numbers (advice)" checks={p.checks} />
                <ul className="divide-y rounded-xl border">
                  {p.scenes.map((s) => (
                    <SceneRow key={s.id} part={p.part} scene={s} audio={p.audio} onRedo={onRedoScene} />
                  ))}
                </ul>
              </TabsContent>
            ))}
          </Tabs>
        )}
      </section>

      <DesignVoiceDialog storyId={storyId} character={designing} open={designOpen} onOpenChange={setDesignOpen} />
    </div>
  );
}
