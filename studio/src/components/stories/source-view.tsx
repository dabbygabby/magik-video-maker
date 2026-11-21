import { Badge } from "@/components/ui/badge";
import { ScrollArea } from "@/components/ui/scroll-area";
import { humanize } from "@/lib/format";
import type { Story } from "@/lib/api/types";

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="space-y-0.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm font-medium">{children}</dd>
    </div>
  );
}

/** What the story is made from: kind, file, size, the opening excerpt, look and parts. */
export function SourceView({ story }: { story: Story }) {
  const { source } = story;
  return (
    <div className="space-y-4">
      <dl className="grid grid-cols-2 gap-4 sm:grid-cols-5">
        <Fact label="Kind"><Badge variant="secondary">{source.kind === "transcript" ? "Transcript" : "Brief"}</Badge></Fact>
        <Fact label="File">{source.kind === "transcript" ? (source.transcript?.split("/").pop() ?? "—") : "Brief"}</Fact>
        <Fact label="Words"><span className="tabular-nums">{source.words.toLocaleString()}</span></Fact>
        <Fact label="Look">{humanize(story.look)}</Fact>
        <Fact label="Parts">{story.parts === 1 ? "1 reel" : `${story.parts}-part series`}</Fact>
      </dl>
      <div className="space-y-1.5">
        <p className="text-xs text-muted-foreground">Start of the source</p>
        <ScrollArea className="h-56 rounded-lg border bg-muted/40">
          <p className="p-3 text-sm leading-relaxed whitespace-pre-wrap text-muted-foreground">{source.excerpt}</p>
        </ScrollArea>
      </div>
    </div>
  );
}
