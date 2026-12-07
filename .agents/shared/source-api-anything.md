# Optional source: api-anything

[api-anything](https://www.npmjs.com/package/api-anything) is an MCP server that calls a website's own data requests. In this pack it is an **optional, read-only discovery source, off by default**. Setup and measured effect: `docs/api-anything.md`.

## When to use it

- Use it only when the user or the project turned it on for this run (the brief, the run prompt, or the project instructions say so). Tools named `mcp__api-anything__*` being present is not enough: when the source is not turned on, do not call them.
- Read operations only (`list_operations`, `call_operation`, `call_batch`, `get_result`, `get_job`). Never call a write, never `learn_site`, never sign in or answer a consent page for the user. When a call answers `auth` or `wall: consent`, the site is `unavailable` for this run; tell the user what the call's `next` asks of them, and move on.
- It supplements, never replaces, the routing in `planning-depth.md`: a first-party connector that covers the need comes first, and every retained value is still confirmed on the operator's or property's own page before `prêt à réserver`.

## Which operations, in which skill

| Skill | Site and operations, in call order | Limits to state |
|---|---|---|
| `flight-search` | `google-flights`: `priceCalendar` once per airport pair (IATA airports, not metro codes; up to about 3 months), then `search` and `top` on the cheapest dates only | One-way, 1 adult, economy, prices in USD; a round trip is two one-way searches, not a round-trip fare. No baggage or fare-rule data |
| `accommodation-research` | `booking`: `searchHotels`, then `getRooms` for retained properties only. `airbnb`: `search`, then `getListing` for retained listings. `trip`: `listHotels` for coverage where Booking is thin (China, much of Asia) | Booking prices are USD stay totals before some taxes (`getRooms` gives `taxes` and cancellation); its first page mixes sponsored stays. Airbnb prices are USD total labels, not quotes; first page only. Trip `listHotels` needs a city slug and returns names and ratings **without prices or dates** |
| `local-discovery` | `google-maps`: `searchPlaces` for food and photo candidates near the route | **Not in mainland China** (Google services are blocked there and listings are stale): use local sources instead. Ratings and hours are discovery, not verification |

Shape every call to what the plan needs (`view.fields`, `view.maxChars` around 2000) so results do not flood the context.

## Labels and currency

A value read through api-anything is `observed`, never `verified`. Write it in the plan with its source currency and date:

`423 USD (observé le JJ/MM/AAAA via api-anything, à vérifier sur le site officiel)`

When the budget is in another currency, keep the source amount beside the converted one with the dated rate (`planning-depth.md`, Arithmetic). The source line names the site: `[Google Flights via api-anything](https://www.google.com/travel/flights) : tarifs aller simple CDG–JFK (consulté le JJ/MM/AAAA)`.

## Rate limits and failures

- One attempt per call. On `rate`, wait `retryAfterMs` once if it is under a minute, otherwise move to the next source; on `blocked`, `auth`, `consent` or `error`, follow `next` at most once only when it needs no human, else mark the source `unavailable` with its reason.
- No retry loops, no cookie refreshes, no bypass of bot protection.
- Reuse recent answers: pass `maxAgeMs` (up to 6 hours for fares and rates within one planning session) before sending the same query again, and shortlist with `priceCalendar` before calling `search`.
- Keep the total small: in `standard` mode about 10 calls per trip is enough (one calendar and two searches per flight direction, one hotel search and two room checks per base, one place search per base).

## Terms of use

Each site's terms of use apply to its data. Use the source for one traveller's own planning, at low volume, and never to republish, resell, or bulk-collect listings. The plan sends the user to the official site to check and book.
