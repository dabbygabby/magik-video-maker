import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { FieldGroup } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { FormField } from "@/components/forms/form-field";
import { FormFooter } from "@/components/forms/form-footer";
import { useAddVoice } from "@/features/library/mutations";
import { addVoiceSchema, type AddVoiceValues } from "@/features/library/schemas";
import { LibraryDialog } from "./library-dialog";

function AddVoiceForm({ onDone }: { onDone: () => void }) {
  const addVoice = useAddVoice();
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<AddVoiceValues>({
    resolver: zodResolver(addVoiceSchema),
    defaultValues: { voice_id: "", text: "" },
  });

  return (
    <form
      onSubmit={handleSubmit(({ voice_id, text }) => addVoice.mutate({ voice_id, text: text || undefined }, { onSuccess: onDone }))}
      className="grid gap-4"
    >
      <FieldGroup>
        <FormField label="ElevenLabs voice ID" htmlFor="voice-id" error={errors.voice_id}>
          <Input id="voice-id" autoComplete="off" spellCheck={false} className="font-mono" aria-invalid={!!errors.voice_id} {...register("voice_id")} />
        </FormField>
        <FormField
          label="Sample line (optional)"
          htmlFor="voice-text"
          error={errors.text}
          description="We make a short sample with this voice so you can hear it."
        >
          <Textarea id="voice-text" rows={3} placeholder="नमस्ते! आज मैं आपको एक ऐसी कहानी सुनाने वाला हूँ…" {...register("text")} />
        </FormField>
      </FieldGroup>
      <FormFooter submitLabel="Add voice" pendingLabel="Making a sample…" pending={addVoice.isPending} />
    </form>
  );
}

export function AddVoiceDialog() {
  const [open, setOpen] = useState(false);
  return (
    <LibraryDialog
      open={open}
      onOpenChange={setOpen}
      title="Add voice"
      description="Add a voice from your ElevenLabs Voice Library."
      trigger={<Button><Plus /> Add voice</Button>}
      className="sm:max-w-md"
    >
      <AddVoiceForm onDone={() => setOpen(false)} />
    </LibraryDialog>
  );
}
