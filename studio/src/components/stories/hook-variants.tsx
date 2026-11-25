import { useState } from "react";
import { Pencil } from "lucide-react";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useSetHookMain } from "@/features/stories/hooks";
import type { HookAngle, HookPart, HookVariant } from "@/lib/api/types";
import { EditHookDialog, type HookTarget } from "./edit-hook-dialog";

const ANGLE_LABELS: Record<HookAngle, string> = {
  pain: "Pain",
  number: "Number",
  question: "Question",
  surprise: "Surprise",
  claim: "Bold claim",
};

interface Props {
  storyId: string;
  hooks: HookPart;
  /** Only the latest step that has run lets you change hooks. */
  editable: boolean;
}

/** The five hooks of one part: pick the main one or edit any. */
export function HookVariants({ storyId, hooks, editable }: Props) {
  const setMain = useSetHookMain(storyId);
  const [choosing, setChoosing] = useState<HookVariant | null>(null);
  const [editing, setEditing] = useState<HookTarget | null>(null);
  if (hooks.variants.length < 2) return null; // hooks written before variants have just the one

  return (
    <section className="space-y-3">
      <h4 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">Five hooks for this part</h4>
      <div className="grid gap-3 lg:grid-cols-2">
        {hooks.variants.map((v) => {
          const isMain = v.index === hooks.main;
          return (
            <Card key={v.index} size="sm" className={isMain ? "ring-2 ring-primary" : undefined}>
              <CardHeader>
                <CardTitle className="flex flex-wrap items-center gap-2">
                  <Badge variant="secondary">{v.angle ? ANGLE_LABELS[v.angle] : "Hook"}</Badge>
                  {isMain && <Badge>Main</Badge>}
                  {v.index === hooks.claude_main && <Badge variant="outline">Claude would post this first</Badge>}
                </CardTitle>
                {editable && (
                  <CardAction className="flex gap-2">
                    <Button size="sm" variant="outline" onClick={() => setEditing({ part: hooks.part, variant: v, isMain })}>
                      <Pencil /> Edit
                    </Button>
                    {!isMain && (
                      <Button size="sm" onClick={() => setChoosing(v)} disabled={setMain.isPending}>
                        Use as main
                      </Button>
                    )}
                  </CardAction>
                )}
              </CardHeader>
              <CardContent className="space-y-3">
                <ul className="space-y-1 text-sm">
                  {v.opening.map((l, i) => (
                    <li key={i}>{l.hinglish}</li>
                  ))}
                </ul>
                <div className="rounded-lg border-2 px-3 py-3 text-center text-lg leading-tight font-extrabold tracking-tight uppercase">{v.hook_text}</div>
                {v.why && <CardDescription>{v.why}</CardDescription>}
                {v.advice.length > 0 && (
                  <ul className="space-y-1 text-xs text-muted-foreground">
                    {v.advice.map((a) => (
                      <li key={a}>{a}</li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>
          );
        })}
      </div>
      <AlertDialog open={choosing !== null} onOpenChange={(open) => !open && setChoosing(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Use this hook as the main one?</AlertDialogTitle>
            <AlertDialogDescription>
              The script changes to open with this hook, and every step after Hooks (retention check, storyboard, voices, sound,
              animation) is marked out of date. Drawings stay.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={() => choosing && setMain.mutate({ part: hooks.part, index: choosing.index })}>Use as main</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
      <EditHookDialog storyId={storyId} target={editing} onClose={() => setEditing(null)} />
    </section>
  );
}
