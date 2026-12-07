# Conditional scenario routing

Load only references whose condition is present:

- Schengen border/transit: [scenario-schengen.md](scenario-schengen.md)
- Rental/private driving: [scenario-self-drive.md](scenario-self-drive.md)
- Island or ferry dependency: [scenario-island-ferry.md](scenario-island-ferry.md)
- Material altitude exposure: [scenario-high-altitude.md](scenario-high-altitude.md)
- Heat season or active alert: [scenario-extreme-heat.md](scenario-extreme-heat.md)
- Rail-pass comparison: [scenario-rail-pass.md](scenario-rail-pass.md)
- Declared access need: [scenario-accessibility.md](scenario-accessibility.md)
- Self-transfer/separate tickets: [scenario-separate-tickets.md](scenario-separate-tickets.md)
- Minors or explicit family constraints: [scenario-family.md](scenario-family.md)
- Dining as a trip objective, dietary constraint, or reservation dependency: [scenario-dining.md](scenario-dining.md)
- International connectivity, remote work, or offline-critical travel: [scenario-connectivity.md](scenario-connectivity.md)
- Explicit points, miles, status, or award request: [scenario-loyalty.md](scenario-loyalty.md)
- Explicit environmental/community-impact preference: [scenario-sustainable-travel.md](scenario-sustainable-travel.md)
- Mainland China/Hong Kong connection: [region-china.md](region-china.md)
- London: [region-london.md](region-london.md)
- Portugal: [region-portugal.md](region-portugal.md)
- Optional api-anything source turned on for the run (flight, lodging, and local-discovery research only): [source-api-anything.md](source-api-anything.md)

Record triggered scenario IDs in the run manifest and send each reference only to specialists that own an affected claim. Do not infer sensitive constraints or load unrelated scenario or regional files.
