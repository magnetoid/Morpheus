# Montenegro Experience brand images

The owner's approved artwork (2026-11-26):

- `montenegro-experience-logo-transparent-v2.png`: the logo, emblem and wordmark, on a transparent background (1146×317).
- `montenegro-experience-icon-v2.png`: the emblem alone, square (512×512). The store's symbol.
- `montenegro-experience-favicon-v2.ico`: the browser tab icon.

They are not drawn by this theme's templates. `theme.py` names them in `brand_images`, and
the store's settings take each one once, after a deploy (`core.brand.adopt_theme_images`).
From then on they are the store's own data: every theme surface, the emails, the invoices
and the installed app read them from Settings → General, where the merchant can replace or
remove them. An image the merchant removed is not put back by a later deploy.

Until v0.202.0 the logo was written into this theme's templates and into the live store by
hand; the next deploy put the typed monogram back. The first, opaque draft and the WebP copy
that were set on the live store then are named in `brand_replaces`, so the store ends up with
the transparent PNG whichever of them it holds.

Do not set other stores to these images.
