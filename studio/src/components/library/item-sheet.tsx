import { Badge } from "@/components/ui/badge";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Separator } from "@/components/ui/separator";
import { Sheet, SheetContent } from "@/components/ui/sheet";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useLookTrace } from "@/features/library/mutations";
import { useLookTask } from "@/features/tasks/hooks";
import { relativeDate } from "@/lib/format";
import type { LibraryItem } from "@/lib/api/types";
import type { KindConfig } from "@/features/library/kinds";
import { DraftReview } from "./draft-review";
import { ItemHeader } from "./item-header";
import { ItemOrigin } from "./item-origin";
import { LookSource } from "./look-source";
import { LookTrace } from "./look-trace";
import { MediaFrame } from "./media-frame";
import { PaletteSwatches } from "./palette-swatches";

interface Props {
  item: LibraryItem | null;
  config: KindConfig;
  onClose: () => void;
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-2">
      <h3 className="text-sm font-medium">{title}</h3>
      {children}
    </section>
  );
}

/** The traced section of an approved look; its sheet is wide only when there is something traced or screenshots to show. */
function useApprovedLookTrace(item: LibraryItem | null) {
  const approvedLook = item?.kind === "looks" && item.status !== "draft";
  const { data: trace } = useLookTrace(item?.id ?? "", !!approvedLook);
  const running = useLookTask(item?.name ?? "");
  const show = !!approvedLook && !!trace && (trace.stage !== "none" || trace.refs.length > 0);
  return { show, running };
}

export function ItemSheet({ item, config, onClose }: Props) {
  const approved = useApprovedLookTrace(item);
  return (
    <Sheet open={item !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className={item?.status === "draft" || approved.show ? "data-[side=right]:sm:max-w-3xl" : "sm:max-w-xl"}>
        {item && (
          <>
            <ItemHeader key={item.id} item={item} />
            <ScrollArea className="min-h-0 flex-1">
              <div className="space-y-6 px-4 pb-6">
                {item.status === "draft" && <DraftReview item={item} onClose={onClose} />}
                {item.kind === "looks" && <LookSource item={item} />}
                {approved.show && item && <LookTrace item={item} running={approved.running} />}
                {item.audio ? (
                  <audio controls preload="none" src={item.audio} className="w-full" />
                ) : (
                  <MediaFrame src={item.preview} alt={item.name} aspect={config.previewAspect} className="max-h-[60vh]" />
                )}

                {item.gallery.length > 0 && (
                  <Section title="Gallery">
                    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                      {item.gallery.map((g) => (
                        <figure key={g.src} className="space-y-1">
                          <MediaFrame src={g.src} alt={g.label} aspect="aspect-square" />
                          <figcaption className="truncate text-xs text-muted-foreground">{g.label}</figcaption>
                        </figure>
                      ))}
                    </div>
                  </Section>
                )}

                {item.palette.length > 0 && (
                  <Section title="Palette">
                    <PaletteSwatches colors={item.palette} size="md" />
                  </Section>
                )}

                {item.facts.length > 0 && (
                  <Section title="Details">
                    <dl className="space-y-3">
                      {item.facts.map((f, i) => (
                        <div key={`${f.label}-${i}`}>
                          <dt className="text-xs text-muted-foreground">{f.label}</dt>
                          <dd className="text-sm whitespace-pre-line">{f.value}</dd>
                        </div>
                      ))}
                    </dl>
                  </Section>
                )}

                <Section title="Used in">
                  {item.used_in.length === 0 ? (
                    <p className="text-sm text-muted-foreground">Not used in any reel yet</p>
                  ) : (
                    <div className="rounded-lg border">
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead>Story</TableHead>
                            <TableHead>Part</TableHead>
                            <TableHead>Date</TableHead>
                            <TableHead />
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {item.used_in.map((u) => (
                            <TableRow key={u.job}>
                              <TableCell className="font-medium">{u.story}</TableCell>
                              <TableCell>{u.part ?? "—"}</TableCell>
                              <TableCell className="text-muted-foreground">{relativeDate(u.date)}</TableCell>
                              <TableCell className="text-right">
                                {u.rendered && <Badge variant="secondary">Rendered</Badge>}
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </div>
                  )}
                </Section>

                <Separator />
                <ItemOrigin item={item} />
              </div>
            </ScrollArea>
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}
