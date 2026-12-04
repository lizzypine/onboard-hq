# Green checkmark favicon

Give Onboard HQ a recognizable browser tab icon using the requested green
checkmark. The implementation uses a transparent, scalable 32-by-32 SVG with a
rounded `#16a34a` checkmark and a standard SVG favicon link in the page head.
The existing static-file mount serves the asset at `/static/favicon.svg`.

## Approaches

A code-native SVG keeps this simple shape crisp at browser tab sizes and needs
no image-generation tooling or build step. A raster icon would require separate
size variants; an inline data URL would make the page markup harder to inspect.
Use the SVG as the implementation choice for this small visual change.

## Scope and verification

Only the tab icon and its page-head link change. Application behavior, APIs,
stored records, schema, and the original project proposal stay unchanged.
Verify that the rendered page advertises the favicon and that its HTTP URL
returns valid green SVG, then run the existing lint, type, and full test checks.
