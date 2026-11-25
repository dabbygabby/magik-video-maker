import Head from "next/head";
import { Tv } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { ChannelForm } from "@/components/channels/channel-form";
import { useCreateChannel } from "@/features/channels/hooks";
import { emptyChannel, toChannelInput } from "@/features/channels/schemas";

export default function NewChannelPage() {
  const create = useCreateChannel();
  return (
    <div className="mx-auto max-w-[1800px] space-y-6">
      <Head>
        <title>New channel · ReelGen studio</title>
      </Head>
      <PageHeader icon={Tv} title="New channel" description="A channel holds the defaults every story on it starts from." />
      <ChannelForm mode="create" defaultValues={emptyChannel()} pending={create.isPending} onSubmit={(v) => create.mutate({ id: v.id, ...toChannelInput(v) })} />
    </div>
  );
}
