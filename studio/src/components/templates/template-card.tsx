import Link from "next/link";
import { Heart, MessageCircle } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { askLabel, compact, plainLabel, toldByLabel } from "@/features/templates/labels";
import type { Template } from "@/features/templates/types";

export function TemplateCard({ t }: { t: Template }) {
  const loop = t.loop;
  return (
    <Link href={`/templates/${encodeURIComponent(t.id)}`} className="block">
      <Card className="h-full transition-colors hover:bg-muted/40">
        <CardHeader>
          <CardTitle className="text-base">{t.name || t.id}</CardTitle>
          <p className="flex flex-wrap items-center gap-x-3 text-xs text-muted-foreground">
            {t.account && <span>@{t.account}</span>}
            <span className="inline-flex items-center gap-1"><Heart className="size-3" /> {compact(t.stats?.likes)}</span>
            <span className="inline-flex items-center gap-1"><MessageCircle className="size-3" /> {compact(t.stats?.comments)}</span>
            <span>{Math.round(t.duration_s)} s</span>
          </p>
        </CardHeader>
        <CardContent className="space-y-2">
          <div className="flex flex-wrap gap-1.5">
            {t.told_by && <Badge variant="secondary">{toldByLabel(t.told_by)}</Badge>}
            {t.hook?.type && <Badge variant="secondary">Hook: {plainLabel(t.hook.type)}</Badge>}
            {t.ending?.type && <Badge variant="secondary">End: {plainLabel(t.ending.type)}</Badge>}
            {t.ask?.kind && <Badge variant="outline">{askLabel(t.ask.kind)}</Badge>}
          </div>
          {loop && (
            <div className="space-y-1">
              <div className="flex flex-wrap gap-1.5">
                {t.own && <Badge>Our winner{t.from_post?.x != null && ` · ${t.from_post.x.toFixed(1)}x`}</Badge>}
                {loop.remake.due ? (
                  <Badge variant="outline">Remake due</Badge>
                ) : t.own && loop.remake.from ? (
                  <Badge variant="outline">Remake from {loop.remake.from}</Badge>
                ) : null}
                {loop.rest.resting && <Badge variant="outline" title={loop.rest.text}>Resting until {loop.rest.until}</Badge>}
              </div>
              <p className="text-xs text-muted-foreground">
                {loop.takes === 0
                  ? "No takes yet"
                  : `${loop.takes} takes · ${loop.posted} posted${loop.mean_x != null ? ` · avg ${loop.mean_x.toFixed(1)}x usual` : ""}`}
              </p>
            </div>
          )}
          {t.lessons?.[0] && <p className="line-clamp-3 text-sm text-muted-foreground">{t.lessons[0]}</p>}
        </CardContent>
      </Card>
    </Link>
  );
}
