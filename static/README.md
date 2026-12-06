# Static assets

The `static/` tree contains:

- `css/tokens/`: shared color, spacing, typography, layout, border, shadow, transition and responsive variables.
- `css/base/`: document reset, layout, forms, links, media and accessibility rules.
- `css/components/`: reusable visual components.
- `css/pages/`: feature page styles.
- `css/admin/`: Django admin customization.
- `js/pages/`: page-level interactions such as dashboards, event description editing/lightbox and homepage themes.
- `js/registration/`: registration camera, photo processing/framing, liveness and signature interactions.
- `images/`, `data/`: branding and static reference data.

Templates include assets through Django static URLs. Production uses WhiteNoise compressed manifest storage; missing assets can fail collection/build, so use valid paths and run deployment checks when changing bundles. Keep user uploads in configured media storage, never in this static source directory.
