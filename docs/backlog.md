# Backlog

## Iteration +2
- Performance: What about batching all items and processing
  the batches in parallel? The optimal number of batches can
  be derived from the number of available processor cores
  based on how other similar applications are doing it. I am
  sure there is a sensible default formula to optimize those
  kinds of workloads.

## Iteration +3
- Ingest: What about folders? microgallery can already ingest
  from all sorts of archives, but can it also ingest from
  folders? Of course, folders can include both images or
  other archives.
- UI navigation: Rather a feature for `gallery-maker`, it would be
  sweet to be able to operate using the keyboard only.
  Let's use all four arrow keys for that purpose:
  Arrow down will open the zoom modal, with
  the leftmost top picture in the current viewport. Arrow up will
  close the zoom modal again. When inside the modal, the arrow left
  and right keys can be used to advance through the gallery pictures
  in a forward or reverse direction.
- UI reporting: Also a feature for `gallery-maker`, it would be nice
  to be able to display that collected metadata inside an
  information box fly out on the HTML output index page.
  `gallery-maker` should provide a generic inlet for arbitrary
  HTML content. Display-wise, the top right corner could host
  an "info" button/element, that would be the hover target for
  the fly out panel that displays the report content.
- UI reporting: microgallery would use the last new feature of
  `gallery-maker` to populate the report HTML with a nicely
  formatted message generated from statistics report metadata.
  An ASCII variant of such a summary exists already, emitted
  on `microgallery ingest`, added with GH-19 the other day.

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


[35mm.photo]: https://github.com/theanam/35mm.photo
[list of other software]: https://github.com/photoview/photoview#why-yet-another-self-hosted-photo-gallery
[responder]: https://pypi.org/project/responder/
