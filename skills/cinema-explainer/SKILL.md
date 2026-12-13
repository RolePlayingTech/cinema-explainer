---
name: cinema-explainer
description: Research and produce original cinema video essays, new movie premiere coverage, trailer breakdowns, filmmaking explainers, adaptations and film history. Use for topic discovery, source verification, scripts, shot plans, authorized footage, ElevenLabs narration, visual editing and publication QA.
compatibility: Python 3.10+, optional FFmpeg and ffprobe, web research access and authorized API credentials. Run tools from repository root.
---
# Cinema Explainer

Use this skill to take a topic from discovery to a review-ready episode. Follow the repository's AGENTS.md. See [source catalog](references/sources.md) and [production workflow](../../docs/production.md) when working in the repository. For standalone installations, keep the full repository available for tools and policy references.

## Workflow
1. Establish audience, target language, platform, duration, spoiler policy, region and budget. Defaults: 8–12 minute YouTube essay, no unannounced spoilers, no paid calls without authorization. Select a question, not just a movie title.
2. Discover upcoming/current theatrical and streaming releases using current regional sources, official studio schedules and optional metadata APIs. Rank topics by audience relevance, recency, novelty, evidence, legal visual availability and production effort. Record the date of the event separately from the publication date. Do not invent trend metrics.
3. Research primary sources (press notes, interviews, film credits, official trailers, original books, scholarly sources) and corroborate with reputable independent reporting. Keep a claim ledger; distinguish reporting, interpretation and fan speculation. Do not present plot summaries or review quotations as first-hand experience.
4. Write an original narrative: open with a concrete tension/question and its stakes; avoid generic openings, repeated templates, empty adjectives and formulaic AI prose. Read aloud. Mark pronunciation and spoilers. Keep a consistent argument and a meaningful conclusion. Use natural target-language writing rather than literal translation.
5. Create a shot plan before acquiring anything. Choose exactly what the viewer needs to see, why, for how long, and how narration engages with it. Mix original typography, timelines, diagrams, maps where useful, custom animation, authorized behind-the-scenes footage and relevant stills. Do not use movie clips as wallpaper. Track source and rights status for every asset, including music, posters and trailers.
6. Discover footage with the catalog. For licensed assets, obtain them through the provider's permitted access method. For an exception-based quotation, record the critical purpose, minimum necessary extent, jurisdiction, attribution and review decision. Never assume a press kit, subscription, API, or official YouTube upload grants reuse rights. No access-control bypasses. Use original graphics or cleared alternatives when blocked.
7. Inspect actual footage and frames, not merely filenames. Verify title, edition, actors, scene, aspect ratio, subtitles, visual quality and audio. No fake scenes presented as genuine. Use `python -m tools.cinema probe FILE` for technical metadata. VLM and scene detection are optional extensions, not implemented in the starter.
8. Prepare the script in UTF-8. Use the local ElevenLabs config and dry-run TTS first. For full scripts, split at natural sections and audit continuity and pronunciation; the starter handles short inputs only. Keep original film dialogue only when justified and cleared; avoid copyrighted music unless rights are documented.
9. Compose with suitable tools (FFmpeg, Remotion, HTML/SVG/Canvas). Use intentional pacing, legible labels, varied shot sizes, accurate timelines and original visual identity. Preview and watch the full render. Do not hide rights problems through mirroring, pitch shifting or cropping.
10. Validate the manifest, check evidence manually, listen to narration, inspect final video/audio/captions and prepare honest titles, thumbnail concepts, description, chapters and attribution. A successful mechanical validation is not publication permission. No automatic publishing until authorized and all gates pass.

## Deliverables
Research ledger, original script, shot plan, rights/credits manifest, narration and caption files, render project and master video, thumbnail variants and metadata, QA report and explicit blockers. Preserve reusable source IDs and time ranges. Keep media and working artifacts out of Git.
