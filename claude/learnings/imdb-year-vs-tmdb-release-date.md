# IMDb's film year versus TMDB's release_date

IMDb and TMDB date a film from different events, so a catalog built on TMDB shows a different year than IMDb for any film that played festivals long before its general release.

- **IMDb's year is the earliest public showing.** That is usually a festival premiere. The year in an IMDb title page's `<title>` and `og:title` (`Film (2024) - IMDb`) follows this rule.
- **TMDB's `release_date` is the primary general release.** A festival film later picked up by a streamer is dated by the streaming launch, often a year after the premiere.
- **TMDB's `release_dates` sub-resource holds every dated showing.** It is keyed by country, and each entry carries a `type`: 1 premiere, 2 limited theatrical, 3 theatrical, 4 digital, 5 physical, 6 TV. It can be requested in the same call as the detail with `append_to_response=release_dates`. The earliest date across all entries and types reproduced IMDb's year for every film checked: 7 films that differed and 105 that did not, measured 2026-12-15.
- **OMDb's `Year` field cannot stand in for IMDb's year.** For two films whose IMDb page showed 2024, OMDb returned 2025. Its `Released` field is the commercial release.
- **The JSON-LD on an IMDb title page gives the commercial release.** Its `datePublished` is that date, not the year in the title, so read the year from the title.
- **imdb.com returns nothing to a plain `curl`, even with a browser User-Agent.** A scraping service fetched the same pages fine.

Keep the two dates apart in storage. The premiere date is right for display, but "can this film be obtained yet" needs the general release date. A film dated by its premiere would otherwise show up as available a year before anyone can watch it.
