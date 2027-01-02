# Backlog

## Iteration +3

Make all changes to `gallery-maker` in form of local HTML patches
that augment the final HTML file using BeatifulSoup4 at the
end of `build_gallery`, possibly by calling out to
a dedicated helper function `patch_gallery()` that bundles
all individual patches. Do not submit PRs to the upstream
project yet. Please keep patches for individual features
separate.

- UI extras: Another hamburger menu item "About" could
  inform about the microgallery project and link to its resources
  on GitHub or Read the Docs.

## Iteration +4
- Service: When aiming at Privacy++, make sure nothing gets
  cached on downstream HTTP intermediaries nor user devices.
  Give advice on the documentation about how to configure popular
  web servers like Apache, Nginx, or Caddy to emit corresponding
  headers for cache control on both HTTP intermediaries and the
  browser's cache.
- Enable ingest operations not only from the local filesystem,
  but also from remote ones. Using `fsspec` or a convenience
  wrapper around it is probably the right option.
- Output targets could also be archive formats, optionally
  stored on remote filesystems.
- Other folks might not enjoy WebP, but prefer traditional JPEG
  or other output formats. Let's account for that as well?
- Service: Ephemeral vs. permanent storage concepts and slots,
  and about how to transition between them.
- Encryption: What about encryption-at-rest?
- Naming things: Daumenkino, Image Vault
- `microgallery edit` could come after `microgallery ingest`,
  and loop in [35mm.photo] served through [responder].
- Add documentation using Sphinx/MyST and Read the Docs.


[35mm.photo]: https://github.com/theanam/35mm.photo
[list of other software]: https://github.com/photoview/photoview#why-yet-another-self-hosted-photo-gallery
[responder]: https://pypi.org/project/responder/
