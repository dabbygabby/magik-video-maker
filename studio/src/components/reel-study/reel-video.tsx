import { useState } from "react";
import { VideoOff } from "lucide-react";

/** A played reel's video. The engine deletes downloaded videos once a reel is played (unless REEL_GAME_KEEP_FILES=1),
 *  so a missing file shows a short note instead of a broken player. */
export function ReelVideo({ jobId }: { jobId: string }) {
  const [missing, setMissing] = useState(false);
  if (missing)
    return (
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <VideoOff className="size-4" /> The video isn&apos;t kept after a reel is played.
      </p>
    );
  return (
    <video
      controls
      preload="metadata"
      src={`/api/reel-study/videos/${encodeURIComponent(jobId)}`}
      onError={() => setMissing(true)}
      className="max-h-[70vh] w-full max-w-sm rounded-xl bg-black"
    />
  );
}
