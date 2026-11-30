import { useState } from "react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { FieldGroup } from "@/components/ui/field";
import { Spinner } from "@/components/ui/spinner";
import { FormField } from "@/components/forms/form-field";
import { OptionSelect } from "@/components/library/option-select";
import { useChannels } from "@/features/channels/hooks";
import { PACES, PACE_TEMPLATE_HINT, goalDefaults, paceLabel, toAskChoices } from "@/features/stories/goals";
import { useSetStoryReel } from "@/features/stories/hooks";
import { GOALS } from "@/lib/kinds";
import type { Asks, Goal, Story } from "@/lib/api/types";
import { AsksPicker } from "./asks-picker";

/** Change a story's goal, asks and pace. */
export function ReelSettingsDialog({ story, disabled }: { story: Story; disabled?: boolean }) {
  const [open, setOpen] = useState(false);
  const channels = useChannels();
  const channel = channels.data?.find((c) => c.id === story.channel);
  const offers = channel?.offers ?? [];
  const save = useSetStoryReel(story.id);
  const [goal, setGoal] = useState<Goal>(story.goal ?? "story");
  const [asks, setAsks] = useState<Asks>(story.asks ?? "writer");
  const [pace, setPace] = useState<string>(story.pace ?? "default");
  const goalPace = goalDefaults(channel, goal).pace;

  const reset = () => {
    setGoal(story.goal ?? "story");
    setAsks(story.asks ?? "writer");
    setPace(story.pace ?? "default");
    save.reset();
  };

  return (
    <Dialog open={open} onOpenChange={(o) => { setOpen(o); if (o) reset(); }}>
      <DialogTrigger render={<Button variant="outline" size="xs" disabled={disabled} />}>Change</DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Goal, asks and pace</DialogTitle>
          <DialogDescription>Takes effect the next time the script and storyboard are written.</DialogDescription>
        </DialogHeader>
        <FieldGroup>
          <FormField label="Goal" htmlFor="reel-goal" description={GOALS.find((g) => g.value === goal)?.hint}>
            <OptionSelect id="reel-goal" className="w-full" items={GOALS} value={goal} onValueChange={(v) => setGoal(v as Goal)} />
          </FormField>
          <FormField label="Asks" htmlFor="reel-asks-middle">
            <AsksPicker idPrefix="reel-asks" value={asks} offers={offers} onChange={setAsks} />
          </FormField>
          <FormField label="Pace" htmlFor="reel-pace" description={PACE_TEMPLATE_HINT}>
            <OptionSelect
              id="reel-pace"
              className="w-full"
              items={[{ value: "default", label: `Goal's default (${paceLabel(goalPace)})` }, ...PACES.map((p) => ({ value: p.value, label: p.label }))]}
              value={pace}
              onValueChange={setPace}
            />
          </FormField>
        </FieldGroup>
        {save.error && (
          <Alert variant="destructive">
            <AlertDescription>{save.error.message}</AlertDescription>
          </Alert>
        )}
        <DialogFooter>
          <Button
            disabled={save.isPending}
            onClick={() =>
              save.mutate(
                { goal, asks: toAskChoices(asks), pace: pace as "fast" | "measured" | "default" },
                { onSuccess: () => setOpen(false) },
              )
            }
          >
            {save.isPending && <Spinner />} Save
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
