import { useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { FieldGroup } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { SheetTitle } from "@/components/ui/sheet";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { FormField } from "@/components/forms/form-field";
import { usePatchItem } from "@/features/library/mutations";
import { editItemSchema, parseTags, type EditItemValues } from "@/features/library/schemas";
import type { LibraryItem } from "@/lib/api/types";

interface Props {
  item: LibraryItem;
  onDone: () => void;
}

export function ItemEditForm({ item, onDone }: Props) {
  const patch = usePatchItem(item.kind);
  const {
    register,
    handleSubmit,
    control,
    formState: { errors },
  } = useForm<EditItemValues>({
    resolver: zodResolver(editItemSchema),
    defaultValues: { name: item.name, summary: item.summary, tags: item.tags.join(", ") },
  });
  const tags = parseTags(useWatch({ control, name: "tags" }));

  return (
    <form
      onSubmit={handleSubmit(({ name, summary, tags }) =>
        patch.mutate({ id: item.id, patch: { name, summary, tags: parseTags(tags) } }, { onSuccess: onDone }),
      )}
      className="grid gap-3"
    >
      <SheetTitle className="sr-only">Edit {item.name}</SheetTitle>
      <FieldGroup className="gap-3">
        <FormField label="Name" htmlFor="edit-name" error={errors.name}>
          <Input id="edit-name" autoComplete="off" aria-invalid={!!errors.name} {...register("name")} />
        </FormField>
        <FormField label="Summary" htmlFor="edit-summary" error={errors.summary}>
          <Textarea id="edit-summary" rows={2} aria-invalid={!!errors.summary} {...register("summary")} />
        </FormField>
        <FormField label="Tags" htmlFor="edit-tags" description="Separate with commas">
          <Input id="edit-tags" autoComplete="off" {...register("tags")} />
          {tags.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {tags.map((t) => (
                <Badge key={t} variant="secondary">{t}</Badge>
              ))}
            </div>
          )}
        </FormField>
      </FieldGroup>
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={patch.isPending}>
          {patch.isPending && <Spinner />} Save
        </Button>
        <Button type="button" size="sm" variant="outline" onClick={onDone}>Cancel</Button>
      </div>
    </form>
  );
}
