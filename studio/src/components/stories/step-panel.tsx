import { useState } from "react";
import { History, MessageSquareText, Play, RefreshCw, TriangleAlert } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useApprove, useApproveAndContinue, useRunStep, useSkipStep } from "@/features/stories/hooks";
import { inSentence, isNotUsed, isPassedOver, isSkipped, nextStep, previousStep, stepConfig } from "@/features/stories/steps";
import type { DesignCharacter, Drawing, PartRef, SceneRef, ShotRef, StepName, StepState, Story } from "@/lib/api/types";
import { AnimationView } from "./animation-view";
import { BibleView } from "./bible-view";
import { CastView } from "./cast-view";
import { KitView } from "./kit-view";
import { OutlineView } from "./outline-view";
import { RedoDialog, type RedoItem } from "./redo-dialog";
import { RetentionView } from "./retention-view";
import { ScriptView } from "./script-view";
import { SoundView } from "./sound-view";
import { SourceView } from "./source-view";
import { StatusBadge } from "./status-badge";
import { RoomStoryView } from "./room-story-view";
import { StepProgress } from "./step-progress";
import { StoryboardView } from "./storyboard-view";
import { VoicesView } from "./voices-view";

// steps whose content stays visible while they run or after they fail (pictures and sounds arrive as they land)
const LIVE_STEPS: StepName[] = ["cast", "kit", "voices", "retention", "sound", "storyboard", "animate"];
const HAS_RUN: StepState["status"][] = ["review", "approved", "stale", "failed"];

interface ContentProps {
  story: Story;
  step: StepState;
  editable: boolean;
  /** Nothing is running or pending and the previous step is approved. */
  canAct: boolean;
  onRedraw?: (drawing: Drawing) => void;
  onPickCast?: (character: DesignCharacter, candidateId: string) => void;
  onDrawAngles?: (character: DesignCharacter) => void;
  onMarkDrag?: (character: DesignCharacter) => void;
  onRedoScene?: (item: { ref: SceneRef; label: string }) => void;
  onRedoShot?: (item: { ref: ShotRef; label: string }) => void;
  onReplanPart?: (item: { ref: PartRef; label: string }) => void;
  onRemix?: () => void;
  onApplyFixes?: (ids: string[]) => void;
}

function StepContent({ story, step, editable, canAct, onRedraw, onPickCast, onDrawAngles, onMarkDrag, onRedoScene, onRedoShot, onReplanPart, onRemix, onApplyFixes }: ContentProps) {
  const live = step.status === "running";
  switch (step.name) {
    case "source":
      return <SourceView story={story} />;
    case "bible":
      return <BibleView storyId={story.id} look={story.look} />;
    case "outline":
      return story.writer === "room" ? <RoomStoryView storyId={story.id} canEdit={canAct} /> : <OutlineView storyId={story.id} canEdit={canAct} />;
    case "cast":
      return <CastView storyId={story.id} live={live} onRedraw={onRedraw} onPick={onPickCast} onDrawAngles={onDrawAngles} onMarkDrag={onMarkDrag} />;
    case "kit":
      return <KitView storyId={story.id} live={live} onRedraw={onRedraw} />;
    case "voices":
      return <VoicesView storyId={story.id} live={live} canEdit={canAct} onRedoScene={onRedoScene} />;
    case "retention":
      return <RetentionView storyId={story.id} live={live} canEdit={canAct} onApply={onApplyFixes} />;
    case "sound":
      return <SoundView storyId={story.id} live={live} canEdit={canAct} onRemix={onRemix} />;
    case "storyboard":
      return <StoryboardView storyId={story.id} live={live} onRedoShot={onRedoShot} onReplanPart={onReplanPart} />;
    case "animate":
      return <AnimationView storyId={story.id} live={live} onRedoShot={onRedoShot} onReanimatePart={onReplanPart} />;
    case "script":
    case "hooks":
      return <ScriptView storyId={story.id} mode={step.name} editable={editable} />;
  }
}

interface Props {
  story: Story;
  step: StepState;
  /** This is the latest step that has run, so its lines can still be edited. */
  editable: boolean;
}

/** One frame for every step: what it is, what state it is in, and what to do next. */
export function StepPanel({ story, step, editable }: Props) {
  const [redoOpen, setRedoOpen] = useState(false);
  // the picture stays set while the dialog closes, so its title doesn't flip back mid-animation
  const [redrawing, setRedrawing] = useState<RedoItem | null>(null);
  const [redrawOpen, setRedrawOpen] = useState(false);
  const openRedraw = (d: RedoItem) => {
    setRedrawing(d);
    setRedrawOpen(true);
  };
  const run = useRunStep(story.id);
  const skip = useSkipStep(story.id);
  const approve = useApprove(story.id);
  const approveContinue = useApproveAndContinue(story.id);

  const config = stepConfig(step.name, story.writer);
  const next = nextStep(step.name, story);
  // the step before this one, passing over skipped or unused steps (a transcript story has no outline)
  const findPrev = () => {
    let p = previousStep(step.name, story);
    while (p && isPassedOver(story.steps.find((s) => s.name === p?.name)?.note)) p = previousStep(p.name, story);
    return p;
  };
  const prev = findPrev();
  const prevState = prev ? story.steps.find((s) => s.name === prev.name) : null;
  const anyRunning = story.steps.some((s) => s.status === "running");
  const blockedReason =
    prev && prevState?.status !== "approved" ? `Approve ${inSentence(prev.label)} first` : anyRunning ? "Another step is running" : null;
  const busy = run.isPending || skip.isPending || approve.isPending || approveContinue.isPending;
  const Icon = config.icon;

  const hasContent = step.status === "review" || step.status === "approved" || step.status === "stale";
  const canAct = !busy && !anyRunning && (!prev || prevState?.status === "approved");
  const hasRun = HAS_RUN.includes(step.status);
  const notUsed = step.status === "approved" && isNotUsed(step.note);
  const skipped = (config.optional || step.name === "outline") && step.status === "approved" && isSkipped(step.note);
  const showContent =
    (hasContent && !skipped && !notUsed) ||
    (LIVE_STEPS.includes(step.name) && (step.status === "running" || step.status === "failed")) ||
    (step.name === "voices" && step.status === "not_started"); // voices can be cast before narrating
  const canRedraw = (step.name === "cast" || step.name === "kit") && hasRun && canAct;

  return (
    <div className="space-y-5">
      <div className="space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <Icon className="size-5 text-muted-foreground" />
          <h2 className="text-lg font-semibold">{config.label}</h2>
          <StatusBadge status={step.status} />
        </div>
        <p className="text-sm text-muted-foreground">{config.description}</p>
        {step.note && hasContent && !skipped && !notUsed && <p className="text-sm text-muted-foreground">The last run followed your note: “{step.note}”</p>}
      </div>

      {notUsed && (
        <div className="rounded-xl border border-dashed p-4">
          <p className="text-sm text-muted-foreground">Not used. {step.note?.replace(/^Not used:?\s*/, "")}</p>
        </div>
      )}

      {skipped && (
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-dashed p-4">
          {step.name === "outline" ? (
            <p className="text-sm text-muted-foreground">Not needed. This story starts from a transcript, so the script follows it directly.</p>
          ) : (
            <>
              <p className="text-sm text-muted-foreground">Skipped. You can still run it.</p>
              <Button variant="outline" disabled={busy || anyRunning} onClick={() => run.mutate({ step: step.name })}>
                {run.isPending ? <Spinner /> : <Play />} Run {inSentence(config.label)}
              </Button>
            </>
          )}
        </div>
      )}

      {step.status === "not_started" && (
        <div className="space-y-3 rounded-xl border border-dashed p-4">
          <p className="text-sm text-muted-foreground">{config.willDo}</p>
          <div className="flex flex-wrap items-center gap-3">
            <Button disabled={busy || blockedReason !== null} onClick={() => run.mutate({ step: step.name })}>
              {run.isPending ? <Spinner /> : <Play />} Run {inSentence(config.label)}
            </Button>
            {config.optional && (
              <Button variant="outline" disabled={busy || blockedReason !== null} onClick={() => skip.mutate(step.name)}>
                {skip.isPending && <Spinner />} Skip this step
              </Button>
            )}
            {blockedReason && <span className="text-sm text-muted-foreground">{blockedReason}</span>}
          </div>
        </div>
      )}

      {step.status === "running" && <StepProgress step={step} />}

      {step.status === "failed" && (
        <Alert variant="destructive">
          <TriangleAlert />
          <AlertTitle>{config.label} failed</AlertTitle>
          <AlertDescription>{step.error ?? "Something went wrong."}</AlertDescription>
          <div className="col-start-2 pt-2">
            <Button variant="outline" size="sm" disabled={busy} onClick={() => setRedoOpen(true)}>
              <RefreshCw /> Try again
            </Button>
          </div>
        </Alert>
      )}

      {step.status === "stale" && (
        <Alert>
          <History />
          <AlertTitle>An earlier step changed after this ran</AlertTitle>
          <AlertDescription>What you see may not match the latest version. Run it again to bring it up to date.</AlertDescription>
          <div className="col-start-2 pt-2">
            <Button size="sm" disabled={busy || blockedReason !== null} onClick={() => run.mutate({ step: step.name })}>
              {run.isPending ? <Spinner /> : <RefreshCw />} Run again
            </Button>
            {blockedReason && <span className="ml-3 text-sm text-muted-foreground">{blockedReason}</span>}
          </div>
        </Alert>
      )}

      {showContent && (
        <StepContent
          story={story}
          step={step}
          editable={editable}
          canAct={canAct}
          onRedraw={canRedraw ? openRedraw : undefined}
          onPickCast={canRedraw ? (c, pick) => run.mutate({ step: "cast", item: { ...c.front.ref, pick } }) : undefined}
          onDrawAngles={canRedraw ? (c) => run.mutate({ step: "cast", item: { kind: "view", id: c.id, view: "all" } }) : undefined}
          onMarkDrag={canRedraw ? (c) => run.mutate({ step: "cast", item: { kind: "drag", id: c.id } }) : undefined}
          onRedoScene={step.name === "voices" && hasRun && canAct ? openRedraw : undefined}
          onRedoShot={(step.name === "storyboard" || step.name === "animate") && hasRun && canAct ? openRedraw : undefined}
          onReplanPart={(step.name === "storyboard" || step.name === "animate") && hasRun && canAct ? openRedraw : undefined}
          onApplyFixes={step.name === "retention" && hasRun && canAct ? (ids) => run.mutate({ step: "retention", item: { kind: "fixes", ids } }) : undefined}
          onRemix={step.name === "sound" && hasRun && canAct ? () => run.mutate({ step: "sound", item: { kind: "mix" } }) : undefined}
        />
      )}

      {hasContent && !notUsed && (
        <>
          <div className="flex flex-wrap items-center gap-2 border-t pt-4">
            {step.status === "review" && (
              <Button
                disabled={busy}
                onClick={() => (next ? approveContinue.mutate(step.name) : approve.mutate(step.name))}
              >
                {(approve.isPending || approveContinue.isPending) && <Spinner />}
                {next ? "Approve and continue" : "Approve"}
              </Button>
            )}
            {step.status === "approved" && next && story.steps.find((s) => s.name === next.name)?.status === "not_started" && (
              <Button disabled={busy || anyRunning} onClick={() => run.mutate({ step: next.name })}>
                <Play /> Run {inSentence(next.label)}
              </Button>
            )}
            <Button variant="outline" disabled={busy || anyRunning} onClick={() => setRedoOpen(true)}>
              <MessageSquareText /> Redo with a note
            </Button>
          </div>
        </>
      )}

      <RedoDialog storyId={story.id} step={step.name} open={redoOpen} onOpenChange={setRedoOpen} />
      <RedoDialog
        storyId={story.id}
        step={step.name}
        item={redrawing}
        open={redrawOpen}
        onOpenChange={setRedrawOpen}
      />
    </div>
  );
}
