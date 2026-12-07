# Optional source: api-anything

[api-anything](https://www.npmjs.com/package/api-anything) is an MCP server that calls a website's own data requests (Google Flights fares, Booking.com rates, Google Maps places) without a browser in most cases. The travel skills can use it as an extra discovery source. It is **off by default**: nothing in this repository starts it, and the skills ignore its tools unless a run turns it on.

## What it adds

| Skill | Site | What comes back | Limits |
|---|---|---|---|
| `flight-search` | Google Flights (`priceCalendar`, `search`, `top`) | Cheapest one-way fare per day, then flights with airline, times, stops and price | One-way, 1 adult, economy, USD only; no baggage or fare rules |
| `accommodation-research` | Booking.com (`searchHotels`, `getRooms`) | Stay totals, then rates per room with taxes excluded and cancellation terms | USD; first page only, sponsored stays mixed in; first call can take about 20 s |
| `accommodation-research` | Airbnb (`search`, `getListing`) | First page of stays with USD total labels, then listing details | Not a booking quote; no availability calendar or itemized fees |
| `accommodation-research` | Trip.com (`listHotels`) | Hotel names and ratings for a city slug | No prices and no dates |
| `local-discovery` | Google Maps (`searchPlaces`) | Places with ratings and coordinates | Not used in mainland China |

Every value is labeled `observé le <date> via api-anything, à vérifier sur le site officiel` in its source currency, so it never counts as verified. The agent rules (when to call, call order, rate limits, labels) are in [`.agents/shared/source-api-anything.md`](../.agents/shared/source-api-anything.md).

## Turning it on

1. Add the server, pinned and local-only. Either copy [`examples/mcp/api-anything.mcp.json`](../examples/mcp/api-anything.mcp.json) into your project's `.mcp.json`, or run:

   ```powershell
   claude mcp add api-anything --env API_ANYTHING_LOCAL_ONLY=1 -- npx -y api-anything@0.6.1 mcp --no-learn
   ```

   - `api-anything@0.6.1` pins the version, so a new release cannot change the operations under you.
   - `API_ANYTHING_LOCAL_ONLY=1` sends nothing to api-anything's shared catalog: no search, pull, reports or sharing.
   - Writes stay off (no `--allow-writes`), and `--no-learn` hides the tool that learns new sites.
2. Ask for it in the brief, for example "utilise la source api-anything pour ce voyage". Without that sentence the skills do not call it, even when the server is connected.
3. From the European Union, Google Flights first answers with a cookie-consent page (`wall: consent`). Run the `login` tool with `{"site": "google-flights", "mode": "window"}` once, make the choice in the window yourself, and close it. api-anything keeps only that consent cookie for later calls; no Google account is involved. The agent never makes this choice for you.

## Rate limits

Sites answer too many calls with `rate` (Google's "unusual traffic" page) and a `retryAfterMs`. The skills make one attempt per call, wait once when the delay is under a minute, and otherwise move to the next source. They reuse answers younger than six hours with `maxAgeMs`, and a standard plan stays near ten calls.

## Terms of use

Each site's terms of use apply to the data it returns. Use the source for your own trip planning at low volume. Do not republish, resell or bulk-collect listings. Check and book on the official site: an observed price is not a quote.

## Measured effect

The with/without comparison on the same briefs is in [`evals/RESULTS.md`](../evals/RESULTS.md) (section "With the optional api-anything source").
