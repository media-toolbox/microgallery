# Prior art: photo galleries and static gallery tools

This survey compares existing photo-library servers, static gallery generators,
and desktop catalog tools with microgallery. It focuses on where microgallery
fits and which patterns are worth borrowing without turning it into a
full-blown library service.

## Scope and method

The starting point is the Photoview README section
["Why yet another self-hosted photo gallery"][photoview-why], which names
Piwigo, LibrePhotos, PhotoPrism, and Lychee as prior art. The wider comparison
adds Immich, HomeGallery, gallery-maker, thumbsup, Sigal, gosgal, digiKam, and
the FOSS photo-library comparison maintained by the community.

Sources were reviewed in January 2027. Features and license details change, so
verify current documentation before making a decision.

## Short answer

The market splits into three groups:

1. **Self-hosted library servers** such as Photoview, Piwigo, LibrePhotos,
   PhotoPrism, Lychee, Immich, and HomeGallery. They ingest or scan a library,
   store a database/cache, run a web service, and provide browsing, accounts,
   albums, sharing, and often search or machine-learning features.
2. **Static gallery generators** such as gallery-maker, thumbsup, Sigal,
   gosgal, Obscura, and small Unix-style tools. They turn a folder of media
   into HTML and resized image files that can be hosted on any static file
   server or opened locally.
3. **Desktop catalog and archive tools** such as digiKam and PhotoStructure.
   They organise and deduplicate libraries on a workstation or NAS and are
   primarily used for local cataloguing rather than publishing a portable
   website.

microgallery sits between the first and second groups. It brings camera
archives into a WebP folder and produces a self-contained static gallery for
`gallery-maker`. It deliberately avoids a server, database, user accounts, and
machine learning.

## Self-hosted photo-library servers

| Tool | Stack and deployment | Main strengths | Tradeoffs and relevance |
| --- | --- | --- | --- |
| [Photoview] | Go backend, web UI, PostgreSQL, Docker | Directory-oriented read-only viewer; filesystem folders map to albums; RAW and EXIF support; users and public-link sharing; face recognition; thumbnails; video optimisation | Closest self-hosted reference for RAW photography and directory-first browsing, but it still requires a database, service process, and scanner daemon |
| [Piwigo] | PHP, MySQL/MariaDB, web server; self-hosted or Piwigo Cloud | Mature album manager; granular permissions; large plugin/theme ecosystem; handles large libraries; ImageMagick or GD for image processing | Strong for shared galleries and organisations; more traditional CMS-like deployment than a portable static output |
| [LibrePhotos] | Python/Django backend, React/TypeScript frontend, PostgreSQL, Docker container set | Open-source self-hosted library; face recognition, auto-tagging, map/timeline views, event grouping, Nextcloud integration | ML indexing is memory-intensive and slower on large libraries; useful reference for organisation and discovery, not for minimal static publishing |
| [PhotoPrism] | Go, MariaDB, Docker; PWA and hosted options | AI-powered labels, face recognition, map/place browsing, strong search filters, RAW and video support, WebDAV, Live Photos, XMP/EXIF import | Feature-rich reference implementation; heavier operations, preview storage, and membership/edition distinctions than microgallery needs |
| [Lychee] | PHP, MySQL/MariaDB or SQLite, Docker/web space | Polished album and grid UI; upload, manage, and share photos; lightweight self-hosted install; free core plus Supporter Edition | Good model for presentation and simple administration, but still a stateful web application with accounts and a database |
| [Immich] | TypeScript, PostgreSQL with vector extensions, Valkey, machine-learning service, Docker | Mobile apps with automatic backup; timeline; shared albums; maps; CLIP-style natural-language search; facial recognition; external library support | The most complete Google Photos-style replacement; resource-heavy and fast-moving, and intentionally far beyond a static gallery generator |
| [HomeGallery] | JavaScript/Node-based self-hosted web gallery | Local/NAS media sources, mobile-friendly browsing, tagging, AI-powered image and face discovery | Relevant for local archive discovery and tagging; its server/index model differs from microgallery's archive-to-static-output workflow |

### What Photoview and its list of peers optimise for

Photoview's own motivation is a clear summary of the library-server problem:

- Scan media already stored on the filesystem and map directories to albums.
- Decode RAW files and extract EXIF metadata for photographers.
- Support multiple users and public sharing of albums or individual media.
- Keep browsing fast with generated thumbnails and lazy loading.
- Offer video handling, face recognition, authentication, and secure media
  delivery.

The projects it lists solve parts of that problem in different ways:
Piwigo and Lychee focus on album publishing and sharing; LibrePhotos and
PhotoPrism add automatic organisation and ML; Immich adds a phone-first backup
workflow. None of them is a small, single-output, archive-to-gallery pipeline.

## Static gallery generators

| Tool | Model | Notable features | Relevance to microgallery |
| --- | --- | --- | --- |
| [gallery-maker] | Python library that builds an HTML gallery from an image folder | Static `index.html`, responsive grid, lightbox/zoom, titles, footer customisation; upstream microgallery uses a WebP-supporting fork | Direct dependency and presentation backend; microgallery supplies the WebP folder and derived titles |
| [thumbsup] | Node/npm or Docker CLI | Static HTML galleries with themes, thumbnails, image resizing, video re-encoding via ffmpeg, incremental rebuilds, mobile-friendly output | Closest full-featured static-generator peer; demonstrates themes, media coverage, and build caching |
| [Sigal] | Python CLI/static generator | Simple HTML galleries with themes and photo/video support | Same static-output philosophy with a broader theme/media focus; good reference for configuration and template separation |
| [gosgal] | Go static HTML generator using libvips/vipsthumbnail | Album page per folder, timeline, WebP thumbnails, PhotoSwipe lightbox, linked originals, metadata cache, EXIF/date fallback chain | Very close in spirit: fast native thumbnailing, incremental cache, and static output; unlike microgallery it expects a folder rather than camera archive ingestion |
| [Obscura] | Static site generator aimed at photographers using Node/sharp | Responsive WebP variants and `srcset`, EXIF extraction, sidecar metadata, PhotoSwipe lightbox, incremental build cache, watermark option | Useful reference for responsive image variants, metadata sidecars, and a focused photographer workflow |
| [static-gallery-comparison] | Survey of smaller FOSS generators such as cataract, fgallery, lazygal, and llgal | Output-directory handling, scaling, EXIF, subdirectory behaviour, configuration styles | Shows the long tail of simple static generators and the value of predictable CLI/config behaviour |

Static generators already share microgallery's deployment model: plain files,
no server state, and easy archival or CDN hosting. Their recurring features
worth borrowing are incremental rebuilds, responsive image variants, metadata
handling, theme separation, and clear output naming.

## Desktop catalog and adjacent tools

- **[digiKam]** is a cross-platform desktop photo manager with RAW support,
  tagging, metadata editing, duplicate detection, and catalog databases. It is
  a strong local archive tool, but it is not a web publishing pipeline.
- **[PhotoStructure]** is a closed-source/commercial local photo organiser with
  automatic ingestion, deduplication, and library organisation. It shows the
  value of a reliable "drop files in and let the tool organise them" workflow,
  while remaining outside microgallery's open-source static-output scope.
- **[FOSS Photo Libraries]** maintains a community feature comparison across
  Immich, PhotoPrism, LibrePhotos, Photoview, Lychee, Piwigo, PiGallery2,
  Photofield, Photonix, Damselfly, and others. It is a useful cross-check when
  evaluating individual features.

## Where microgallery differs

microgallery currently makes several deliberate choices that separate it from
both groups:

- **Archive-first ingestion.** Camera downloads often arrive as ZIP, tar, or
  compressed archives. microgallery extracts supported images recursively,
  including nested archives, before conversion.
- **Transformation-focused output.** The ingest command normalises orientation,
  resizes proportionally, and converts to WebP with configurable lossy or
  lossless encoding. The result is a compact folder that can be archived,
  copied, or served as plain files.
- **No runtime service.** There is no database, user database, scanner daemon,
  authentication layer, or gallery API at runtime. The gallery is an HTML file
  plus WebP assets.
- **Reproducible project workflow.** `mgproject.toml`, `microgallery process`,
  dry runs, and progress reporting support repeatable local batch jobs.
- **Small dependency surface.** The tool builds on Pillow, ImageMagick/rawpy
  where available, `gallery-maker`, and Click rather than maintaining a
  full-stack server.

The tradeoff is explicit: microgallery does not provide multi-user access
control, upload from phones, sharing links, face recognition, semantic search,
or a live album database. Those are features of the library-server group, not
holes in the static-gallery workflow.

## Lessons worth adopting

1. **Keep one static output contract.** Like thumbsup, Sigal, and gosgal, keep
   the generated gallery self-contained and hostable from any static server.
2. **Make indexing/ingestion incremental and observable.** Photoview and
   PhotoPrism show the value of generated previews and library scans; for
   microgallery this maps to statistics, progress, dry-run planning, and
   avoiding unnecessary re-conversion.
3. **Treat metadata as first-class.** RAW/EXIF support is central to Photoview,
   PhotoPrism, digiKam, and Obscura. microgallery already detects timestamps;
   future metadata sidecars and humanised reporting are natural extensions.
4. **Learn from native thumbnail pipelines.** gosgal uses libvips, Obscura uses
   sharp, and Piwigo recommends ImageMagick. microgallery's single-step
   ImageMagick resize-and-encode path follows the same principle: let the image
   backend perform decode, transform, and encode together when it can.
5. **Do not chase feature parity by default.** Adding accounts, ML, mobile
   sync, or a database would change microgallery's deployment and maintenance
   model. Optional integrations should preserve the static, portable core.

## Possible directions informed by prior art

- **Incremental planning and caching:** reuse an archive/member fingerprint or
  metadata cache so repeat runs only touch new or changed inputs, similar to
  gosgal, thumbsup, and Obscura.
- **Responsive output variants:** emit multiple WebP sizes and `srcset` markup,
  following Obscura's approach, while keeping the default single-size flow.
- **Metadata sidecars and reports:** capture ingest statistics and EXIF-derived
  dates/titles in a portable file for `microgallery index` to display.
- **Remote and archive output backends:** support remote input/output through
  an fsspec-like abstraction while retaining the local static contract.
- **Hosting guidance:** document cache headers and static-host configuration
  for private galleries, which the library servers handle through their own
  application layer.

## References

- [Photoview README][photoview]
- [Photoview: Why yet another self-hosted photo gallery][photoview-why]
- [Piwigo][piwigo]
- [LibrePhotos][librephotos]
- [PhotoPrism][photoprism]
- [Lychee][lychee]
- [Immich][immich]
- [HomeGallery][homegallery]
- [FOSS Photo Libraries comparison][foss-photo-libraries]
- [gallery-maker][gallery-maker]
- [thumbsup][thumbsup]
- [Sigal][sigal]
- [gosgal][gosgal]
- [Obscura][obscura]
- [Static image gallery generator comparison][static-gallery-comparison]
- [digiKam][digikam]
- [PhotoStructure][photostructure]
- [Ars Technica: self-hosted photo-management alternatives][ars-technica]

[photoview]: https://github.com/photoview/photoview
[photoview-why]: https://github.com/photoview/photoview#why-yet-another-self-hosted-photo-gallery
[piwigo]: https://github.com/Piwigo/Piwigo
[librephotos]: https://github.com/LibrePhotos/librephotos
[photoprism]: https://github.com/photoprism/photoprism
[lychee]: https://github.com/LycheeOrg/Lychee
[immich]: https://github.com/immich-app/immich
[homegallery]: https://github.com/xemle/home-gallery
[foss-photo-libraries]: https://github.com/meichthys/foss_photo_libraries
[gallery-maker]: https://github.com/vedranaa/gallery_maker
[thumbsup]: https://github.com/thumbsup/thumbsup
[sigal]: https://github.com/saimn/sigal
[gosgal]: https://github.com/rp-/gosgal
[obscura]: https://github.com/macintux/obscura
[static-gallery-comparison]: https://www.nico.schottelius.org/docs/static-image-gallery-generator-comparison/
[digikam]: https://www.digikam.org/
[photostructure]: https://photostructure.com/
[ars-technica]: https://arstechnica.com/gadgets/2021/06/the-big-alternatives-to-google-photos-showdown/
