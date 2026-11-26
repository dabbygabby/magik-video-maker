These are {{count}} frames from an iPhone screen recording of Instagram's own "Reel insights" screens. They are numbered {{numbers}}, in that order (the images are attached in that order). Return one item per frame, with its number as "i". Read only what is legible on THAT frame. Never guess, and never carry a number over from another frame. A frame in the middle of a scroll may show only part of a section. Skip a number that is cut off or blurry.

Screen types ("screen"):
- grid: the profile grid of reels (its view counts are NOT this reel's views: return no values).
- post: one reel playing, with its big cover text, the icon row and "View insights".
- insights: the "Reel insights" page. "tab" is overview, engagement or audience (the tab that is selected); "none" on the other screens.
- other: anything else (menus, home screen, loading).

"account": the username shown (profile header or post screen), else "". "cover_text": the reel's big cover or caption text on screen, exactly as written, else "".

"values": a list of {field, value, label, at}. Copy the number exactly as shown (keep commas, %, s, K). "label" and "at" are "" unless said below.
- views, viewers, avg_watch_time ("21s"), follows: the Summary block (Overview).
- profile_visits, follows: "Actions after viewing".
- likes, comments, reposts, shares, saves: the labelled "Interactions" list (Engagement).
- icon_likes, icon_comments, icon_reposts, icon_shares, icon_saves: the icon row under the small thumbnail at the top of Reel insights, or on the post screen (heart, bubble, two arrows, paper plane, bookmark).
- skip_rate, share_rate, like_rate, save_rate, repost_rate, comment_rate: "What affects your views". value "37.8%"; label "lower", "higher" or "typical" as written next to it, else "".
- curve_point: "How long people watched your reel", ONLY the label shown where the viewer has touched the chart: value "53%", at "0:05". Never the axis (100%, 50%) or the "Views over time" chart.
- curve_end: the x-axis end label of that chart, e.g. "1:03" (the reel's length).
- followers, non_followers: "Who viewed your reel" percentages (Audience).
- "source:<name as shown>": "Top sources of views", e.g. field "source:Reels tab", value "76.2%".
- "age:<bucket>": Audience details > Age, e.g. field "age:13-17", value "20.3%".
- posted: a date shown for the reel, if any.

The axis numbers of the "Views over time" and "When people liked your reel" charts are NOT values.
