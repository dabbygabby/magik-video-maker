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
import { useCreateStory } from "@/features/stories/hooks";
import { createStorySchema, type CreateStoryValues } from "@/features/stories/schemas";
import type { CreateStoryRequest } from "@/lib/api/types";
import { LANGUAGES } from "@/features/stories/languages";
import { SourceSelect } from "./source-select";

function toRequest(v: CreateStoryValues): CreateStoryRequest {
  return {
    title: v.title,
    look: v.look,
    parts: v.parts,
    language: v.language,
    source: v.sourceKind === "transcript" ? { kind: "transcript", transcript: v.transcript } : { kind: "brief", brief: v.brief },
  };
}

export function CreateStoryForm() {
  const create = useCreateStory();
  const {
    register,
    control,
    handleSubmit,
    formState: { errors },
  } = useForm<CreateStoryValues>({
    resolver: zodResolver(createStorySchema),
    defaultValues: { title: "", look: "", parts: 3, language: "hinglish", sourceKind: "transcript", transcript: "", brief: "" },
  });

  const language = useWatch({ control, name: "language" });
  return (
    <Card className="mx-auto max-w-2xl">
      <CardHeader>
        <CardTitle>New story</CardTitle>
        <CardDescription>You review every step before the next one runs.</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleSubmit((v) => create.mutate(toRequest(v)))} className="grid gap-6">
          <FieldGroup>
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
