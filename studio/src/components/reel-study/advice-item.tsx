import { Badge } from "@/components/ui/badge";
import type { StudyAdviceItem, StudyAdviceVerdict } from "@/lib/api/types";
import { EntryLink, ReelLink, text } from "@/components/reel-study/format";

const STATUS_LABEL: Record<string, string> = {
  backs: "Backs what we have",
  clashes: "Clashes with what we have",
  new: "New lead",
  off_screen: "Off-screen",
};

function Ids({ ids }: { ids: string[] }) {
  return (
    <>
      {ids.map((id, i) => (
        <span key={id}>
          {i > 0 && ", "}
          <EntryLink id={id} />
        </span>
      ))}
    </>
  );
}

function Verdict({ v }: { v: StudyAdviceVerdict | null | undefined }) {
  if (!v) return <Badge variant="outline">Waiting for the next research pass</Badge>;
  const label =
    v.verdict === "pattern" ? (
      "Now a pattern"
    ) : v.verdict === "hypothesis" ? (
      <>Being tested as {v.hypothesis ? <EntryLink id={v.hypothesis} /> : "a hypothesis"}</>
    ) : v.verdict === "not_seen" ? (
      "Winning reels don't show it"
    ) : (
      text(v.verdict)
    );
  return (
    <span className="flex flex-wrap items-center gap-2">
      <Badge variant="secondary">{label}</Badge>
      {v.why && <span className="text-muted-foreground">{v.why}</span>}
    </span>
  );
}

/** One piece of creator advice: what it says, the quote, what it backs or clashes with, and (on the playbook) the
 *  research pass's verdict for new and clashing leads. */
export function AdviceItem({ item, showReel = false, showVerdict = false }: { item: StudyAdviceItem; showReel?: boolean; showVerdict?: boolean }) {
  const agrees = item.agrees ?? [];
  const contra = item.contradicts ?? [];
  return (
    <div className="space-y-1.5 rounded-lg border p-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{item.advice}</span>
        {item.aspect && <Badge variant="outline">{item.aspect}</Badge>}
        <Badge variant={item.status === "clashes" ? "destructive" : "secondary"}>{STATUS_LABEL[item.status] ?? item.status}</Badge>
      </div>
      {item.quote && (
        <p className="text-muted-foreground">
          “{item.quote}”{typeof item.t === "number" && ` (at ${item.t} s)`}
          {showReel && item.reel && (
            <>
              {" · "}
              <ReelLink id={item.reel} />
            </>
          )}
        </p>
      )}
      <p className="text-muted-foreground">
        {agrees.length > 0 && (
          <>
            Backs <Ids ids={agrees} />
            {" · "}
          </>
        )}
        {contra.length > 0 && (
          <>
            Clashes with <Ids ids={contra} />
            {" · "}
          </>
        )}
        The reel follows it: {text(item.followed_here)}
      </p>
      {showVerdict && (item.status === "clashes" || item.status === "new") && <Verdict v={item.verdict} />}
    </div>
  );
}
