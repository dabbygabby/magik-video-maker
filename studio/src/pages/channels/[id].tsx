import { useState } from "react";
import Head from "next/head";
import { useRouter } from "next/router";
import { RefreshCw, Trash2, Tv, TriangleAlert } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { PageHeader } from "@/components/page-header";
import { ChannelForm } from "@/components/channels/channel-form";
import { useChannel, useDeleteChannel, useUpdateChannel } from "@/features/channels/hooks";
import { fromChannel, toChannelInput } from "@/features/channels/schemas";

export default function EditChannelPage() {
  const router = useRouter();
  const id = typeof router.query.id === "string" ? router.query.id : "";
  const channel = useChannel(id);
  const update = useUpdateChannel(id);
  const remove = useDeleteChannel();
  const [confirming, setConfirming] = useState(false);

  let body: React.ReactNode;
  if (!router.isReady || channel.isPending) {
    body = <Skeleton className="mx-auto h-96 max-w-2xl rounded-xl" />;
  } else if (channel.isError) {
    body = (
      <Empty className="border">
        <EmptyHeader>
          <EmptyMedia variant="icon"><TriangleAlert /></EmptyMedia>
          <EmptyTitle>Couldn’t load this channel</EmptyTitle>
          <EmptyDescription>{channel.error.message}</EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          <Button variant="outline" onClick={() => channel.refetch()}>
            <RefreshCw className={channel.isFetching ? "animate-spin" : undefined} /> Retry
          </Button>
        </EmptyContent>
      </Empty>
    );
  } else {
    const c = channel.data;
    body = (
      <>
        <ChannelForm
          key={c.updated_at}
          mode="edit"
          defaultValues={fromChannel(c)}
          pending={update.isPending}
          onSubmit={(v) => update.mutate(toChannelInput(v))}
          extra={
            <Button type="button" variant="outline" className="ml-auto" onClick={() => { remove.reset(); setConfirming(true); }}>
              <Trash2 /> Delete
            </Button>
          }
        />
        <AlertDialog open={confirming} onOpenChange={setConfirming}>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>Delete {c.name}?</AlertDialogTitle>
              <AlertDialogDescription>
                {c.stories.length > 0
                  ? `${c.stories.length} ${c.stories.length === 1 ? "story uses" : "stories use"} this channel, so it may be refused.`
                  : "This can't be undone."}
              </AlertDialogDescription>
            </AlertDialogHeader>
            {remove.error && (
              <Alert variant="destructive">
                <AlertDescription>{remove.error.message}</AlertDescription>
              </Alert>
            )}
            <AlertDialogFooter>
              <AlertDialogCancel>Cancel</AlertDialogCancel>
              <Button variant="destructive" disabled={remove.isPending} onClick={() => remove.mutate(c.id)}>
                {remove.isPending && <Spinner />} Delete channel
              </Button>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      </>
    );
  }

  return (
    <div className="mx-auto max-w-[1800px] space-y-6">
      <Head>
        <title>{channel.data?.name ?? "Channel"} · ReelGen studio</title>
      </Head>
      <PageHeader icon={Tv} title={channel.data?.name ?? "Channel"} description={channel.data ? `${channel.data.id} · ${channel.data.stories.length} stories` : undefined} />
      {body}
    </div>
  );
}
