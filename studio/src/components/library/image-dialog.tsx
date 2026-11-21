import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";

/** One or more images shown large in a dialog, side by side. */
export function ImageDialog({ srcs, title, open, onOpenChange, captions, children }: { srcs: string[]; captions?: string[]; title: string; open: boolean; onOpenChange: (open: boolean) => void; children?: React.ReactNode }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-[min(95vw,1400px)]">
        <DialogTitle className="sr-only">{title}</DialogTitle>
        {children}
        <div className="flex gap-2">
          {srcs.map((src, i) => (
            <figure key={src} className="min-w-0 flex-1 basis-0 space-y-1">
              {captions?.[i] && <figcaption className="text-xs text-muted-foreground">{captions[i]}</figcaption>}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={src} alt={captions?.[i] ?? title} className="w-full object-contain" style={{ maxHeight: "85vh" }} />
            </figure>
          ))}
        </div>
      </DialogContent>
    </Dialog>
  );
}
