import { useState } from "react";
import { Controller, useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { FieldGroup } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { FormField } from "@/components/forms/form-field";
import { TagInput } from "@/components/forms/tag-input";
import { LookSelect } from "@/components/library/look-select";
import { OptionSelect } from "@/components/library/option-select";
import { GoalDefaultsEditor } from "@/components/channels/goal-defaults-editor";
import { OffersEditor } from "@/components/channels/offers-editor";
import { useChannelOptions } from "@/features/channels/hooks";
import { ENDINGS, ID_PATTERN, WRITERS, channelSchema, slugify, type ChannelValues } from "@/features/channels/schemas";
import { useLibraryItems } from "@/features/library/hooks";
import { LANGUAGES } from "@/features/stories/languages";
import { AUTO_LENGTH, FORMATS, GOALS, LENGTH_OPTIONS, PRODUCTIONS, genreLabel, lengthFromValue } from "@/lib/kinds";

const NEW_GENRE = "__new";
const NO_VOICE = "none";

interface Props {
  mode: "create" | "edit";
  defaultValues: ChannelValues;
  pending: boolean;
  onSubmit: (values: ChannelValues) => void;
  /** Extra buttons next to Save (the edit page's Delete). */
  extra?: React.ReactNode;
}

const section = (title: string, description: string, body: React.ReactNode) => (
  <Card>
    <CardHeader>
      <CardTitle>{title}</CardTitle>
      <CardDescription>{description}</CardDescription>
    </CardHeader>
    <CardContent>
      <FieldGroup>{body}</FieldGroup>
    </CardContent>
  </Card>
);

export function ChannelForm({ mode, defaultValues, pending, onSubmit, extra }: Props) {
  const {
    register,
    control,
    setValue,
    setError,
    handleSubmit,
    formState: { errors },
  } = useForm<ChannelValues>({ resolver: zodResolver(channelSchema), defaultValues });
  const options = useChannelOptions();
  const voices = useLibraryItems("voices");
  const [idTouched, setIdTouched] = useState(false);
  const genre = useWatch({ control, name: "genre" });
  const language = useWatch({ control, name: "language" });
  const offers = useWatch({ control, name: "offers" });
  const genres = options.data?.genres ?? [];
  const [custom, setCustom] = useState(() => !!defaultValues.genre && options.data !== undefined && !genres.includes(defaultValues.genre));
  const genreItems = [...(genre && !custom && !genres.includes(genre) ? [genre] : []), ...genres].map((g) => ({ value: g, label: genreLabel(g) }));
  const narratorItems = [{ value: NO_VOICE, label: "No narrator set" }, ...(voices.data ?? []).filter((v) => !v.retired).map((v) => ({ value: v.id, label: v.name }))];
  const nameField = register("name");

  return (
    <form onSubmit={handleSubmit((v) => {
        if (mode === "create" && !ID_PATTERN.test(v.id)) {
          setError("id", { message: "2-40 lowercase letters, digits or dashes, starting with a letter or digit" });
          return;
        }
        onSubmit(v);
      })} className="mx-auto grid max-w-2xl gap-6">
      {section(
        "Basics",
        "What the channel is about and who it is for.",
        <>
          <FormField label="Name" htmlFor="channel-name" error={errors.name}>
            <Input
              id="channel-name"
              autoComplete="off"
              aria-invalid={!!errors.name}
              {...nameField}
              onChange={(e) => {
                nameField.onChange(e);
                if (mode === "create" && !idTouched) setValue("id", slugify(e.target.value), { shouldValidate: false });
              }}
            />
          </FormField>
          {mode === "create" && (
            <FormField label="ID" htmlFor="channel-id" error={errors.id} description="Lowercase letters, digits and dashes. It can't be changed later.">
              <Input id="channel-id" autoComplete="off" aria-invalid={!!errors.id} {...register("id", { onChange: () => setIdTouched(true) })} />
            </FormField>
          )}
          <FormField label="Language" htmlFor="channel-language" error={errors.language} description={LANGUAGES.find((l) => l.value === language)?.hint}>
            <Controller
              control={control}
              name="language"
              render={({ field }) => (
                <ToggleGroup id="channel-language" variant="outline" value={[field.value]} onValueChange={(v) => v[0] && field.onChange(v[0])}>
                  {LANGUAGES.map((l) => (
                    <ToggleGroupItem key={l.value} value={l.value}>{l.label}</ToggleGroupItem>
                  ))}
                </ToggleGroup>
              )}
            />
          </FormField>
          <FormField label="Genre" htmlFor="channel-genre" error={errors.genre} description="Rules can be tied to a genre.">
            <div className="grid gap-2">
              <OptionSelect
                id="channel-genre"
                className="w-full"
                placeholder="Choose a genre"
                items={[...genreItems, { value: NEW_GENRE, label: "New genre…" }]}
                value={custom ? NEW_GENRE : genre || null}
                onValueChange={(v) => {
                  if (v === NEW_GENRE) {
                    setCustom(true);
                    setValue("genre", "");
                  } else {
                    setCustom(false);
                    setValue("genre", v, { shouldValidate: true });
                  }
                }}
                invalid={!!errors.genre}
              />
              {custom && (
                <Input
                  aria-label="New genre"
                  placeholder="one lowercase word, e.g. horror"
                  autoComplete="off"
                  value={genre}
                  onChange={(e) => setValue("genre", e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, ""), { shouldValidate: true })}
                />
              )}
            </div>
          </FormField>
          <FormField label="Topics" htmlFor="channel-topics" error={errors.topics as never} description="Up to 12. Press Enter or comma after each.">
            <Controller
              control={control}
              name="topics"
              render={({ field }) => <TagInput id="channel-topics" max={12} value={field.value} onChange={field.onChange} placeholder="Add a topic" />}
            />
          </FormField>
          <FormField label="Audience" htmlFor="channel-audience" error={errors.audience} description="Who watches.">
            <Textarea id="channel-audience" rows={3} maxLength={400} aria-invalid={!!errors.audience} {...register("audience")} />
          </FormField>
        </>,
      )}
      {section(
        "Accounts",
        "Where the reels are posted.",
        <>
          <FormField label="Instagram" htmlFor="channel-ig" error={errors.instagram}>
            <Input id="channel-ig" placeholder="@handle" autoComplete="off" {...register("instagram")} />
          </FormField>
          <FormField label="YouTube" htmlFor="channel-yt" error={errors.youtube}>
            <Input id="channel-yt" placeholder="@channel" autoComplete="off" {...register("youtube")} />
          </FormField>
        </>,
      )}
      {section(
        "Story defaults",
        "New stories on this channel start from these; each can still be changed per story.",
        <>
          <FormField label="Look" htmlFor="channel-look" error={errors.look}>
            <Controller
              control={control}
              name="look"
              render={({ field }) => <LookSelect id="channel-look" className="w-full" value={field.value} onValueChange={field.onChange} />}
            />
          </FormField>
          <FormField label="Narrator" htmlFor="channel-narrator" error={errors.narrator} description="A voice from the library.">
            <Controller
              control={control}
              name="narrator"
              render={({ field }) => (
                <OptionSelect
                  id="channel-narrator"
                  className="w-full"
                  items={narratorItems}
                  value={field.value || NO_VOICE}
                  onValueChange={(v) => field.onChange(v === NO_VOICE ? "" : v)}
                />
              )}
            />
          </FormField>
          <FormField label="Format" htmlFor="channel-format" error={errors.format}>
            <Controller
              control={control}
              name="format"
              render={({ field }) => <OptionSelect id="channel-format" className="w-full" items={FORMATS} value={field.value} onValueChange={field.onChange} />}
            />
          </FormField>
          <FormField label="Production" htmlFor="channel-production" error={errors.production} description="Only animated reels can be made for now.">
            <Controller
              control={control}
              name="production"
              render={({ field }) => (
                <ToggleGroup id="channel-production" variant="outline" className="flex-wrap" value={[field.value]} onValueChange={(v) => v[0] && field.onChange(v[0])}>
                  {PRODUCTIONS.map((p) => (
                    <ToggleGroupItem key={p.value} value={p.value} disabled={p.disabled}>
                      {p.label}{p.disabled && " · not yet"}
                    </ToggleGroupItem>
                  ))}
                </ToggleGroup>
              )}
            />
          </FormField>
          <FormField label="Parts" htmlFor="channel-parts" error={errors.parts}>
            <Controller
              control={control}
              name="parts"
              render={({ field }) => (
                <ToggleGroup id="channel-parts" variant="outline" value={[String(field.value)]} onValueChange={(v) => v[0] && field.onChange(Number(v[0]))}>
                  <ToggleGroupItem value="1">1 reel</ToggleGroupItem>
                  <ToggleGroupItem value="3">3-part series</ToggleGroupItem>
                </ToggleGroup>
              )}
            />
          </FormField>
          <FormField label="Writer" htmlFor="channel-writer" error={errors.writer}>
            <Controller
              control={control}
              name="writer"
              render={({ field }) => <OptionSelect id="channel-writer" className="w-full" items={WRITERS} value={field.value} onValueChange={field.onChange} />}
            />
          </FormField>
          <FormField label="Length" htmlFor="channel-length" error={errors.length}>
            <Controller
              control={control}
              name="length"
              render={({ field }) => (
                <OptionSelect
                  id="channel-length"
                  className="w-full"
                  items={LENGTH_OPTIONS}
                  value={field.value == null ? AUTO_LENGTH : String(field.value)}
                  onValueChange={(v) => field.onChange(lengthFromValue(v))}
                />
              )}
            />
          </FormField>
        </>,
      )}
      {section(
        "Offers",
        "Things a viewer can get by commenting a keyword. A reel's asks pick from these.",
        <FormField label="Offers" htmlFor="channel-offers" error={errors.offers && "message" in errors.offers ? (errors.offers as never) : undefined}>
          <Controller
            control={control}
            name="offers"
            render={({ field }) => (
              <OffersEditor value={field.value} onChange={field.onChange} errors={errors.offers as never} />
            )}
          />
        </FormField>,
      )}
      {section(
        "Goals",
        "What a reel is for. A channel only gives the defaults; each reel picks its own.",
        <>
          <FormField label="Default goal" htmlFor="channel-goal" error={errors.goal}>
            <Controller
              control={control}
              name="goal"
              render={({ field }) => <OptionSelect id="channel-goal" className="w-full" items={GOALS} value={field.value} onValueChange={field.onChange} />}
            />
          </FormField>
          <FormField label="Defaults per goal" htmlFor="channel-goals" description="The asks and pace a new reel starts with for each goal.">
            <Controller
              control={control}
              name="goals"
              render={({ field }) => <GoalDefaultsEditor value={field.value} offers={offers} onChange={field.onChange} />}
            />
          </FormField>
        </>,
      )}
      {section(
        "Endings",
        "How a reel ends on each platform.",
        <>
          {(["endIg", "endYt"] as const).map((name) => (
            <FormField key={name} label={name === "endIg" ? "Instagram" : "YouTube"} htmlFor={`channel-${name}`} error={errors[name]}>
              <Controller
                control={control}
                name={name}
                render={({ field }) => <OptionSelect id={`channel-${name}`} className="w-full" items={ENDINGS} value={field.value} onValueChange={field.onChange} />}
              />
            </FormField>
          ))}
        </>,
      )}
      {section(
        "Reel finder",
        "Where to look for reels that show what works for this channel.",
        <>
          <FormField label="Search words" htmlFor="channel-search" error={errors.searchWords as never}>
            <Controller control={control} name="searchWords" render={({ field }) => <TagInput id="channel-search" value={field.value} onChange={field.onChange} placeholder="Add a search word" />} />
          </FormField>
          <FormField label="Instagram seed creators" htmlFor="channel-seed-ig" error={errors.seedIg as never}>
            <Controller control={control} name="seedIg" render={({ field }) => <TagInput id="channel-seed-ig" value={field.value} onChange={field.onChange} placeholder="@creator" />} />
          </FormField>
          <FormField label="YouTube seed channels" htmlFor="channel-seed-yt" error={errors.seedYt as never}>
            <Controller control={control} name="seedYt" render={({ field }) => <TagInput id="channel-seed-yt" value={field.value} onChange={field.onChange} placeholder="@channel" />} />
          </FormField>
          <FormField label="Weekly cap" htmlFor="channel-cap" error={errors.weeklyCap} description="Reels to look at per week, 0 to 50.">
            <Input id="channel-cap" type="number" min={0} max={50} className="w-32" aria-invalid={!!errors.weeklyCap} {...register("weeklyCap", { valueAsNumber: true })} />
          </FormField>
        </>,
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" disabled={pending}>
          {pending && <Spinner />} {mode === "create" ? "Create channel" : "Save"}
        </Button>
        {extra}
      </div>
    </form>
  );
}
