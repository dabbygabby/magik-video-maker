import { useEffect, useRef } from "react";
import { Controller, useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { FieldGroup } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { FormField } from "@/components/forms/form-field";
import { LookSelect } from "@/components/library/look-select";
import { OptionSelect } from "@/components/library/option-select";
import { Switch } from "@/components/ui/switch";
import { useTemplates } from "@/features/templates/hooks";
import { useChannels } from "@/features/channels/hooks";
import { useLibraryItems } from "@/features/library/hooks";
import { useCreateStory, useStories, useSuggestKind } from "@/features/stories/hooks";
import { AUTO_TEMPLATE, NEW_CAST, NO_CHANNEL, createStorySchema, type CreateStoryValues } from "@/features/stories/schemas";
import type { CreateStoryRequest, Goal } from "@/lib/api/types";
import { LANGUAGES } from "@/features/stories/languages";
import { PACES, PACE_TEMPLATE_HINT, goalDefaults, paceLabel, toAskChoices } from "@/features/stories/goals";
import { AsksPicker } from "./asks-picker";
import { MECHANICS } from "@/features/stories/mechanics";
import { AUTO_LENGTH, DEFAULT_FORMAT, GOALS, DEFAULT_PRODUCTION, FORMATS, LENGTH_OPTIONS, PRODUCTIONS, formatLabel, genreLabel, lengthFromValue } from "@/lib/kinds";
import { SourceSelect } from "./source-select";

function toSource(v: CreateStoryValues): CreateStoryRequest["source"] {
  return v.sourceKind === "transcript" ? { kind: "transcript", transcript: v.transcript } : { kind: "brief", brief: v.brief };
}

function toRequest(v: CreateStoryValues, templated: boolean): CreateStoryRequest {
  return {
    ...(templated ? { from_templates: v.fromTemplates, template: v.fromTemplates && v.template !== AUTO_TEMPLATE ? v.template : null } : {}),
    title: v.title,
    ...(v.channel !== NO_CHANNEL ? { channel: v.channel } : {}),
    look: v.look,
    parts: v.parts,
    language: v.language,
    length_s: v.length,
    format: v.format,
    production: v.production,
    goal: v.goal,
    asks: toAskChoices(v.asks),
    pace: v.pace === "default" ? null : v.pace,
    ...(v.mechanic !== "none" ? { mechanic: v.mechanic } : {}),
    ...(v.parts === 1 && v.telling.trim() ? { telling: v.telling.trim() } : {}),
    ...(v.castFrom !== NEW_CAST ? { cast_from: v.castFrom } : {}),
    source: toSource(v),
  };
}

const MIN_BRIEF_CHARS = 80;
const SUGGEST_DELAY_MS = 1500;

export function CreateStoryForm() {
  const create = useCreateStory();
  const {
    register,
    control,
    setValue,
    handleSubmit,
    formState: { errors },
  } = useForm<CreateStoryValues>({
    resolver: zodResolver(createStorySchema),
    defaultValues: { channel: NO_CHANNEL, title: "", look: "", castFrom: NEW_CAST, parts: 3, language: "hinglish", length: null, format: DEFAULT_FORMAT, mechanic: "none", production: DEFAULT_PRODUCTION, goal: "story", asks: "writer", pace: "default", sourceKind: "transcript", transcript: "", brief: "", telling: "", fromTemplates: true, template: AUTO_TEMPLATE },
  });

  const [language, format, sourceKind, transcript, brief, parts, look, castFrom] = useWatch({
    control,
    name: ["language", "format", "sourceKind", "transcript", "brief", "parts", "look", "castFrom"],
  });
  const { data: stories } = useStories();
  const channels = useChannels();
  const voices = useLibraryItems("voices");
  const channelId = useWatch({ control, name: "channel" });
  const channel = channels.data?.find((c) => c.id === channelId);
  const channelOptions = [
    { value: NO_CHANNEL, label: "No channel" },
    ...(channels.data ?? []).map((c) => ({ value: c.id, label: c.name })),
  ];
  const narratorName = channel?.defaults.narrator ? (voices.data?.find((v) => v.id === channel.defaults.narrator)?.name ?? channel.defaults.narrator) : null;
  const pickChannel = (id: string) => {
    setValue("channel", id);
    const c = channels.data?.find((x) => x.id === id);
    if (!c) return;
    formatTouched.current = true;
    setValue("language", c.language);
    if (c.defaults.look) setValue("look", c.defaults.look);
    setValue("format", c.defaults.format);
    setValue("production", c.defaults.production);
    setValue("parts", c.defaults.parts);
    setValue("length", c.defaults.length_s);
    const goal = c.defaults.goal ?? "story";
    setValue("goal", goal);
    setValue("asks", goalDefaults(c, goal).asks);
    setValue("pace", "default");
  };
  const pickGoal = (goal: Goal) => {
    setValue("goal", goal);
    setValue("asks", goalDefaults(channel, goal).asks);
    setValue("pace", "default");
  };
  const templates = useTemplates(channel ? channel.id : "none-selected-channel");
  const templated = parts === 1 && !!channel && (templates.data?.length ?? 0) > 0;
  const fromTemplates = useWatch({ control, name: "fromTemplates" });
  const templateOptions = [
    { value: AUTO_TEMPLATE, label: "Let Claude pick 3 (default)" },
    ...(templates.data ?? []).map((t) => ({ value: t.id, label: t.name || t.id })),
  ];
  const goal = useWatch({ control, name: "goal" });
  const offers = channel?.offers ?? [];
  const goalPace = goalDefaults(channel, goal).pace;
  const paceItems = [{ value: "default", label: `Goal's default (${paceLabel(goalPace)})` }, ...PACES.map((p) => ({ value: p.value, label: p.label }))];
  const castOptions = [
    { value: NEW_CAST, label: "A new cast, drawn for this story" },
    ...(stories ?? [])
      .filter((s) => s.look === look && s.steps.some((st) => st.name === "cast" && st.status === "approved"))
      .map((s) => ({ value: s.id, label: s.title || s.id })),
  ];
  const castKnown = castOptions.some((o) => o.value === castFrom);
  useEffect(() => {
    if (castFrom !== NEW_CAST && !castKnown) setValue("castFrom", NEW_CAST);
  }, [castFrom, castKnown, setValue]);
  const suggest = useSuggestKind();
  const formatTouched = useRef(false);
  const { mutate: suggestKind } = suggest;

  // Once a source is chosen (or a brief typed), Claude suggests a format, unless the creator already picked one.
  const sourceText = sourceKind === "transcript" ? transcript : brief.trim();
  const sourceReady = sourceKind === "transcript" ? !!transcript : sourceText.length >= MIN_BRIEF_CHARS;
  useEffect(() => {
    if (!sourceReady) return;
    const timer = setTimeout(
      () =>
        suggestKind(
          sourceKind === "transcript" ? { kind: "transcript", transcript: sourceText } : { kind: "brief", brief: sourceText },
          {
            onSuccess: (r) => {
              if (!formatTouched.current) setValue("format", r.format);
            },
          },
        ),
      SUGGEST_DELAY_MS,
    );
    return () => clearTimeout(timer);
  }, [sourceReady, sourceKind, sourceText, suggestKind, setValue]);

  return (
    <Card className="mx-auto max-w-2xl">
      <CardHeader>
        <CardTitle>New story</CardTitle>
        <CardDescription>You review every step before the next one runs.</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleSubmit((v) => create.mutate(toRequest(v, templated)))} className="grid gap-6">
          <FieldGroup>
            <FormField
              label="Channel"
              htmlFor="story-channel"
              description={
                channel
                  ? `${genreLabel(channel.genre)} · narrator ${narratorName ?? "not set"}`
                  : "A channel sets the language, look, kind and length below; you can still change them."
              }
            >
              <OptionSelect id="story-channel" className="w-full" items={channelOptions} value={channelId} onValueChange={pickChannel} />
            </FormField>
            <FormField label="Title" htmlFor="story-title" error={errors.title} description="Leave empty and the story bible names it">
              <Input id="story-title" autoComplete="off" aria-invalid={!!errors.title} {...register("title")} />
            </FormField>
            <FormField label="Look" htmlFor="story-look" error={errors.look}>
              <Controller
                control={control}
                name="look"
                render={({ field }) => (
                  <LookSelect id="story-look" className="w-full" value={field.value} onValueChange={field.onChange} invalid={!!errors.look} />
                )}
              />
            </FormField>
            <FormField
              label="Cast and sets"
              htmlFor="story-cast-from"
              error={errors.castFrom}
              description="Bring back an earlier story's characters and places in this look: their drawings are reused as they are, and the story is written for them."
            >
              <Controller
                control={control}
                name="castFrom"
                render={({ field }) => (
                  <OptionSelect id="story-cast-from" className="w-full" items={castOptions} value={field.value} onValueChange={field.onChange} disabled={!look} />
                )}
              />
            </FormField>
            <FormField label="Parts" htmlFor="story-parts" error={errors.parts}>
              <Controller
                control={control}
                name="parts"
                render={({ field }) => (
                  <ToggleGroup
                    id="story-parts"
                    variant="outline"
                    value={[String(field.value)]}
                    onValueChange={(v) => v[0] && field.onChange(Number(v[0]))}
                  >
                    <ToggleGroupItem value="1">1 reel</ToggleGroupItem>
                    <ToggleGroupItem value="3">3-part series</ToggleGroupItem>
                  </ToggleGroup>
                )}
              />
            </FormField>
            <FormField label="Language" htmlFor="story-language" error={errors.language} description={LANGUAGES.find((l) => l.value === language)?.hint}>
              <Controller
                control={control}
                name="language"
                render={({ field }) => (
                  <ToggleGroup
                    id="story-language"
                    variant="outline"
                    value={[field.value]}
                    onValueChange={(v) => v[0] && field.onChange(v[0])}
                  >
                    {LANGUAGES.map((l) => (
                      <ToggleGroupItem key={l.value} value={l.value}>{l.label}</ToggleGroupItem>
                    ))}
                  </ToggleGroup>
                )}
              />
            </FormField>
            <FormField label="Format" htmlFor="story-format" error={errors.format} description={FORMATS.find((o) => o.value === format)?.hint}>
              <Controller
                control={control}
                name="format"
                render={({ field }) => (
                  <OptionSelect
                    id="story-format"
                    className="w-full"
                    items={FORMATS}
                    value={field.value}
                    onValueChange={(v) => {
                      formatTouched.current = true;
                      field.onChange(v);
                    }}
                  />
                )}
              />
              {suggest.isPending && (
                <p className="flex items-center gap-2 text-sm text-muted-foreground"><Spinner /> Reading the source…</p>
              )}
              {!suggest.isPending && suggest.data && (
                <p className="text-sm text-muted-foreground">Claude suggests {formatLabel(suggest.data.format)}: {suggest.data.why}</p>
              )}
            </FormField>
            <FormField label="Length" htmlFor="story-length" error={errors.length} description="Claude decides how long each part needs (20 s to 2 min) after reading the story; pick a length to set it yourself.">
              <Controller
                control={control}
                name="length"
                render={({ field }) => (
                  <OptionSelect
                    id="story-length"
                    className="w-full"
                    items={LENGTH_OPTIONS}
                    value={field.value == null ? AUTO_LENGTH : String(field.value)}
                    onValueChange={(v) => field.onChange(lengthFromValue(v))}
                  />
                )}
              />
              {!suggest.isPending && suggest.data && (
                <p className="text-sm text-muted-foreground">Claude suggests about {suggest.data.length_s} s; leave “Claude decides” to let the writer choose after reading the whole story.</p>
              )}
            </FormField>
            <FormField label="Goal" htmlFor="story-goal" error={errors.goal} description={GOALS.find((g) => g.value === goal)?.hint}>
              <OptionSelect id="story-goal" className="w-72" items={GOALS} value={goal} onValueChange={(v) => pickGoal(v as Goal)} />
            </FormField>
            <FormField label="Asks" htmlFor="story-asks-middle" description="What the reel asks the viewer to do.">
              <Controller
                control={control}
                name="asks"
                render={({ field }) => <AsksPicker idPrefix="story-asks" value={field.value} offers={offers} onChange={field.onChange} />}
              />
            </FormField>
            <FormField label="Pace" htmlFor="story-pace" error={errors.pace} description={PACE_TEMPLATE_HINT}>
              <Controller
                control={control}
                name="pace"
                render={({ field }) => (
                  <OptionSelect id="story-pace" className="w-72" items={paceItems} value={field.value} onValueChange={field.onChange} />
                )}
              />
              <p className="text-xs text-muted-foreground">{PACES.map((p) => `${p.label}: ${p.hint}`).join(" · ")}</p>
            </FormField>
            <FormField label="Mechanic" htmlFor="story-mechanic" error={errors.mechanic} description="An extra the story is built around, if any.">
              <Controller
                control={control}
                name="mechanic"
                render={({ field }) => (
                  <OptionSelect id="story-mechanic" items={MECHANICS} value={field.value} onValueChange={field.onChange} className="w-72" />
                )}
              />
            </FormField>
            <FormField label="Production" htmlFor="story-production" error={errors.production} description="Only animated reels can be made for now.">
              <Controller
                control={control}
                name="production"
                render={({ field }) => (
                  <ToggleGroup
                    id="story-production"
                    variant="outline"
                    className="flex-wrap"
                    value={[field.value]}
                    onValueChange={(v) => v[0] && field.onChange(v[0])}
                  >
                    {PRODUCTIONS.map((p) => (
                      <ToggleGroupItem key={p.value} value={p.value} disabled={p.disabled}>
                        {p.label}{p.disabled && " · not yet"}
                      </ToggleGroupItem>
                    ))}
                  </ToggleGroup>
                )}
              />
            </FormField>
            <Controller
              control={control}
              name="sourceKind"
              render={({ field: kind }) => (
                <Tabs value={kind.value} onValueChange={kind.onChange}>
                  <TabsList>
                    <TabsTrigger value="transcript">Transcript</TabsTrigger>
                    <TabsTrigger value="brief">Brief</TabsTrigger>
                  </TabsList>
                  <TabsContent value="transcript" className="pt-2">
                    <FormField
                      label="Source transcript"
                      htmlFor="story-transcript"
                      error={errors.transcript}
                      description="One of your videos' transcripts (.srt, .vtt or .json)."
                    >
                      <Controller
                        control={control}
                        name="transcript"
                        render={({ field }) => (
                          <SourceSelect id="story-transcript" value={field.value} onValueChange={field.onChange} invalid={!!errors.transcript} />
                        )}
                      />
                    </FormField>
                  </TabsContent>
                  <TabsContent value="brief" className="pt-2">
                    <FormField
                      label="Brief"
                      htmlFor="story-brief"
                      error={errors.brief}
                      description="Paste notes, an article or a script: Claude turns it into the story."
                    >
                      <Textarea id="story-brief" rows={10} aria-invalid={!!errors.brief} {...register("brief")} />
                    </FormField>
                  </TabsContent>
                </Tabs>
              )}
            />
            {templated && (
              <FormField
                label="Write on a winning reel's skeleton"
                htmlFor="story-from-templates"
                description={`${templates.data?.length} template${templates.data?.length === 1 ? "" : "s"} for this channel: the story follows a proven reel's beats, hook and ending, in a new world.`}
              >
                <Controller
                  control={control}
                  name="fromTemplates"
                  render={({ field }) => <Switch id="story-from-templates" checked={field.value} onCheckedChange={field.onChange} />}
                />
                {fromTemplates && (
                  <Controller
                    control={control}
                    name="template"
                    render={({ field }) => (
                      <OptionSelect id="story-template" className="mt-2 w-full" items={templateOptions} value={field.value} onValueChange={field.onChange} />
                    )}
                  />
                )}
              </FormField>
            )}
            {parts === 1 && (
              <FormField
                label="Your telling (optional)"
                htmlFor="story-telling"
                error={errors.telling}
                description="How you'd tell it, in a few lines: what happens, the joke you see in it. One-part reels are written by the writers' room: it researches the topic, models a winning reel and writes three takes for you to pick from."
              >
                <Textarea id="story-telling" rows={4} maxLength={4000} aria-invalid={!!errors.telling} {...register("telling")} />
              </FormField>
            )}
          </FieldGroup>
          <div>
            <Button type="submit" disabled={create.isPending}>
              {create.isPending && <Spinner />} Create story
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
