import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { FORMAT_OPTIONS } from "@/components/reel-study/format";
import { useStudyJobDetails } from "@/features/reel-study/hooks";
import type { StudyJob, StudyJobDetailsRequest } from "@/lib/api/types";

interface Props {
  job: StudyJob;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

const num = (v: number | null | undefined) => (v == null ? "" : String(v));

/** Fix what the reader got wrong: creator, views, followers, link and type. Sends only what changed. */
export function EditDetailsDialog({ job, open, onOpenChange }: Props) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>{open && <Form job={job} onDone={() => onOpenChange(false)} />}</DialogContent>
    </Dialog>
  );
}

function Form({ job, onDone }: { job: StudyJob; onDone: () => void }) {
  const m = job.meta;
  const start = {
    creator: m.creator ?? "",
    views: num(m.views),
    followers: num(m.followers),
    url: m.url ?? job.source?.url ?? "",
    format: m.format ?? "auto",
  };
  const [v, setV] = useState(start);
  const save = useStudyJobDetails();
  const set = (k: keyof typeof start) => (e: React.ChangeEvent<HTMLInputElement>) => setV({ ...v, [k]: e.target.value });

  const options = FORMAT_OPTIONS.some(([k]) => k === v.format) ? FORMAT_OPTIONS : [...FORMAT_OPTIONS, [v.format, v.format] as [string, string]];
  const items = options.map(([value, label]) => ({ value, label }));

  function submit() {
    const body: StudyJobDetailsRequest = {};
    if (v.creator !== start.creator) body.creator = v.creator.trim();
    if (v.url !== start.url) body.url = v.url.trim();
    if (v.format !== start.format) body.format = v.format;
    if (v.views !== start.views) body.views = v.views.trim() === "" ? null : Number(v.views);
    if (v.followers !== start.followers) body.followers = v.followers.trim() === "" ? null : Number(v.followers);
    if (!Object.keys(body).length) return onDone();
    save.mutate({ id: job.id, body }, { onSuccess: onDone });
  }

  return (
    <>
      <DialogHeader>
        <DialogTitle>Edit details</DialogTitle>
        <DialogDescription>Fix anything the reader got wrong. The game never sees these.</DialogDescription>
      </DialogHeader>
      <FieldGroup>
        <Field>
          <FieldLabel htmlFor="ed-creator">Creator</FieldLabel>
          <Input id="ed-creator" value={v.creator} onChange={set("creator")} placeholder="handle, without @" />
        </Field>
        <div className="grid grid-cols-2 gap-4">
          <Field>
            <FieldLabel htmlFor="ed-views">Views</FieldLabel>
            <Input id="ed-views" inputMode="numeric" value={v.views} onChange={set("views")} />
          </Field>
          <Field>
            <FieldLabel htmlFor="ed-followers">Followers</FieldLabel>
            <Input id="ed-followers" inputMode="numeric" value={v.followers} onChange={set("followers")} />
          </Field>
        </div>
        <FieldDescription>Followers are saved for this creator; every reel of theirs gets it.</FieldDescription>
        <Field>
          <FieldLabel htmlFor="ed-url">Instagram link</FieldLabel>
          <Input id="ed-url" value={v.url} onChange={set("url")} placeholder="https://www.instagram.com/reel/…" />
        </Field>
        <Field>
          <FieldLabel>Type</FieldLabel>
          <Select items={items} value={v.format} onValueChange={(f) => f && setV({ ...v, format: f })}>
            <SelectTrigger className="w-full" aria-label="Type">
              <SelectValue />
            </SelectTrigger>
            <SelectContent alignItemWithTrigger={false}>
              {items.map((o) => (
                <SelectItem key={o.value} value={o.value}>{o.label}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </Field>
      </FieldGroup>
      {save.error && <p className="text-sm text-destructive">{save.error.message}</p>}
      <DialogFooter>
        <Button variant="outline" onClick={onDone}>Cancel</Button>
        <Button disabled={save.isPending} onClick={submit}>
          {save.isPending && <Spinner />} Save
        </Button>
      </DialogFooter>
    </>
  );
}
