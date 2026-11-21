import { Pause, Play } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useAudioStore } from "@/stores/audio";

export function PlayButton({ src }: { src: string }) {
  const playing = useAudioStore((s) => s.playing && s.src === src);
  const toggle = useAudioStore((s) => s.toggle);
  return (
    <Button
      variant="secondary"
      size="icon-sm"
      aria-label={playing ? "Pause" : "Play"}
      onClick={(e) => {
        e.stopPropagation();
        toggle(src);
      }}
      onKeyDown={(e) => e.stopPropagation()}
    >
      {playing ? <Pause /> : <Play />}
    </Button>
  );
}
