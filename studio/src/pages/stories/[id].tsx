import type { GetServerSideProps } from "next";
import Head from "next/head";
import Link from "next/link";
import { useRouter } from "next/router";
import { RefreshCw, TriangleAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Skeleton } from "@/components/ui/skeleton";
import { MakeRunPanel } from "@/components/stories/make-run-panel";
import { StepPanel } from "@/components/stories/step-panel";
import { StepRail } from "@/components/stories/step-rail";
import { StoryHeader } from "@/components/stories/story-header";
import { useStory } from "@/features/stories/hooks";
import { isNotUsed, isStepName, stepsFor } from "@/features/stories/steps";
import type { StepName } from "@/lib/api/types";

export const getServerSideProps: GetServerSideProps<{ id: string }> = async ({ params }) =>
  typeof params?.id === "string" ? { props: { id: params.id } } : { notFound: true };

export default function StoryPage({ id }: { id: string }) {
  return <StoryWorkspace key={id} id={id} />;
}

function StoryWorkspace({ id }: { id: string }) {
  const { query } = useRouter();
  const story = useStory(id);

  if (story.isPending) {
    return (
      <div className="mx-auto max-w-[1400px] space-y-6">
        <Skeleton className="h-16 w-80" />
        <div className="grid gap-6 md:grid-cols-[220px_1fr]">
          <Skeleton className="h-72 w-full rounded-xl" />
          <Skeleton className="h-96 w-full rounded-xl" />
        </div>
      </div>
    );
  }
  if (story.isError) {
    return (
      <Empty className="border">
        <EmptyHeader>
          <EmptyMedia variant="icon"><TriangleAlert /></EmptyMedia>
          <EmptyTitle>Couldn’t load this story</EmptyTitle>
          <EmptyDescription>{story.error.message}</EmptyDescription>
        </EmptyHeader>
        <EmptyContent className="flex-row justify-center">
          <Button variant="outline" onClick={() => story.refetch()}>
            <RefreshCw className={story.isFetching ? "animate-spin" : undefined} /> Retry
          </Button>
          <Button variant="outline" nativeButton={false} render={<Link href="/stories" />}>All stories</Button>
        </EmptyContent>
      </Empty>
    );
  }

  const data = story.data;
  const selected: StepName = isStepName(query.step) ? query.step : data.current;
  const step = data.steps.find((s) => s.name === selected) ?? data.steps[0];
  // The furthest step that has run: the only one whose lines can still be edited.
  const furthest = [...stepsFor(data)].reverse().find((s) => {
    const state = data.steps.find((x) => x.name === s.name);
    return (state?.status === "review" || state?.status === "approved") && !isNotUsed(state.note);
  });

  return (
    <div className="mx-auto max-w-[1400px] space-y-6">
      <Head>
        <title>{`${data.title || id} · ReelGen studio`}</title>
      </Head>
      <StoryHeader story={data} />
      <MakeRunPanel storyId={id} />
      <div className="grid items-start gap-6 md:grid-cols-[220px_minmax(0,1fr)]">
        <StepRail story={data} selected={step.name} />
        <StepPanel key={step.name} story={data} step={step} editable={furthest?.name === step.name} />
      </div>
    </div>
  );
}
