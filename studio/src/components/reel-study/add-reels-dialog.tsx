import { useState } from "react";
import { useRouter } from "next/router";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { OptionSelect } from "@/components/library/option-select";
import { Spinner } from "@/components/ui/spinner";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { FORMAT_OPTIONS } from "@/components/reel-study/format";
import { useStudyAddLinks, useStudyUpload } from "@/features/reel-study/hooks";
import type { StudyLinksResult } from "@/lib/api/types";

const MAX_MB = 300;
const VIDEO_RE = /\.(mp4|mov|m4v|webm|mkv)$/i;

function LinksTab({ onClose }: { onClose: () => void }) {
  const [links, setLinks] = useState("");
  const [result, setResult] = useState<StudyLinksResult | null>(null);
  const add = useStudyAddLinks();

  return (
    <div className="space-y-3">
      <Label htmlFor="reel-links">Paste one or more reel links. Anything else in the text is ignored.</Label>
      <Textarea
        id="reel-links"
        rows={6}
        value={links}
        placeholder="https://www.instagram.com/reel/…"
        onChange={(e) => setLinks(e.target.value)}
      />
      {result && (
        <div className="space-y-1 rounded-md border p-3 text-sm">
          <p className="font-medium">Added {result.added.length}</p>
          {result.skipped.length > 0 && (
            <>
              <p className="text-muted-foreground">Skipped {result.skipped.length}:</p>
              <ul className="space-y-1 text-xs text-muted-foreground">
                {result.skipped.map((s, i) => (
                  <li key={i} className="break-all">{s.url} — {s.why}</li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}
      <DialogFooter>
        {result && <Button variant="outline" onClick={onClose}>Done</Button>}
        <Button
          disabled={!links.trim() || add.isPending}
          onClick={() => add.mutate(links, { onSuccess: (res) => { setResult(res); setLinks(""); } })}
        >
          {add.isPending && <Spinner />} Add
        </Button>
      </DialogFooter>
    </div>
  );
}

function UploadTab({ onClose }: { onClose: () => void }) {
  const router = useRouter();
  const upload = useStudyUpload();
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [creator, setCreator] = useState("");
  const [views, setViews] = useState("");
  const [format, setFormat] = useState("auto");
  const [url, setUrl] = useState("");

  const pick = (f: File | null) => {
    setFile(null);
    setError(null);
    if (!f) return;
    if (!VIDEO_RE.test(f.name)) return setError("That is not a video file (use .mp4, .mov, .m4v, .webm or .mkv).");
    if (f.size > MAX_MB * 1048576) return setError(`That video is over ${MAX_MB} MB.`);
    setFile(f);
  };

  const submit = () => {
    if (!file) return;
    upload.mutate(
      { file, meta: { creator: creator.trim(), views: views.trim(), format, url: url.trim() } },
      { onSuccess: (job) => { onClose(); router.push(`/reel-study/jobs/${encodeURIComponent(job.id)}`); } },
    );
  };

  return (
    <div className="space-y-3">
      <div className="space-y-1.5">
        <Label htmlFor="reel-file">Video (up to {MAX_MB} MB)</Label>
        <Input id="reel-file" type="file" accept=".mp4,.mov,.m4v,.webm,.mkv" onChange={(e) => pick(e.target.files?.[0] ?? null)} />
        {error && <p className="text-sm text-destructive">{error}</p>}
        {file && <p className="text-xs text-muted-foreground">{file.name} ({(file.size / 1048576).toFixed(1)} MB)</p>}
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label htmlFor="reel-creator">Creator</Label>
          <Input id="reel-creator" value={creator} placeholder="Who made it" onChange={(e) => setCreator(e.target.value)} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="reel-views">Views</Label>
          <Input id="reel-views" type="number" min={0} step={1} value={views} placeholder="How many views" onChange={(e) => setViews(e.target.value)} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="reel-type">Type</Label>
          <OptionSelect id="reel-type" items={FORMAT_OPTIONS.map(([value, label]) => ({ value, label }))} value={format} onValueChange={setFormat} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="reel-url">Instagram link (optional)</Label>
          <Input id="reel-url" type="url" value={url} placeholder="https://…" onChange={(e) => setUrl(e.target.value)} />
        </div>
      </div>
      <p className="text-xs text-muted-foreground">An uploaded reel waits as Ready until you start it.</p>
      <DialogFooter>
        <Button disabled={!file || upload.isPending} onClick={submit}>
          {upload.isPending && <Spinner />} Upload
        </Button>
      </DialogFooter>
    </div>
  );
}

export function AddReelsDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const close = () => onOpenChange(false);
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>Add reels</DialogTitle>
          <DialogDescription>Reels play one at a time, in the order you add them.</DialogDescription>
        </DialogHeader>
        <Tabs defaultValue="links">
          <TabsList>
            <TabsTrigger value="links">Instagram links</TabsTrigger>
            <TabsTrigger value="upload">Upload a video</TabsTrigger>
          </TabsList>
          <TabsContent value="links" className="pt-3"><LinksTab onClose={close} /></TabsContent>
          <TabsContent value="upload" className="pt-3"><UploadTab onClose={close} /></TabsContent>
        </Tabs>
      </DialogContent>
    </Dialog>
  );
}
