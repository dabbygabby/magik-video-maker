import { useState } from "react";
import Link from "next/link";
import { TriangleAlert } from "lucide-react";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { lineLabels } from "@/features/stories/languages";
import { useStory, useStoryHooks, useStoryScript } from "@/features/stories/hooks";
import { AdviceList, EditorVerdict } from "./editor-verdict";
import { RoomJudges } from "./room-judges";
import { LoadError } from "./load-error";
import { EditLineDialog, type LineTarget } from "./edit-line-dialog";
import { HookVariants } from "./hook-variants";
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
  const hooks = useStoryHooks(storyId, mode === "hooks");
  const story = useStory(storyId).data;
  const language = story?.language ?? "hinglish";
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

  const { parts, rulebook_version, hooks_rulebook_version, editor, advice } = script.data;
  const hasRulebook = rulebook_version != null || hooks_rulebook_version != null;
  return (
    <>
      {hasRulebook && (
        <p className="mb-3 text-xs text-muted-foreground">
          <Link href="/rules" className="underline-offset-2 hover:underline">
            {rulebook_version != null && `Written with rulebook v${rulebook_version}`}
            {rulebook_version != null && hooks_rulebook_version != null && " · "}
            {hooks_rulebook_version != null && `${rulebook_version != null ? "hooks" : "Hooks"} with v${hooks_rulebook_version}`}
          </Link>
        </p>
      )}
      {mode === "script" && story?.writer === "room" && <RoomJudges storyId={storyId} />}
      {mode === "script" && editor && <EditorVerdict editor={editor} />}
      {mode === "script" && advice && advice.length > 0 && <AdviceList advice={advice} />}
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
          <TabsContent key={p.part} value={String(p.part)} className="space-y-4 pt-3">
            {mode === "hooks" && hooks.data?.parts.find((h) => h.part === p.part) && (
              <HookVariants storyId={storyId} hooks={hooks.data.parts.find((h) => h.part === p.part)!} editable={editable} />
            )}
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
