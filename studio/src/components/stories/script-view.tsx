import { useState } from "react";
import Link from "next/link";
import { TriangleAlert } from "lucide-react";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { lineLabels } from "@/features/stories/languages";
import { useStory, useStoryScript } from "@/features/stories/hooks";
import { LoadError } from "./load-error";
import { EditLineDialog, type LineTarget } from "./edit-line-dialog";
import { ScriptPartView, type ScriptMode } from "./script-part";

interface Props {
  storyId: string;
  mode: ScriptMode;
  /** Only the latest step that has run lets you edit lines. */
  editable: boolean;
}

/** The script or hooks step's content: one tab per part. */
export function ScriptView({ storyId, mode, editable }: Props) {
  const script = useStoryScript(storyId, true);
  const language = useStory(storyId).data?.language ?? "hinglish";
  const [showMore, setShowMore] = useState(false); // one switch for every part
  const [editing, setEditing] = useState<LineTarget | null>(null);

  if (script.isPending) {
    return (
      <div className="space-y-3">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-24 w-full rounded-xl" />
        <Skeleton className="h-64 w-full rounded-xl" />
      </div>
    );
  }
  if (script.isError) {
    return <LoadError what="the script" error={script.error} onRetry={() => script.refetch()} retrying={script.isFetching} />;
  }

  const { parts, playbook_version, hooks_playbook_version } = script.data;
  const hasPlaybook = playbook_version != null || hooks_playbook_version != null;
  return (
    <>
      {hasPlaybook && (
        <p className="mb-3 text-xs text-muted-foreground">
          <Link href="/script-improvements" className="underline-offset-2 hover:underline">
            {playbook_version != null && `Written with playbook v${playbook_version}`}
            {playbook_version != null && hooks_playbook_version != null && " · "}
            {hooks_playbook_version != null && `${playbook_version != null ? "hooks" : "Hooks"} with v${hooks_playbook_version}`}
          </Link>
        </p>
      )}
      <Tabs defaultValue={String(parts[0]?.part ?? 1)}>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <TabsList className="flex-wrap group-data-horizontal/tabs:h-auto">
            {parts.map((p) => (
              <TabsTrigger key={p.part} value={String(p.part)}>
                {p.checks.length > 0 && <TriangleAlert className="text-destructive" aria-label="Has failing checks" />}
                Part {p.part} · {Math.round(p.seconds)} s
              </TabsTrigger>
            ))}
          </TabsList>
          <div className="ml-auto flex items-center gap-2">
            <Switch id="script-show-more" size="sm" checked={showMore} onCheckedChange={setShowMore} />
            <Label htmlFor="script-show-more" className="text-xs text-muted-foreground">Show {lineLabels(language).voice.toLowerCase()} and pictures</Label>
          </div>
        </div>
        {parts.map((p) => (
          <TabsContent key={p.part} value={String(p.part)} className="pt-3">
            <ScriptPartView
              part={p}
              mode={mode}
              showMore={showMore}
              onEdit={editable ? setEditing : undefined}
            />
          </TabsContent>
        ))}
      </Tabs>
      <EditLineDialog storyId={storyId} target={editing} onClose={() => setEditing(null)} />
    </>
  );
}
