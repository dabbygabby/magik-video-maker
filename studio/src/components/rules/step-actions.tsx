import { useState } from "react";
import { Plus, ScrollText } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { LoadError } from "@/components/stories/load-error";
import { useAddRule, useRulePrompt } from "@/features/rules/hooks";
import type { KindFilter, RuleSection, RuleSource, RuleStep } from "@/lib/api/types";
import { SourceSelect } from "./edit-rule-sheet";

const slug = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 40);

export function AddRuleDialog({ step, sections, count }: { step: RuleStep; sections: [string, RuleSection][]; count: number }) {
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [source, setSource] = useState<RuleSource>("creator");
  const [section, setSection] = useState(sections[0]?.[0] ?? "");
  const [text, setText] = useState("");
  const add = useAddRule();
  const items = sections.map(([value, s]) => ({ value, label: s.title }));
  const submit = () =>
    add.mutate(
      {
        id: `${step}.${slug(title)}-${Math.random().toString(36).slice(2, 6)}`,
        title: title.trim(),
        source,
        evidence: "",
        kinds: {},
        status: "active",
        strength: "must",
        placements: [{ section, order: 1000 + count, text }],
        settings: [],
        check: null,
        history: [],
      },
      { onSuccess: () => { setOpen(false); setTitle(""); setText(""); } },
    );
  return (
    <>
      <Button variant="outline" onClick={() => setOpen(true)}><Plus /> Add a rule</Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="sm:max-w-xl">
          <DialogHeader>
            <DialogTitle>Add a rule</DialogTitle>
            <DialogDescription>It goes into the draft. Publish a version to use it.</DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            <div className="space-y-1.5"><Label>Title</Label><Input value={title} onChange={(e) => setTitle(e.target.value)} /></div>
            <div className="space-y-1.5"><Label>Where it comes from</Label><SourceSelect value={source} onChange={setSource} /></div>
            <div className="space-y-1.5">
              <Label>Which part of the prompt</Label>
              <Select items={items} value={section} onValueChange={(v) => v && setSection(v)}>
                <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>{items.map((i) => <SelectItem key={i.value} value={i.value}>{i.label}</SelectItem>)}</SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5"><Label>What the rule says</Label><Textarea rows={6} value={text} onChange={(e) => setText(e.target.value)} /></div>
          </div>
          <DialogFooter>
            <Button disabled={add.isPending || !title.trim() || !text.trim() || !section} onClick={submit}>
              {add.isPending && <Spinner />} Add rule
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

function PromptBody({ step, kind }: { step: string; kind: KindFilter }) {
  const q = useRulePrompt(step, true, kind);
  if (q.isPending) return <Skeleton className="h-64 w-full" />;
  if (q.isError) return <LoadError what="the prompt" error={q.error} onRetry={() => q.refetch()} retrying={q.isFetching} />;
  return (
    <ScrollArea className="min-h-0 flex-1">
      <div className="space-y-4 pr-3">
        {q.data.prompts.map((p) => (
          <div key={p.name} className="space-y-1.5">
            <p className="text-sm font-semibold">{p.name}</p>
            <pre className="rounded-lg border bg-muted/40 p-3 font-mono text-xs whitespace-pre-wrap">{p.text}</pre>
          </div>
        ))}
      </div>
    </ScrollArea>
  );
}

export function ShowPromptDialog({ step, kind }: { step: RuleStep; kind: KindFilter }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="outline" onClick={() => setOpen(true)}><ScrollText /> Show the prompt</Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="flex max-h-[85vh] flex-col sm:max-w-4xl">
          <DialogHeader>
            <DialogTitle>The prompt as it would read with your draft</DialogTitle>
            <DialogDescription>Words in double curly brackets are filled in per story.</DialogDescription>
          </DialogHeader>
          {open && <PromptBody step={step} kind={kind} />}
        </DialogContent>
      </Dialog>
    </>
  );
}
