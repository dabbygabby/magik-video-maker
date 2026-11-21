import { useRef, useState } from "react";
import { Check, ImagePlus, Maximize2, Shapes } from "lucide-react";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useAddLookRefs, useApproveLookTrace, useLookTrace, useSetLookTraceCast, useTraceLook } from "@/features/library/mutations";
import type { LibraryItem, LookTrace as Trace, Task, TracedRef, TracedSubject, TracedType } from "@/lib/api/types";
import { dataUrlBase64, readDataUrl } from "@/lib/images";
import { ImageDialog } from "./image-dialog";

const KIND_GROUPS: [string, string][] = [
  ["character", "Characters"],
  ["prop", "Props"],
  ["type", "Type"],
  ["background", "Background"],
];
const MAX_CHIPS = 8;
const MAX_REFS = 12;
const MAX_PER_ADD = 6;

function Heading({ children }: { children: React.ReactNode }) {
  return <h4 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{children}</h4>;
}

/** How close the traced drawing is to the original, from the mean pixel difference. */
function closeness(diff: number): { label: string; variant: "secondary" | "outline" | "destructive" } {
  const pct = `${(diff * 100).toFixed(1)}%`;
  if (diff < 0.03) return { label: `Very close · ${pct}`, variant: "secondary" };
  if (diff < 0.06) return { label: `Close · ${pct}`, variant: "outline" };
  return { label: `Off · ${pct}`, variant: "destructive" };
}

const MATCH_LABEL: Record<NonNullable<TracedType["match"]>, string> = { good: "Close", fair: "Fair", poor: "Poor" };

/** One screenshot thumbnail; opens the original or the cleaned version large. */
function RefThumb({ r }: { r: TracedRef }) {
  const [open, setOpen] = useState(false);
  const [view, setView] = useState("original");
  const src = (view === "textfree" && r.textfree) || (view === "clean" && r.clean) || r.original;
  return (
    <>
      <button type="button" className="w-20 cursor-zoom-in space-y-1 text-left" onClick={() => setOpen(true)}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={r.clean ?? r.original} alt={`Screenshot ${r.n}`} className="w-full rounded-md border bg-muted" />
        <span className="block text-xs text-muted-foreground">
          Screenshot {r.n}
          {r.clean ? ` · ${Math.round(r.repainted * 100)}% repainted` : ""}
        </span>
        {r.textfree && <span className="block text-xs text-muted-foreground">Lettering removed ({r.lettering < 0.01 ? "under 1" : Math.round(r.lettering * 100)}% of the picture)</span>}
      </button>
      <ImageDialog srcs={[src]} title={`Screenshot ${r.n}`} open={open} onOpenChange={setOpen}>
        {(r.clean || r.textfree) && (
          <Tabs value={view} onValueChange={(v) => setView(String(v))}>
            <TabsList>
              <TabsTrigger value="original">Original</TabsTrigger>
              <TabsTrigger value="clean">Cleaned</TabsTrigger>
              {r.textfree && <TabsTrigger value="textfree">No lettering</TabsTrigger>}
            </TabsList>
          </Tabs>
        )}
      </ImageDialog>
    </>
  );
}

/** One traced thing: the original beside its tracing, how close it is, and the parts it was cut into. */
function SubjectCard({ s, heldBy }: { s: TracedSubject; heldBy?: string }) {
  const [big, setBig] = useState<"compare" | "parts" | null>(null);
  const [allParts, setAllParts] = useState(false);
  const picture = !s.tidy || !s.compare; // type and background are kept as pictures
  const fit = s.diff != null ? closeness(s.diff) : null;
  const parts = allParts ? s.parts : s.parts.slice(0, MAX_CHIPS);
  const shownSrc = (s.type && s.compare) || (picture ? s.crop : s.compare!);
  const hiddenLine = [s.hidden_line, s.guessed ? `${s.guessed} ${s.guessed === 1 ? "shape is a guess" : "shapes are a guess"}` : null].filter(Boolean).join(" · ");
  const note = [hiddenLine, heldBy ? `held by ${heldBy}` : null].filter(Boolean).join(" · ");
  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle>{s.name}</CardTitle>
        <CardAction>
          <Badge variant="outline">Screenshot {s.ref}</Badge>
        </CardAction>
      </CardHeader>
      <CardContent className="space-y-3">
        {s.error ? (
          <Alert variant="destructive">
            <AlertDescription>{s.error}</AlertDescription>
          </Alert>
        ) : (
          <>
            {!picture && (
              <div className="grid grid-cols-2 text-xs text-muted-foreground">
                <span>Original</span>
                <span>Traced</span>
              </div>
            )}
            <button type="button" className="block w-full cursor-zoom-in" onClick={() => setBig("compare")}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={shownSrc} alt={picture ? s.name : `${s.name}: original and traced`} className="w-full rounded-md border bg-muted" />
            </button>
            {s.clean && (
              <button type="button" className="block w-full cursor-zoom-in space-y-1 text-left" onClick={() => setBig("compare")}>
                <span className="block text-xs text-muted-foreground">Clean redraw</span>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={s.clean} alt={`${s.name}: clean redraw`} className="w-full rounded-md border bg-muted" />
              </button>
            )}
            <ImageDialog
              srcs={s.clean ? [s.crop, s.clean, ...(s.tidy ? [s.tidy] : [])] : s.before ? [s.before, shownSrc] : [shownSrc]}
              captions={s.clean ? ["Original", "Clean redraw", "Traced"] : s.before ? ["Before", "Completed"] : undefined}
              title={s.name}
              open={big === "compare"} onOpenChange={(o) => setBig(o ? "compare" : null)}
            />
            {s.type && (
              <div className="space-y-1">
                <p className="line-clamp-2 text-sm font-medium">{s.type.text}</p>
                <div className="flex flex-wrap items-center gap-1.5">
                  {s.type.font && <span className="text-xs text-muted-foreground">{s.type.font}</span>}
                  {s.type.match ? <Badge variant={s.type.match === "poor" ? "destructive" : s.type.match === "good" ? "secondary" : "outline"}>{MATCH_LABEL[s.type.match]}</Badge> : <Badge variant="outline">Not checked</Badge>}
                </div>
              </div>
            )}
            {picture ? (
              !s.type && <p className="text-xs text-muted-foreground">Kept as a picture: type is set in fonts, backgrounds are traced whole.</p>
            ) : (
              <>
                <div className="flex flex-wrap items-center gap-1.5">
                  {fit && <Badge variant={fit.variant}>{fit.label}</Badge>}
                  {s.paths != null && <span className="text-xs text-muted-foreground">{s.paths} shapes{s.clean_shapes ? ` · ${s.clean_shapes} clean shapes` : ""}</span>}
                </div>
                {note && <p className="text-xs text-muted-foreground">{note}</p>}
                {s.flag && (
                  <div className="space-y-1">
                    <Badge variant="destructive" title={s.flag}>
                      Pick another screenshot
                    </Badge>
                    <p className="text-xs text-muted-foreground">{s.flag}</p>
                  </div>
                )}
                {s.parts.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1">
                    {parts.map((p) => (
                      <Badge key={p.id} variant="secondary">
                        {p.name}
                      </Badge>
                    ))}
                    {s.parts.length > MAX_CHIPS && (
                      <Button variant="link" size="xs" className="h-auto p-0" onClick={() => setAllParts(!allParts)}>
                        {allParts ? "Show fewer" : `+${s.parts.length - MAX_CHIPS} more`}
                      </Button>
                    )}
                  </div>
                )}
                {s.parts_sheet && (
                  <>
                    <Button size="sm" variant="outline" onClick={() => setBig("parts")}>
                      <Maximize2 /> See the parts
                    </Button>
                    <ImageDialog srcs={[s.parts_sheet]} title={`${s.name}: parts`} open={big === "parts"} onOpenChange={(o) => setBig(o ? "parts" : null)} />
                  </>
                )}
              </>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}

function Drawings({ trace }: { trace: Trace }) {
  return (
    <>
      {KIND_GROUPS.map(([kind, title]) => {
        const group = trace.subjects.filter((s) => s.kind === kind);
        if (group.length === 0) return null;
        return (
          <div key={kind} className="@container space-y-2">
            <Heading>{title}</Heading>
            <div className="grid gap-3 @lg:grid-cols-2">
              {group.map((s) => (
                <SubjectCard key={s.id} s={s} heldBy={s.held_by ? trace.subjects.find((o) => o.id === s.held_by)?.name : undefined} />
              ))}
            </div>
          </div>
        );
      })}
    </>
  );
}

interface Props {
  item: LibraryItem;
  /** The running look task, if any. */
  running?: Task;
}

/** A draft look learned by tracing its screenshots: cleaned originals, then every drawing next to its tracing with its parts, then approve. */
export function LookTrace({ item, running }: Props) {
  const tracing = running?.action === "trace_look";
  const { data: trace } = useLookTrace(item.id, true, tracing);
  const traceLook = useTraceLook();
  const approve = useApproveLookTrace();
  const setCast = useSetLookTraceCast();
  const [confirm, setConfirm] = useState(false);
  const addRefs = useAddLookRefs();
  const picker = useRef<HTMLInputElement>(null);
  const draft = item.status === "draft";
  const busy = !!running || traceLook.isPending || approve.isPending || setCast.isPending || addRefs.isPending;
  const refCount = trace?.refs.length ?? 0;
  const full = refCount >= MAX_REFS;

  const addFiles = async (files: File[]) => {
    const images = await Promise.all(files.slice(0, Math.min(MAX_PER_ADD, MAX_REFS - refCount)).map(async (f) => ({ filename: f.name, content_base64: dataUrlBase64(await readDataUrl(f)) })));
    if (images.length) addRefs.mutate({ id: item.id, images });
  };

  // an approved look with nothing traced and no screenshots has nothing to show here
  if (!draft && (!trace || (trace.stage === "none" && refCount === 0))) return null;

  return (
    <div className="space-y-4">
      {tracing && (
        <Alert>
          <Spinner />
          <AlertTitle>{running.label}…</AlertTitle>
          <AlertDescription>{running.step || "Queued"}</AlertDescription>
        </Alert>
      )}

      {trace?.stage === "none" && !tracing && (
        <Alert>
          <Shapes />
          <AlertTitle>Traced from your screenshots</AlertTitle>
          <AlertDescription>
            The studio cleans each screenshot, then cuts out and traces every character and prop, so new drawings can be built from the artist’s real shapes. A
            few minutes.
            <div className="mt-2">
              <Button size="sm" disabled={busy} onClick={() => traceLook.mutate({ id: item.id, fresh: false })}>
                <Shapes /> Trace the screenshots
              </Button>
            </div>
          </AlertDescription>
        </Alert>
      )}

      {trace && trace.subjects.length > 0 && (
        <div className="flex items-start gap-3 rounded-xl border p-3">
          <Switch
            id="trace-cast"
            checked={!!trace.cast}
            disabled={busy || !(trace.can_cast ?? false)}
            onCheckedChange={(enabled) => setCast.mutate({ id: item.id, enabled })}
          />
          <div className="space-y-0.5">
            <label htmlFor="trace-cast" className="text-sm font-medium">
              Build story characters from these drawings
            </label>
            <p className="text-xs text-muted-foreground">
              {trace.can_cast
                ? `Stories in this look get characters drawn with this artist’s shapes and proportions.${trace.cast_faces?.length ? ` Faces are built on: ${trace.cast_faces.join(", ")}.` : ""}`
                : (trace.cast_note ?? "Not available for this look yet.")}
            </p>
          </div>
        </div>
      )}

      {trace && (
        <div className="space-y-2">
          <div className="flex items-center justify-between gap-2">
            <Heading>Screenshots</Heading>
            <div className="flex items-center gap-2">
              {full && <span className="text-xs text-muted-foreground">{MAX_REFS} of {MAX_REFS}</span>}
              <Button size="sm" variant="outline" disabled={busy || full} onClick={() => picker.current?.click()}>
                <ImagePlus /> Add screenshots
              </Button>
              <input
                ref={picker}
                type="file"
                multiple
                accept="image/png,image/jpeg,image/webp"
                className="hidden"
                onChange={(e) => {
                  void addFiles([...(e.target.files ?? [])]);
                  e.target.value = "";
                }}
              />
            </div>
          </div>
          {trace.refs.length > 0 && (
            <div className="flex flex-wrap gap-3">
              {trace.refs.map((r) => (
                <RefThumb key={r.n} r={r} />
              ))}
            </div>
          )}
          <p className="text-xs text-muted-foreground">More kinds of people help: an adult, an older person, someone shown head to toe, a closed mouth.</p>
        </div>
      )}

      {trace && <Drawings trace={trace} />}

      {trace?.stage === "approved" && (
        <Alert>
          <Check />
          <AlertTitle>Traced parts approved</AlertTitle>
          <AlertDescription>Next, new characters are built by adapting these parts; that step is being built.</AlertDescription>
        </Alert>
      )}

      {trace && trace.subjects.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {draft && trace.stage !== "approved" && (
            <Button size="sm" disabled={busy} onClick={() => approve.mutate(item.id)}>
              <Check /> Approve traced parts
            </Button>
          )}
          <Button size="sm" variant="outline" disabled={busy} onClick={() => setConfirm(true)}>
            Trace again
          </Button>
        </div>
      )}

      <AlertDialog open={confirm} onOpenChange={setConfirm}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Trace again?</AlertDialogTitle>
            <AlertDialogDescription>This redoes every drawing from scratch, with about one Claude call per drawing. The current tracing is replaced.</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={() => traceLook.mutate({ id: item.id, fresh: true })}>Trace again</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
