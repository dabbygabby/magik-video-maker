import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { FieldGroup } from "@/components/ui/field";
import { Textarea } from "@/components/ui/textarea";
import { FormField } from "@/components/forms/form-field";
import { FormFooter } from "@/components/forms/form-footer";
import { LibraryDialog } from "@/components/library/library-dialog";
import { useDesignVoice } from "@/features/stories/hooks";
import type { CharacterVoice } from "@/lib/api/types";

const schema = z.object({ description: z.string().trim().min(10, "Describe the voice in a few words").max(1000, "1000 characters at most") });
type Values = z.infer<typeof schema>;

function DesignForm({ storyId, character, onDone }: { storyId: string; character: CharacterVoice; onDone: () => void }) {
  const design = useDesignVoice(storyId);
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { description: character.suggested_description } });

  return (
    <form onSubmit={handleSubmit((v) => design.mutate({ characterId: character.id, ...v }, { onSuccess: onDone }))} className="grid gap-4">
      <FieldGroup>
        <FormField
          label="What should the voice sound like?"
          htmlFor="design-voice-description"
          error={errors.description}
          description={`ElevenLabs makes 3 previews from this, speaking ${character.name}’s own lines. It takes about a minute.`}
        >
          <Textarea id="design-voice-description" rows={5} aria-invalid={!!errors.description} {...register("description")} />
        </FormField>
      </FieldGroup>
      <FormFooter submitLabel="Design voice" pendingLabel="Starting…" pending={design.isPending} />
    </form>
  );
}

interface Props {
  storyId: string;
  character: CharacterVoice | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

/** Ask ElevenLabs Voice Design for three previews of a character's voice. */
export function DesignVoiceDialog({ storyId, character, open, onOpenChange }: Props) {
  return (
    <LibraryDialog
      open={open}
      onOpenChange={onOpenChange}
      title={`Design a voice for ${character?.name ?? "this character"}`}
      description="Describe the voice; you then pick the preview you like and keep it in your library."
      className="sm:max-w-md"
    >
      {character && <DesignForm storyId={storyId} character={character} onDone={() => onOpenChange(false)} />}
    </LibraryDialog>
  );
}
