# 0056: The blind judge: a tested judge per kind of reel; no test, no vote

Date: 2026-12-01. Follows the 1 Dec 2026 judge (docs/judge.md).

## Context

On 1 Dec 2026 a blind judge, calibrated on 61 real clips, led to the four scripts the creator called nailed, and scored
seven scripts the creator had rejected under its bar. The room's own viewers had said they would send all of those rejects that
they read. It lived in scratch folders, for one channel.

## Decision

`reelgen/judge/`: the same judge, unchanged, for any kind of reel. Each kind has its own clips (hits and flops of the same
creators), its own test on held-back clips and its own bar, fixed before any score. A judge that fails its test gives
advice and no vote. Nothing in the flow uses it until a later decision. The finder keeps every listed creator's flops
(`creators.json`). Other people's words never enter git.

## Consequences

It does not carry over by itself: Hinglish horror narration tests as a coin (0.51), other English skits at 0.64. The
trust test is what keeps such a judge from voting. Number 0055 belongs to the Chatterbox voices branch.
