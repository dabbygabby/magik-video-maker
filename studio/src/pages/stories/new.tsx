import Head from "next/head";
import { Plus } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { CreateStoryForm } from "@/components/stories/create-story-form";

export default function NewStoryPage() {
  return (
    <div className="mx-auto max-w-[1800px] space-y-6">
      <Head>
        <title>New story · ReelGen studio</title>
      </Head>
      <PageHeader icon={Plus} title="New story" description="Pick a source and a look. Claude drafts the story bible first." />
      <CreateStoryForm />
    </div>
  );
}
