# Source catalog

Documentation and field-tested acquisition adapters reviewed through December 2026. A link or tool adapter is not a guarantee of reuse rights—always verify item-level licenses and jurisdiction rules before publishing.

| Source | Purpose | Built-in CLI / Status |
|---|---|---|
| [Internet Archive](https://archive.org/details/movies) & [Prelinger Archives](https://archive.org/details/prelinger) | Public Domain / CC0 archival footage (1910s–1980s) | **Built-in (`tools.acquire search-ia` / `fetch-ia`)**; enforces `licenseurl` PD/CC0 verification and max file size. |
| [Wikimedia Commons](https://commons.wikimedia.org/) | PD, CC0, CC-BY archival stills, paintings, manuscripts, maps & NOAA/US-Gov videos | **Built-in (`tools.acquire search-commons` / `fetch-commons`)**; queries `imageinfo` API with polite `User-Agent`, 1.5s rate pacing, HTTP 429 retry, and open-license check. |
| [YouTube CC-BY](https://www.youtube.com/) (`yt-dlp`) | Verified Creative Commons Attribution HD b-roll (landscapes, aerials, infrastructure) | **Built-in (`tools.acquire search-yt-cc` / `fetch-yt --require-cc`)**; verifies `Creative Commons` in `metadata.license` and auto-selects `--js-runtimes node` on Windows. Always include full CC-BY attribution in the YouTube description. |
| Official Studio Trailers (`yt-dlp`) | Short (2–4s), muted critical/analytical quotation clips | **Built-in (`tools.acquire fetch-yt --no-audio`)**; copyrighted promotional material—requires explicit fair-use / quotation rationale (`art. 29 PrAut` / Fair Use), contact-sheet vetting to strip title cards/logos, and human legal review. |
| [Natural Earth 50m Vector](https://www.naturalearthdata.com/) | Public Domain coastlines & national borders for animated historical maps | **Built-in (`tools.graphics`)**; auto-cached locally in `work/geo/`, rendered cleanly at 1080p30 with honest cartography attribution. |
| [ElevenLabs MCP](https://elevenlabs.io/) (`eleven_v4`, `eleven_music_v2_5`, `eleven_text_to_sound_v3`) | Narration, instrumental underscore & SFX | **MCP-first + `tools.audio_pipeline download-mcp`** (preferred for -50% MCP billing and `eleven_v4` tags); direct REST fallback in `tools.cinema tts`. |
| [TMDB](https://developer.themoviedb.org/reference/movie-upcoming-list) | Regional release discovery & trailer metadata | Built-in (`tools.cinema upcoming` / `videos`, requires `TMDB_READ_TOKEN`). |
| [YouTube Data API](https://developers.google.com/youtube/v3/docs/search/list) | Metadata search | Built-in (`tools.cinema youtube`, requires `YOUTUBE_API_KEY`). |
| [Netflix Media Center](https://media.netflix.com/en/), [Sony Press](https://www.sonypictures.com/corp/presscontact.html), [Disney Press](https://press.disney.co.uk/), [Kino Świat](https://pr.kinoswiat.pl/), [UIP Poland](https://uip.com.pl/) | Official EPK, b-roll, interviews, stills | Manual press access candidates; verify editorial terms per asset. |
| [Library of Congress](https://www.loc.gov/film-and-videos/), [IWM](https://www.iwm.org.uk/), [NARA](https://catalog.archives.gov/), [Rijksmuseum](https://www.rijksmuseum.nl/) | High-resolution PD historical photography & paintings | Often mirrored on Wikimedia Commons with structured `imageinfo` metadata. |
| [YouTube Monetization](https://support.google.com/youtube/answer/1311392) & [Copyright](https://support.google.com/youtube/topic/2676339) | Platform compliance | Keep original commentary/documentary structure, 0 repeated clips, and complete CC-BY credits. |

## Field-tested acquisition & Windows notes
- **Windows `yt-dlp`:** Always pass `--js-runtimes node` (`deno` can fail parsing UTF-8 Windows profile paths). `tools.common.ytdlp_base_cmd()` handles this automatically.
- **Wikimedia Commons HTTP 429:** Never fire rapid concurrent requests without a descriptive `User-Agent`; `tools.acquire fetch-commons` spaces downloads by `1.5s` and retries HTTP 429 with exponential backoff.
- **Visual vetting before editing:** Always inspect raw acquisitions via `tools.acquire sheet` before selecting timecodes. Real-world CC-BY aerial reels frequently hide unexpected modern frames (airliner wingtips, tourist camps, military wrecks, corner channel badges) between clean shots.
