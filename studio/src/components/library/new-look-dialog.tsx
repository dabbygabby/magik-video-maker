import { useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { ImagePlus, Plus, X } from "lucide-react";
import { cn } from "cn";
import { Button } from "@/components/ui/button";
import { FieldError, FieldGroup } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { FormField } from "@/components/forms/form-field";
import { FormFooter } from "@/components/forms/form-footer";
import { useCreateLook } from "@/features/library/mutations";
import { newLookSchema, type NewLookParsed, type NewLookValues } from "@/features/library/schemas";
import { dataUrlBase64, readDataUrl } from "@/lib/images";
import { LibraryDialog } from "./library-dialog";

const MAX_IMAGES = 6;
const MAX_BYTES = 25 * 1024 * 1024; // before shrinking
const TYPES = ["image/png", "image/jpeg", "image/webp"];

interface Shot {
  filename: string;
  dataUrl: string;
}

/** Drop zone + picker + thumbnails for the reference screenshots. */
function ScreenshotPicker({ shots, onChange }: { shots: Shot[]; onChange: (shots: Shot[]) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [over, setOver] = useState(false);

  const add = async (files: File[]) => {
    const problems: string[] = [];
    const ok: File[] = [];
    for (const f of files) {
      if (!TYPES.includes(f.type)) problems.push(`${f.name}: only PNG, JPEG or WebP`);
      else if (f.size > MAX_BYTES) problems.push(`${f.name}: over 25 MB`);
      else ok.push(f);
    }
    const room = MAX_IMAGES - shots.length;
    if (ok.length > room) problems.push(`At most ${MAX_IMAGES} screenshots`);
    setError(problems.join(". ") || null);
    const read = await Promise.all(ok.slice(0, Math.max(room, 0)).map(async (f) => ({ filename: f.name, dataUrl: await readDataUrl(f) })));
    if (read.length) onChange([...shots, ...read]);
  };

  return (
    <div className="grid gap-2">
      <div
        role="button"
        tabIndex={0}
        onClick={() => input.current?.click()}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          void add([...e.dataTransfer.files]);
        }}
        className={cn(
          "flex cursor-pointer flex-col items-center gap-1 rounded-lg border border-dashed px-4 py-5 text-center text-sm text-muted-foreground outline-none transition-colors hover:bg-muted/50 focus-visible:ring-2 focus-visible:ring-ring",
          over && "bg-muted/50 ring-2 ring-ring",
        )}
      >
        <ImagePlus className="size-5" />
        <span>Drop screenshots here, or click to choose</span>
        <span className="text-xs">PNG, JPEG or WebP · up to {MAX_IMAGES} · optional</span>
        <input
          ref={input}
          type="file"
          multiple
          hidden
          accept={TYPES.join(",")}
          onChange={(e) => {
            void add([...(e.target.files ?? [])]);
            e.target.value = "";
          }}
        />
      </div>
      {error && <FieldError>{error}</FieldError>}
      {shots.length > 0 && (
        <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
          {shots.map((s, i) => (
            <div key={`${s.filename}-${i}`} className="relative aspect-square overflow-hidden rounded-md border bg-muted">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={s.dataUrl} alt={s.filename} className="size-full object-cover" />
              <Button
                type="button"
                variant="secondary"
                size="icon-xs"
                aria-label={`Remove ${s.filename}`}
                className="absolute top-1 right-1"
                onClick={() => onChange(shots.filter((_, j) => j !== i))}
              >
                <X />
              </Button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function NewLookForm({ onDone }: { onDone: () => void }) {
  const create = useCreateLook();
  const [shots, setShots] = useState<Shot[]>([]);
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<NewLookValues, unknown, NewLookParsed>({ resolver: zodResolver(newLookSchema), defaultValues: { name: "", description: "", links: "" } });

  const submit = (values: NewLookParsed) =>
    create.mutate(
      { ...values, images: shots.map((s) => ({ filename: s.filename, content_base64: dataUrlBase64(s.dataUrl) })) },
      { onSuccess: onDone },
    );

  return (
    <form onSubmit={handleSubmit(submit)} className="grid gap-4">
      <FieldGroup>
        <FormField label="Name" htmlFor="look-name" error={errors.name}>
          <Input id="look-name" autoComplete="off" aria-invalid={!!errors.name} {...register("name")} />
        </FormField>
        <FormField
          label="Describe the look"
          htmlFor="look-description"
          error={errors.description}
          description="Claude writes the style guide and draws a sample frame and sheet for you to review. Takes a few minutes; you can keep working."
        >
          <Textarea
            id="look-description"
            rows={4}
            placeholder="Paper cut-out with torn edges, muted pastels, halftone shading, chunky characters…"
            aria-invalid={!!errors.description}
            {...register("description")}
          />
        </FormField>
        <FormField
          label="Instagram reel links"
          htmlFor="look-links"
          error={errors.links}
          description="Paste 1–3 reel links. We download them, pick frames to learn the look from and measure how they move. You can add screenshots too."
        >
          <Textarea
            id="look-links"
            rows={3}
            placeholder={"https://www.instagram.com/reel/…\nOne link per line, 3 at most · optional"}
            aria-invalid={!!errors.links}
            {...register("links")}
          />
        </FormField>
        <div className="grid gap-2">
          <span className="text-sm font-medium">Screenshots</span>
          <ScreenshotPicker shots={shots} onChange={setShots} />
        </div>
      </FieldGroup>
      <FormFooter submitLabel="Make the look" pendingLabel="Starting…" pending={create.isPending} />
    </form>
  );
}

export function NewLookDialog() {
  const [open, setOpen] = useState(false);
  return (
    <LibraryDialog
      open={open}
      onOpenChange={setOpen}
      title="New look"
      trigger={<Button><Plus /> New look</Button>}
      className="sm:max-w-lg"
    >
      <NewLookForm onDone={() => setOpen(false)} />
    </LibraryDialog>
  );
}
