# Source catalog

Documentation reviewed on 2026-12-13 for the implemented interfaces and selected providers. A link is not a guarantee of current access, coverage, cost or reuse permission. Recheck terms and pricing before integration.

| Source | Purpose | Status |
|---|---|---|
| [TMDB upcoming](https://developer.themoviedb.org/reference/movie-upcoming-list), [videos](https://developer.themoviedb.org/reference/movie-videos), [FAQ](https://developer.themoviedb.org/docs/faq) | Regional film discovery, trailer metadata | CLI adapter; mock tests only. Commercial licensing and attribution required as applicable. |
| [YouTube Data API](https://developers.google.com/youtube/v3/docs/search/list), [policies](https://developers.google.com/youtube/terms/developer-policies) | Official trailer discovery, metadata | CLI adapter; mock tests only. Not a video-download API. Verify channel ownership independently. |
| [ElevenLabs TTS](https://elevenlabs.io/docs/api-reference/text-to-speech/convert/) | Narration | CLI adapter; mock tests only; paid live use opt-in. |
| [Netflix Media Center](https://media.netflix.com/en/), [press access](https://media.netflix.com/en/apply), [Sony press resources](https://www.sonypictures.com/corp/presscontact.html), [Disney Press](https://press.disney.co.uk/), [Kino Świat](https://pr.kinoswiat.pl/), [UIP Poland](https://uip.com.pl/) | Official EPK, b-roll, interviews, stills, featurettes | Research candidates; verify access and each asset's editorial terms; some require approval. |
| [Clip.Cafe](https://github.com/ClipCafe/clipcafe), [Find Scene](https://find-scene.com/docs/) | Search scenes and quotes | Documented APIs; optional integrations, not implemented. Review third-party code and rights before any use. Do not assume download entitlement equals publishing rights. |
| [Find Any Footage](https://findanyfootage.com/docs) | Shot-level archival search and MCP | Documented MCP; optional, not implemented. Verify archive license evidence. |
| [Kinolab](https://www.kinolab.org/), [ShotDeck](https://shotdeck.com/), [FilmGrab](https://film-grab.com/) | Film language and visual references | Research only unless licensed for reuse. |
| [Movieclips](https://www.youtube.com/@MOVIECLIPS), [FilmIsNow](https://www.youtube.com/@FilmIsNow) | Scene and promotional discovery | Reference links only; not permission to download or reupload. |
| [Internet Archive](https://archive.org/details/movies), [Prelinger](https://archive.org/details/prelinger), [Wikimedia Commons](https://commons.wikimedia.org/), [Library of Congress](https://www.loc.gov/film-and-videos/), [European Film Gateway](https://www.europeanfilmgateway.eu/) | Archival footage and images | Verify item-level copyright, territory and attribution. |
| [Pexels](https://www.pexels.com/videos/), [Pixabay](https://pixabay.com/videos/) | Generic supplemental stock | Check current license, restrictions and depicted rights. |
| [JustWatch](https://apis.justwatch.com/docs/api/), [Google Trends](https://trends.google.com/), [The Numbers](https://www.the-numbers.com/), [Box Office Mojo](https://www.boxofficemojo.com/) | Streaming availability, trends, box office | Candidates; verify API access, commercial terms, methodology and timestamps. No scraper implemented. |
| [Deadline](https://deadline.com/), [Variety](https://variety.com/), [Hollywood Reporter](https://www.hollywoodreporter.com/), official festival and award sites | News, interviews, industry context | Research, corroborate, do not republish articles. |
| [YouTube monetization](https://support.google.com/youtube/answer/1311392), [copyright](https://support.google.com/youtube/topic/2676339) | Platform requirements | Reused-content rules and copyright are separate. Critical review may qualify for monetization but does not guarantee clearance. |

## Suggested additional tools (not bundled)
- FFmpeg/ffprobe: decoding, cuts, normalization and final QC; [docs](https://ffmpeg.org/documentation.html).
- [PySceneDetect](https://www.scenedetect.com/): local shot boundaries on authorized footage.
- [Whisper](https://github.com/openai/whisper): local transcription; verify transcript and source rights.
- [Remotion](https://www.remotion.dev/docs/): programmatic motion graphics; review commercial license if applicable.
- Playwright: inspect original HTML graphics and render screenshots; avoid automated bypass of third-party site restrictions.
- A vision-language model: tag actual clips locally or with a permitted provider, never send restricted media without authorization.
- Local SQLite/JSON: searchable asset metadata, provenance and timecodes; avoid a vector database until necessary.
- Mumro: optional later publication adapter; no connector is implemented and no account access is assumed.
