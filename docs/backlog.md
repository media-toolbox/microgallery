# Backlog

## Iteration +1
- Configuration: All parameters provided to `microgallery ingest`
  and `microgallery index` should be made available through a
  `mgproject.toml` file. Please use OO paradigms to make the
  improvement concise and modular. `microgallery init` can create
  a blueprint in the working directory if no file exists already.
  `microgallery process` will bundle both `ingest` and `index`
  operations into a single one, completely operating on parameters
  read from the `mgproject.toml` file
- Not all source archives are Zip archives. Let's make it
  possible to recursively extract items from more popular archive
  formats. Let's also consider to make it possible to process
  them in a nested fashion, so that items within tarballs
  stored in zip archives or vice versa will not be missed.

## Iteration +2
- Progress: Add `tqdm` to display a progress bar on `microgallery ingest`
  operations that does not interfere with its log output.
  To enable this, the process will need to sweep all input
  sources before actually processing them, in order to count the
  maximum number of items to process. This will also make up a
  nice `--dry-run` feature along the way, which will just emulate
  processing without doing anything.
- Performance: Currently, processing 30 MB .cr3 files with
  resizing and format conversion is just too slow in Python,
  especially when processing large input archives like 20 GB
  in total size from 9 Zip archives, or more. When thinking
  about both the resize and the conversion operations as nodes
  on a graph, is there a backend available that could do both
  in a single step? If ImageMagick is already capable of doing
  that, why not restructure the code so resize+convert are no
  longer considered separately, but better uniformly.

## Iteration +3
- Statistics collection & reporting: When running `microgallery
  ingest`, data can be captured about what's inside. Let's
  collect statistics information in `mgingest.toml` by recording
  metadata about subsequent ingest operations one by one.
  Each ingest operation should produce an item that includes
  metadata about total input size, processed number of input
  archives or folders, number of input items, and the output
  total size, and number of items.
- Rather a feature for `gallery-maker`, it would be sweet to be
  able to operate using the keyboard only. Let's use all four arrow
  keys for that purpose: Arrow down will open the zoom modal, with
  the leftmost top picture in the current viewport. Arrow up will
  close the zoom modal again. When inside the modal, the arrow left
  and right keys can be used to advance through the gallery pictures
  in a forward or reverse direction.
- Reporting, also a feature for `gallery-maker`: It would be nice
  to be able to display that collected metadata inside an
  information box flyout on the HTML output index page.
  The `mgingest.toml` file is used to carry that information
  forward to `microgallery index`. It should use it
  to interpolate it into humanized messages like this:
  > Processed 19.2 GB in 9 archive(s): 598 images converted, 0 skipped, 0 failed.
  > The result is 33 MiB in 613 WebP files with an average file size of ~55.1 KiB.
  > The shrinking parameters were `--resize 1024x --lossy --quality 70 --compression 6`.
  > Enjoy.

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
- Other folks might not enjoy WebP, but prefer traditional JPEG
  or other output formats. Let's account for that as well?
- Service: Ephemeral vs. permanent storage concepts and slots,
  and about how to transition between them.
- Encryption: What about encryption-at-rest?
- Naming things: Daumenkino, Image Vault
