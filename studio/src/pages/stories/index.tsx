import Head from "next/head";
import Link from "next/link";
import { BookOpen, Plus, RefreshCw, TriangleAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "@/components/page-header";
import { StoryTable } from "@/components/stories/story-table";
import { useStories } from "@/features/stories/hooks";

const NewStoryButton = () => (
  <Button nativeButton={false} render={<Link href="/stories/new" />}>
    <Plus /> New story
  </Button>
);

export default function StoriesPage() {
  const stories = useStories();

  let body: React.ReactNode;
  if (stories.isPending) {
    body = (
      <div className="space-y-2">
        {Array.from({ length: 5 }, (_, i) => (
          <Skeleton key={i} className="h-14 w-full rounded-lg" />
        ))}
      </div>
    );
  } else if (stories.isError) {
    body = (
      <Empty className="border">
        <EmptyHeader>
          <EmptyMedia variant="icon"><TriangleAlert /></EmptyMedia>
          <EmptyTitle>Couldn’t load your stories</EmptyTitle>
          <EmptyDescription>{stories.error.message}. Is the API running?</EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          <Button variant="outline" onClick={() => stories.refetch()}>
            <RefreshCw className={stories.isFetching ? "animate-spin" : undefined} /> Retry
          </Button>
        </EmptyContent>
      </Empty>
    );
  } else if (stories.data.length === 0) {
    body = (
      <Empty className="border">
        <EmptyHeader>
          <EmptyMedia variant="icon"><BookOpen /></EmptyMedia>
          <EmptyTitle>No stories yet</EmptyTitle>
          <EmptyDescription>Start from a transcript or a pasted brief and review each step as it is made.</EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          <NewStoryButton />
        </EmptyContent>
      </Empty>
    );
  } else {
    body = <StoryTable stories={stories.data} />;
  }

  return (
    <div className="mx-auto max-w-[1800px] space-y-6">
      <Head>
        <title>Stories · ReelGen studio</title>
      </Head>
      <PageHeader icon={BookOpen} title="Stories" description="Series made step by step. You approve each step before the next one runs." actions={<NewStoryButton />} />
      {body}
    </div>
  );
}
