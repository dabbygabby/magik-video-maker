import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { FieldGroup } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { FormField } from "@/components/forms/form-field";
import { FormFooter } from "@/components/forms/form-footer";
import { useDrawCharacter } from "@/features/library/mutations";
import { drawCharacterSchema, type DrawCharacterValues } from "@/features/library/schemas";
import { LibraryDialog } from "./library-dialog";
import { LookSelect } from "./look-select";

function NewCharacterForm({ onDone }: { onDone: () => void }) {
  const draw = useDrawCharacter();
  const {
    register,
    control,
    handleSubmit,
    formState: { errors },
  } = useForm<DrawCharacterValues>({
    resolver: zodResolver(drawCharacterSchema),
    defaultValues: { name: "", look: "", brief: "" },
  });

  return (
    <form onSubmit={handleSubmit((values) => draw.mutate(values, { onSuccess: onDone }))} className="grid gap-4">
      <FieldGroup>
        <FormField label="Name" htmlFor="draw-name" error={errors.name}>
          <Input id="draw-name" autoComplete="off" aria-invalid={!!errors.name} {...register("name")} />
        </FormField>
        <FormField label="Look" htmlFor="draw-look" error={errors.look}>
          <Controller
            control={control}
            name="look"
            render={({ field }) => (
              <LookSelect id="draw-look" className="w-full" value={field.value} onValueChange={field.onChange} invalid={!!errors.look} />
            )}
          />
        </FormField>
        <FormField
          label="Brief"
          htmlFor="draw-brief"
          error={errors.brief}
          description="Claude writes a character sheet and draws them. Takes 1–3 minutes; you can keep working."
        >
          <Textarea
            id="draw-brief"
            rows={4}
            placeholder="A 22-year-old college student from Pune who keeps losing money to subscriptions. Short curly hair, oversized hoodie, always on her phone."
            aria-invalid={!!errors.brief}
            {...register("brief")}
          />
        </FormField>
      </FieldGroup>
      <FormFooter submitLabel="Draw character" pendingLabel="Starting…" pending={draw.isPending} />
    </form>
  );
}

export function NewCharacterDialog() {
  const [open, setOpen] = useState(false);
  return (
    <LibraryDialog
      open={open}
      onOpenChange={setOpen}
      title="New character"
      trigger={<Button><Plus /> New character</Button>}
      className="sm:max-w-md"
    >
      <NewCharacterForm onDone={() => setOpen(false)} />
    </LibraryDialog>
  );
}
