import { useState } from "react";
import { Terminal } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { MarkPostedButton } from "@/components/stories/mark-posted-dialog";
import { MakeItButton } from "@/components/stories/make-it-button";
import { OptionSelect } from "@/components/library/option-select";
import { useChannels, useSetStoryChannel } from "@/features/channels/hooks";
import { useSetStoryKind, useSetStoryLanguage, useSetStoryLength } from "@/features/stories/hooks";
import { LANGUAGES, languageLabel } from "@/features/stories/languages";
import { AUTO_LENGTH, FORMATS, GOALS, LENGTH_OPTIONS, PRODUCTIONS, formatLabel, lengthFromValue, lengthLabel, productionLabel, genreLabel } from "@/lib/kinds";
import { humanize } from "@/lib/format";
import { ReelSettingsDialog } from "@/components/stories/reel-settings-dialog";
import { asksText, paceLabel } from "@/features/stories/goals";
import { mechanicLabel } from "@/features/stories/mechanics";
import type { Story, StoryLanguage } from "@/lib/api/types";

const LANGUAGE_OPTIONS = LANGUAGES.map(({ value, label }) => ({ value, label }));

interface Kind {
  format: string;
  production: string;
}

export function StoryHeader({ story }: { story: Story }) {
  const setLanguage = useSetStoryLanguage(story.id);
  const setKind = useSetStoryKind(story.id);
  const setLength = useSetStoryLength(story.id);
  const channels = useChannels();
  const setChannel = useSetStoryChannel(story.id);
  const [pendingChannel, setPendingChannel] = useState<string | null | undefined>(undefined);
  const NO_CHANNEL = "none";
  const channelItems = [
    { value: NO_CHANNEL, label: "No channel" },
    ...(channels.data ?? []).map((c) => ({ value: c.id, label: c.name })),
  ];
  const applyChannel = (channel: string | null) => {
    setPendingChannel(undefined);
    setChannel.mutate(channel);
  };
  const chooseChannel = (value: string) => {
    const channel = value === NO_CHANNEL ? null : value;
    if (channel === story.channel) return;
    if (scriptStarted) setPendingChannel(channel);
    else applyChannel(channel);
  };
  const [pendingLength, setPendingLength] = useState<number | null | undefined>(undefined);
  const [pending, setPending] = useState<StoryLanguage | null>(null);
  const [pendingKind, setPendingKind] = useState<Kind | null>(null);
  const running = story.steps.some((s) => s.status === "running");
  const scriptStarted = story.steps.find((s) => s.name === "script")?.status !== "not_started";

  const apply = (language: StoryLanguage) => {
    setPending(null);
    setLanguage.mutate(language);
  };
  const choose = (value: string) => {
    const language = value as StoryLanguage;
    if (language === story.language) return;
    if (scriptStarted) setPending(language);
    else apply(language);
  };

  const applyKind = (kind: Kind) => {
    setPendingKind(null);
    setKind.mutate(kind);
  };
  const chooseKind = (kind: Kind) => {
    if (kind.format === story.format && kind.production === story.production) return;
    if (scriptStarted) setPendingKind(kind);
    else applyKind(kind);
  };
  const applyLength = (length: number | null) => {
    setPendingLength(undefined);
    setLength.mutate(length);
  };
  const chooseLength = (value: string) => {
    const length = lengthFromValue(value);
    if (length === story.length_s) return;
    if (scriptStarted) setPendingLength(length);
    else applyLength(length);
  };
  const lengthValue = story.length_s == null ? AUTO_LENGTH : String(story.length_s);
  const error = setLanguage.error ?? setKind.error ?? setLength.error ?? setChannel.error;

  return (
    <div className="space-y-3">
      <div className="space-y-1">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h1 className="text-xl leading-tight font-semibold">{story.title || humanize(story.id)}</h1>
          <div className="flex items-center gap-2">
            <MarkPostedButton storyId={story.id} />
            <MakeItButton story={story} />
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="outline">{humanize(story.look)}</Badge>
          <Badge variant="secondary">{languageLabel(story.language)}</Badge>
          <Badge variant="secondary">{formatLabel(story.format)} · {productionLabel(story.production)}</Badge>
          <Badge variant="secondary">{lengthLabel(story.length_s, story.length_chosen)}</Badge>
          <span className="text-sm text-muted-foreground">{story.parts === 1 ? "1 reel" : `${story.parts} parts`}</span>
          <span className="text-xs text-muted-foreground">{story.id}</span>
          {story.genre && <Badge variant="secondary">{genreLabel(story.genre)}</Badge>}
          {story.mechanic && story.mechanic !== "none" && <Badge variant="secondary">{mechanicLabel(story.mechanic)}</Badge>}
          <Badge variant="secondary">{GOALS.find((g) => g.value === (story.goal ?? "story"))?.label ?? "Story"}</Badge>
          <span className="text-sm text-muted-foreground">
            {asksText(story.asks, channels.data?.find((c) => c.id === story.channel)?.offers ?? [])} · {paceLabel(story.pace_now ?? "measured")}
          </span>
          <ReelSettingsDialog story={story} disabled={running} />
          <OptionSelect
            items={channelItems.some((o) => o.value === (story.channel ?? NO_CHANNEL)) ? channelItems : [{ value: story.channel as string, label: story.channel as string }, ...channelItems]}
            value={story.channel ?? NO_CHANNEL}
            onValueChange={chooseChannel}
            disabled={running || setChannel.isPending}
            className="ml-auto h-7 w-36 text-xs"
          />
          <OptionSelect
            items={LANGUAGE_OPTIONS}
            value={story.language}
            onValueChange={choose}
            disabled={running || setLanguage.isPending}
            className="h-7 w-32 text-xs"
          />
          <OptionSelect
            items={lengthValue === AUTO_LENGTH || LENGTH_OPTIONS.some((l) => l.value === lengthValue) ? LENGTH_OPTIONS : [{ value: lengthValue, label: lengthLabel(story.length_s) }, ...LENGTH_OPTIONS]}
            value={lengthValue}
            onValueChange={chooseLength}
            disabled={running || setLength.isPending}
            className="h-7 w-32 text-xs"
          />
          <OptionSelect
            items={FORMATS}
            value={story.format}
            onValueChange={(format) => chooseKind({ format, production: story.production })}
            disabled={running || setKind.isPending}
            className="h-7 w-32 text-xs"
          />
          <OptionSelect
            items={PRODUCTIONS}
            value={story.production}
            onValueChange={(production) => chooseKind({ format: story.format, production })}
            disabled={running || setKind.isPending}
            className="h-7 w-40 text-xs"
          />
        </div>
      </div>
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error.message}</AlertDescription>
        </Alert>
      )}
      {story.origin === "terminal" && (
        <Alert>
          <Terminal />
          <AlertDescription>
            Made with the command line. Running a step here changes its files in work/{story.id}/.
          </AlertDescription>
        </Alert>
      )}
      <AlertDialog open={pending !== null} onOpenChange={(open) => !open && setPending(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Change the language?</AlertDialogTitle>
            <AlertDialogDescription>
              Changing the language marks the script and every step after it (hooks, retention check, storyboard, voices, sound,
              animation) out of date. Drawings stay.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={() => pending && apply(pending)}>Change language</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
      <AlertDialog open={pendingChannel !== undefined} onOpenChange={(open) => !open && setPendingChannel(undefined)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Change the channel?</AlertDialogTitle>
            <AlertDialogDescription>
              Changing the channel marks the script and every step after it (hooks, retention check, storyboard, voices, sound,
              animation) out of date. Drawings stay.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={() => pendingChannel !== undefined && applyChannel(pendingChannel)}>Change channel</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
      <AlertDialog open={pendingLength !== undefined} onOpenChange={(open) => !open && setPendingLength(undefined)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Change the length?</AlertDialogTitle>
            <AlertDialogDescription>
              Changing the length marks the script and every step after it (hooks, retention check, storyboard, voices, sound,
              animation) out of date. Drawings stay.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={() => pendingLength !== undefined && applyLength(pendingLength)}>Change length</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
      <AlertDialog open={pendingKind !== null} onOpenChange={(open) => !open && setPendingKind(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Change the kind of reel?</AlertDialogTitle>
            <AlertDialogDescription>
              Changing the kind marks the script and every step after it (hooks, retention check, storyboard, voices, sound,
              animation) out of date. Drawings stay.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={() => pendingKind && applyKind(pendingKind)}>Change kind</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
