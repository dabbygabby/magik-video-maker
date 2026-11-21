import { useState } from "react";
import Head from "next/head";
import { Scale } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PageHeader } from "@/components/page-header";
import { LoadError } from "@/components/stories/load-error";
import { EditRuleSheet } from "@/components/rules/edit-rule-sheet";
import { PublishActions } from "@/components/rules/publish-actions";
import { STEP_LABELS, StepTab } from "@/components/rules/step-tab";
import { VersionsTab } from "@/components/rules/versions-tab";
import { useRules } from "@/features/rules/hooks";
import { relativeTime } from "@/lib/format";
import type { RuleView } from "@/lib/api/types";

export default function RulesPage() {
  const q = useRules();
  const [editing, setEditing] = useState<RuleView | null>(null);
  const d = q.data;

  const actions = d && (
    <div className="flex flex-wrap items-center justify-end gap-3">
      <span className="text-sm text-muted-foreground">
        {d.published_version === null ? "Nothing published yet" : `Published v${d.published_version} · ${relativeTime(d.published_at)}`}
      </span>
      {d.changed.length > 0 && (
        <Badge variant="secondary">{d.changed.length} unpublished {d.changed.length === 1 ? "change" : "changes"}</Badge>
      )}
      <PublishActions next={(d.published_version ?? 0) + 1} changed={d.changed.length > 0} />
    </div>
  );

  let body: React.ReactNode;
  if (q.isPending) {
    body = (
      <div className="space-y-3">
        <Skeleton className="h-8 w-full max-w-3xl" />
        <Skeleton className="h-64 w-full rounded-xl" />
      </div>
    );
  } else if (q.isError) {
    body = <LoadError what="the rules" error={q.error} onRetry={() => q.refetch()} retrying={q.isFetching} />;
  } else {
    const view = q.data;
    body = (
      <>
        <Tabs defaultValue={view.steps[0]} className="gap-4">
          <TabsList className="flex-wrap group-data-horizontal/tabs:h-auto">
            {view.steps.map((s) => (
              <TabsTrigger key={s} value={s}>
                {STEP_LABELS[s]} ({view.rules.filter((r) => r.status === "active" && r.steps.includes(s)).length})
              </TabsTrigger>
            ))}
            <TabsTrigger value="versions">Versions</TabsTrigger>
          </TabsList>
          {view.steps.map((s) => (
            <TabsContent key={s} value={s}>
              <StepTab step={s} view={view} onEdit={setEditing} />
            </TabsContent>
          ))}
          <TabsContent value="versions">
            <VersionsTab versions={view.versions} inUse={view.published_version} />
          </TabsContent>
        </Tabs>
        <EditRuleSheet rule={editing} sections={view.sections} onClose={() => setEditing(null)} />
      </>
    );
  }

  return (
    <div className="mx-auto max-w-[1800px] space-y-6">
      <Head>
        <title>Rules · ReelGen studio</title>
      </Head>
      <PageHeader
        icon={Scale}
        title="Rules"
        description="Every rule your steps follow, in one place. Edit the draft, then publish a version; each step uses the newest published version."
        actions={actions}
      />
      {body}
    </div>
  );
}
