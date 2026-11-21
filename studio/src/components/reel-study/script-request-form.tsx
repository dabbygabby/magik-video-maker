import { Controller, useForm, useWatch } from "react-hook-form";
import { Button } from "@/components/ui/button";
import { FieldGroup } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { FormField } from "@/components/forms/form-field";
import { FORMAT_OPTIONS } from "@/components/reel-study/format";
import type { StudyScriptRequest } from "@/lib/api/types";

const LANGUAGE_OPTIONS = [
  { value: "english", label: "English" },
  { value: "hindi", label: "Hindi" },
  { value: "hinglish", label: "Hinglish" },
];
const FORMATS = FORMAT_OPTIONS.map(([value, label]) => ({ value, label }));
const PRODUCTION_OPTIONS = [
  { value: "any", label: "Any" },
  { value: "talking head", label: "Talking head" },
  { value: "2D animation", label: "2D animation" },
  { value: "screen recording", label: "Screen recording" },
  { value: "b-roll and voiceover", label: "B-roll and voiceover" },
];

const MIN_CHARS = 20;
const MAX_CHARS = 20000;

export const EMPTY_SCRIPT_REQUEST: StudyScriptRequest = {
  material: "",
  language: "hinglish",
  seconds: 30,
  format: "auto",
  production: "any",
  audience: "",
  notes: "",
};

type Values = Omit<StudyScriptRequest, "seconds"> & { seconds: number | string };

interface Props {
  initial?: Partial<StudyScriptRequest>;
  submitLabel: string;
  pending: boolean;
  onSubmit: (values: StudyScriptRequest) => void;
}

function OptionSelect({
  id,
  value,
  options,
  onChange,
}: {
  id: string;
  value: string;
  options: { value: string; label: string }[];
  onChange: (v: string) => void;
}) {
  return (
    <Select items={options} value={value} onValueChange={(v) => v && onChange(v)}>
      <SelectTrigger id={id} className="w-full">
        <SelectValue />
      </SelectTrigger>
      <SelectContent alignItemWithTrigger={false}>
        {options.map((o) => (
          <SelectItem key={o.value} value={o.value}>{o.label}</SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

/** The request for a script: the material and how to write it. Used for a new script and for a new version. */
export function ScriptRequestForm({ initial, submitLabel, pending, onSubmit }: Props) {
  const {
    register,
    control,
    handleSubmit,
    formState: { errors },
  } = useForm<Values>({ defaultValues: { ...EMPTY_SCRIPT_REQUEST, ...initial } });
  const material = useWatch({ control, name: "material" }) ?? "";

  return (
    <form
      onSubmit={handleSubmit((v) => onSubmit({ ...v, material: v.material.trim(), seconds: Number(v.seconds) }))}
      className="grid gap-6"
    >
      <FieldGroup>
        <FormField
          label="Material"
          htmlFor="script-material"
          error={errors.material}
          description={`A topic, notes, an article or a transcript. ${material.length.toLocaleString("en-US")} / ${MAX_CHARS.toLocaleString("en-US")} characters`}
        >
          <Textarea
            id="script-material"
            rows={8}
            aria-invalid={!!errors.material}
            {...register("material", {
              validate: (v) => {
                const n = v.trim().length;
                if (n < MIN_CHARS) return `Give it at least ${MIN_CHARS} characters`;
                if (n > MAX_CHARS) return `At most ${MAX_CHARS.toLocaleString("en-US")} characters`;
                return true;
              },
            })}
          />
        </FormField>
        <div className="grid gap-6 sm:grid-cols-2">
          <FormField label="Language" htmlFor="script-language" error={errors.language}>
            <Controller
              control={control}
              name="language"
              render={({ field }) => (
                <OptionSelect id="script-language" value={field.value} options={LANGUAGE_OPTIONS} onChange={field.onChange} />
              )}
            />
          </FormField>
          <FormField label="Length in seconds" htmlFor="script-seconds" error={errors.seconds} description="10 to 180">
            <Input
              id="script-seconds"
              type="number"
              inputMode="numeric"
              aria-invalid={!!errors.seconds}
              {...register("seconds", {
                validate: (v) => {
                  const n = Number(v);
                  return Number.isFinite(n) && n >= 10 && n <= 180 ? true : "Between 10 and 180 seconds";
                },
              })}
            />
          </FormField>
          <FormField label="Type" htmlFor="script-format" error={errors.format}>
            <Controller
              control={control}
              name="format"
              render={({ field }) => <OptionSelect id="script-format" value={field.value} options={FORMATS} onChange={field.onChange} />}
            />
          </FormField>
          <FormField label="Production" htmlFor="script-production" error={errors.production}>
            <Controller
              control={control}
              name="production"
              render={({ field }) => (
                <OptionSelect id="script-production" value={field.value} options={PRODUCTION_OPTIONS} onChange={field.onChange} />
              )}
            />
          </FormField>
        </div>
        <FormField label="Audience" htmlFor="script-audience" error={errors.audience} description="Who is it for? Optional.">
          <Input id="script-audience" autoComplete="off" {...register("audience")} />
        </FormField>
        <FormField label="Notes" htmlFor="script-notes" error={errors.notes} description="Anything else Opus should know. Optional.">
          <Textarea id="script-notes" rows={3} {...register("notes")} />
        </FormField>
      </FieldGroup>
      <div className="space-y-2">
        <Button type="submit" disabled={pending}>
          {pending && <Spinner />} {submitLabel}
        </Button>
        <p className="text-sm text-muted-foreground">Takes about a minute; costs one Opus run per half.</p>
      </div>
    </form>
  );
}
