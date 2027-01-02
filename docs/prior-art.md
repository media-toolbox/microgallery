# Prior art: photo galleries and static gallery tools

This survey compares existing photo-library servers, static gallery generators,
media-publishing tools, and desktop catalog tools with microgallery. It focuses
on where microgallery fits and which patterns are worth borrowing without
turning it into a full-blown library service.

## Scope and method

The starting point is the Photoview README section
["Why yet another self-hosted photo gallery"][photoview-why], which names
Piwigo, LibrePhotos, PhotoPrism, and Lychee as prior art. The wider comparison
adds Immich, HomeGallery, Nextcloud Photos and Memories, Photonix, PiGallery2,
Ente Photos, Chevereto, Pixelfed, Koken, FileRun, `gallery-maker`, thumbsup,
Sigal, gosgal, Obscura, the smaller generators surveyed in the static image
gallery generator comparison (cataract, fgallery, gthumb, igal2, lazygal, llgal,
and swiggle), digiKam, PhotoStructure, and the FOSS photo-library comparison
maintained by the community.

It also incorporates the main contenders and honorable mentions from the
Ars Technica self-hosted photo-management comparison: Nextcloud Photos,
Photonix, PhotoStructure, Chevereto, Lychee, PhotoPrism, Piwigo, PiGallery2,
Pixelfed, Photoview, thumbsup, Koken, and FileRun. Mobile-app availability was
checked against current project documentation, store listings, and community
comparisons.

Sources were reviewed in January 2027. Features, licensing, store listings, and
project maintenance status change, so verify current documentation before
making a decision.

## Short answer

The market splits into four groups:

1. **Self-hosted library and backup servers** such as Photoview, Piwigo,
   LibrePhotos, PhotoPrism, Lychee, Immich, HomeGallery, Nextcloud Photos,
   Nextcloud Memories, Photonix, PiGallery2, and Ente Photos. They ingest or
   scan a library, store a database/cache, run a web service, and provide
   browsing, accounts, albums, sharing, and often search or machine-learning
   features.
2. **Static gallery generators** such as gallery-maker, thumbsup, Sigal,
   gosgal, Obscura, and small Unix-style tools. They turn a folder of media
   into HTML and resized image files that can be hosted on any static file
   server or opened locally.
3. **Media hosting, publishing, and file-sharing tools** such as Chevereto,
   Pixelfed, Koken, and FileRun. They emphasise public galleries, feeds,
   portfolios, or file access rather than a local photo-library scanner.
4. **Desktop catalog and archive tools** such as digiKam and PhotoStructure.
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
| [Photoview] | Go backend, web UI, PostgreSQL in current docs (SQL/MySQL/SQLite support also reported), Docker | Directory-oriented read-only viewer; filesystem folders map to albums; RAW and EXIF support; users and public-link sharing; face recognition; thumbnails; video optimisation | Closest self-hosted reference for RAW photography and directory-first browsing, but it still requires a database, service process, and scanner daemon; official iOS client is withdrawn and there is no maintained store app |
| [Piwigo] | PHP, MySQL/MariaDB, web server; self-hosted or Piwigo Cloud | Mature album manager; granular permissions; large plugin/theme ecosystem; handles large libraries; ImageMagick or GD for image processing; official iOS and Android apps | Strong for shared galleries and organisations; more traditional CMS-like deployment than a portable static output |
| [LibrePhotos] | Python/Django backend, React/TypeScript frontend, PostgreSQL, Docker container set | Open-source self-hosted library; face recognition, auto-tagging, map/timeline views, event grouping, Nextcloud integration | ML indexing is memory-intensive and slower on large libraries; official mobile app is unreleased, though a third-party Android beta exists |
| [PhotoPrism] | Go, MariaDB, Docker; PWA and hosted options | AI-powered labels, face recognition, map/place browsing, strong search filters, RAW and video support, WebDAV, Live Photos, XMP/EXIF import | Feature-rich reference implementation; heavier operations, preview storage, and membership/edition distinctions than microgallery needs; no official native app |
| [Lychee] | PHP, MySQL/MariaDB or SQLite, Docker/web space | Polished album and grid UI; upload, manage, and share photos; lightweight self-hosted install; free core plus Supporter Edition | Good model for presentation and simple administration, but still a stateful web application with accounts and a database; mobile app is an early proof of concept |
| [Immich] | TypeScript, PostgreSQL with vector extensions, Valkey, machine-learning service, Docker | Official native iOS/Android apps with automatic backup; timeline; shared albums; maps; CLIP-style natural-language search; facial recognition; external library support | The most complete Google Photos-style replacement; resource-heavy and fast-moving, and intentionally far beyond a static gallery generator |
| [HomeGallery] | JavaScript/Node-based self-hosted web gallery | Local/NAS media sources, mobile-friendly PWA browsing, tagging, AI-powered image and face discovery | Relevant for local archive discovery and tagging; its server/index model differs from microgallery's archive-to-static-output workflow; no native mobile app |
| [Nextcloud Photos] | Nextcloud app (PHP/JavaScript), part of Nextcloud server; AGPL | Photo/video timeline, favourites, tagging, albums, slideshows, sharing; official Nextcloud Android/iOS apps provide mobile viewing and auto-upload | Requires a full Nextcloud deployment; strong option when files, calendars, and photos already live together |
| [Nextcloud Memories] | Nextcloud app (PHP/Vue/TypeScript), AGPL | Fast timeline, On This Day, albums and folders, map, metadata editing, archive, external sharing; Android app in early access | Requires Nextcloud; dedicated iOS support is via the web/Nextcloud app and third-party client rather than a first-party store app |
| [Photonix] | Python web application, Docker; AGPL | ML object detection, face recognition, location awareness, colour analysis, smart filtering, albums; browser access from any device | Official site still links to iOS/Android apps, but their store listings returned 404 in January 2027; treat mobile support as currently unavailable |
| [PiGallery2] | TypeScript/Node server, SQLite or MySQL, Docker/npm; MIT | Directory-first read-only gallery, rich UI, PWA installation, low-resource servers/Raspberry Pi, community extensions | PWA plus a community Android/Android TV client; no official native iOS app and no automatic mobile backup |
| [Ente Photos] | Dart/Flutter clients, self-hostable server and hosted cloud; AGPL | End-to-end encrypted photo backup/sync, native iOS/Android/desktop apps, background upload, albums, sharing, face/semantic search, self-hosting option | Privacy-first backup and cloud-oriented design rather than a local directory gallery or static-site generator; relevant when evaluating encrypted mobile-first alternatives |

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
workflow; Nextcloud Photos/Memories integrate photos into a broader private
cloud. None of them is a small, single-output, archive-to-gallery pipeline.

## Media hosting, publishing, and file-sharing tools

| Tool | Stack and deployment | Main strengths | Tradeoffs and relevance |
| --- | --- | --- | --- |
| [Chevereto] | PHP/Laravel, MySQL/MariaDB, Docker/installer; AGPL community edition and commercial editions | Multi-user image/video hosting platform, albums, permissions, custom themes, APIs, CDN integrations, responsive web/PWA experience | Built for image-sharing websites rather than scanning a photographer's archive; no official iOS/Android native app |
| [Pixelfed] | PHP/Laravel fediverse server; AGPL | Self-hosted Instagram-style photo sharing, chronological feed, stories, collections, groups, direct messages, official iOS/Android apps and third-party clients | Social publishing rather than a private archive/library manager; useful reference for a polished mobile photo-sharing experience |
| [Koken] | Closed-source PHP/MySQL photography CMS | Browser-based portfolio/album publishing with a desktop-like photo-management interface | Effectively unmaintained: last release was 0.22.24 in 2017; original developers regained assets in 2026 but announced no relaunch plans; no mobile app |
| [FileRun] | Closed-source commercial PHP/MySQL file sync and share platform | Self-hosted Google Drive alternative with image/RAW/video previews, WebDAV, multi-user sharing, PWA browser access, and compatibility with Nextcloud mobile apps | General file manager rather than a photo-library scanner; first-party mobile apps are still described as coming soon, so mobile access relies on Nextcloud/WebDAV/browser |

## Static gallery generators

| Tool | Model | Notable features | Relevance to microgallery |
| --- | --- | --- | --- |
| [gallery-maker] | Python library that builds an HTML gallery from an image folder | Static `index.html`, responsive grid, lightbox/zoom, titles, footer customisation; upstream microgallery uses a WebP-supporting fork | Direct dependency and presentation backend; microgallery supplies the WebP folder and derived titles |
| [thumbsup] | Node/npm or Docker CLI | Static HTML galleries with themes, thumbnails, image resizing, video re-encoding via ffmpeg, incremental rebuilds, mobile-friendly output | Closest full-featured static-generator peer; demonstrates themes, media coverage, and build caching |
| [Sigal] | Python CLI/static generator | Simple HTML galleries with themes, parallel processing, EXIF tags, videos, and photo/video support | Same static-output philosophy with a broader theme/media focus; good reference for configuration and template separation |
| [gosgal] | Go static HTML generator using libvips/vipsthumbnail | Album page per folder, timeline, WebP thumbnails, PhotoSwipe lightbox, linked originals, metadata cache, EXIF/date fallback chain | Very close in spirit: fast native thumbnailing, incremental cache, and static output; unlike microgallery it expects a folder rather than camera archive ingestion |
| [Obscura] | Static site generator aimed at photographers using Node/sharp | Responsive WebP variants and `srcset`, EXIF extraction, sidecar metadata, PhotoSwipe lightbox, incremental build cache, watermark option | Useful reference for responsive image variants, metadata sidecars, and a focused photographer workflow |
| [static-gallery-comparison] | Survey of smaller FOSS generators (cataract, fgallery, gthumb, igal2, lazygal, llgal, swiggle) | Output-directory handling, scaling, EXIF, subdirectory behaviour, configuration styles | Shows the long tail of simple static generators and the value of predictable CLI/config behaviour |

### Generators from the static-gallery comparison

The following tools are the individual applications enumerated by the
[static image gallery generator comparison][static-gallery-comparison]. Most
remain useful only as lightweight/legacy tools or through distribution
packaging; none offers native iOS/Android apps.

| Tool | Stack/model | Current status and notable features | Evaluation |
| --- | --- | --- | --- |
| [cataract] | Native console gallery generator; GPL-2.0 | Static HTML/XHTML galleries, XML album descriptions, EXIF/IPTC support, Atom feeds, multithreaded generation; project pages last updated around 2010 | Historically interesting for XML-driven static albums and feeds, but effectively unmaintained today |
| [fgallery] | JavaScript/browser viewer plus generator scripts; GPL-2.0 | Minimalist static galleries, thumbnails/previews, EXIF/date sorting, original-image ZIP downloads, responsive layouts, face detection for thumbnail cropping; releases from 2022, packaged in Debian | Still a capable minimalist static generator; development moved from GitHub to GitLab and is lightly maintained, with Debian keeping packaging current |
| [gthumb] | GNOME desktop image viewer/editor/organizer in Vala/C; GPL-2.0+ | The older 2.x/3.x versions included a web-album generator with scaling and EXIF; gThumb 4.0 (2026 GTK4 rewrite) removed web albums, contact sheets, and duplicate finding | No longer a static gallery generator in current releases; relevant as a desktop photo browser/editor rather than a microgallery peer |
| [igal2] | Perl CLI using ImageMagick/GraphicsMagick; GPL-2.0 | Single-command static HTML slides, EXIF support, pagination, mobile-friendly HTML added in 2.3, HTML5 video support in 3.0; version 3.2 (2024) packaged in Debian/OpenBSD | Simple and maintained, but lacks microgallery's archive ingestion, WebP-first pipeline, and modern responsive presentation |
| [lazygal] | Python CLI using Pillow/Genshi/GExiv2/ffmpeg; GPL-2.0 | Recursive subgalleries, incremental "lazy" updates, EXIF sorting/rotation, multiple generated sizes, themes, RSS feeds, ZIP downloads, video pages, per-directory configuration, Python 3.x support; active repository with 2026 commits | Closest smaller-tool peer for incremental static builds, metadata, themes, and video; worth studying for caching and configuration patterns |
| [llgal] | Perl CLI using ImageMagick/libexif; GPL-2.0 | Static slides, captions from JFIF/EXIF, video/audio support, subdirectories, configurable templates/CSS; last upstream release 0.13.19 (2017), maintained through Debian packaging | Mature legacy gallery generator with good static-output ideas, but no active feature development |
| [swiggle] | C CLI using libjpeg/libexif; BSD-style license | Fast JPEG-only static gallery generation, thumbnail caching, EXIF metadata; version 0.4 dates to the early 2000s and survives through BSD/Linux ports | Historical/minimal tool; useful as an example of fast native JPEG thumbnailing, but too limited and dated for modern multi-format workflows |

Static generators already share microgallery's deployment model: plain files,
no server state, and easy archival or CDN hosting. Their recurring features
worth borrowing are incremental rebuilds, responsive image variants, metadata
handling, theme separation, and clear output naming.

## Desktop catalog and adjacent tools

- **[digiKam]** is a cross-platform desktop photo manager with RAW support,
  tagging, metadata editing, duplicate detection, and catalog databases. It is
  a strong local archive tool, but it is not a web publishing pipeline and has
  no official mobile app.
- **[PhotoStructure]** is a closed-source/commercial local photo organiser with
  automatic ingestion, deduplication, and library organisation. It shows the
  value of a reliable "drop files in and let the tool organise them" workflow,
  while remaining outside microgallery's open-source static-output scope. It
  offers a PWA for phone/tablet browsers but no native store app.
- **[FOSS Photo Libraries]** maintains a community feature comparison across
  Immich, PhotoPrism, LibrePhotos, Photoview, Lychee, Piwigo, PiGallery2,
  Photofield, Photonix, Damselfly, HomeGallery, Nextcloud Photos/Memories,
  Chevereto, and others. It is a useful cross-check when evaluating individual
  features, including mobile-app status.

## Mobile app coverage

This table covers the applications presented above. "PWA" means a browser-based
installable web app, not a native store app. Status reflects January 2027 and
can change quickly.

| Application | iOS | Android | Notes |
| --- | --- | --- | --- |
| [Photoview] | No | No | Official iOS app is unmaintained and withdrawn from the App Store; legacy Android client repository is dormant; use mobile browser |
| [Piwigo] | Official | Official | Piwigo app for iOS and Piwigo NG for Android; browse, manage, and upload with account permissions |
| [LibrePhotos] | Not released | Third-party beta | Official mobile app in repository is not published to stores; UhuruPhotos is a third-party Android beta; web works on mobile |
| [PhotoPrism] | Third-party / PWA | Third-party / PWA | No official native app; PWA and compatible third-party apps such as PhotoSync and Gallery for PhotoPrism |
| [Lychee] | Early PoC | Early PoC | Lychee-Mobile is a proof of concept/pre-release; no public store listing yet; responsive web interface |
| [Immich] | Official | Official | Native apps with background backup, timeline, albums, and sharing |
| [HomeGallery] | PWA only | PWA only | Mobile-friendly installable PWA; no native store app |
| [Nextcloud Photos] | Official Nextcloud app | Official Nextcloud app | Nextcloud mobile apps provide viewing and auto-upload; Photos also has a web/PWA interface |
| [Nextcloud Memories] | Web / third-party client | Official early-access app | Memories Android app is available via Google Play/F-Droid; iOS uses responsive web, Nextcloud app upload, or a community native client |
| [Photonix] | Unavailable | Unavailable | Project site links to App Store/Google Play listings, but both returned 404 during this review; mobile browser works |
| [PiGallery2] | No native | Community app | Installable PWA on both platforms; community native Android/Android TV client exists; no official iOS app |
| [Ente Photos] | Official | Official | Native iOS and Android apps with background backup and end-to-end encryption |
| [Chevereto] | No | No | Responsive web/PWA experience; no official native mobile app |
| [Pixelfed] | Official | Official | Official iOS/Android apps plus third-party clients; mobile-first social photo feed |
| [Koken] | No | No | Discontinued/unmaintained; browser-only |
| [FileRun] | Via Nextcloud app | Via Nextcloud app | First-party FileRun apps described as coming soon; use compatible Nextcloud apps, WebDAV clients, or browser PWA |
| [digiKam] | No | No | Desktop-only catalog application |
| [PhotoStructure] | PWA only | PWA only | Add-to-home-screen PWA for mobile browsers; no native store app |
| Static generators | No native | No native | gallery-maker, thumbsup, Sigal, gosgal, Obscura, and similar tools produce responsive static HTML viewed in a mobile browser |
| [cataract], [fgallery], [igal2], [lazygal], [llgal], [swiggle] | No native | No native | Small static-gallery generators from the historical comparison; output is viewed in a mobile browser |
| [gthumb] | No native | No native | Desktop GNOME image browser/editor; web-album export was removed in gThumb 4.0 |
| [microgallery] | No native | No native | Produces a static responsive HTML gallery; no mobile app by design |

## Where microgallery differs

microgallery currently makes several deliberate choices that separate it from
the other groups:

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
  dry runs, progress reporting, and `mgingest.toml` statistics support
  repeatable local batch jobs.
- **Small dependency surface.** The tool builds on pyvips/libvips as its
  preferred image backend, with Pillow, ImageMagick, rawpy/sips fallbacks,
  `gallery-maker`, and Click rather than maintaining a full-stack server.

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
   PhotoPrism, digiKam, and Obscura. microgallery already detects timestamps and
   records ingest statistics; future metadata sidecars and humanised reporting
   are natural extensions.
4. **Learn from native thumbnail pipelines.** gosgal uses libvips, Obscura uses
   sharp, and Piwigo recommends ImageMagick. microgallery now prefers
   pyvips/libvips and keeps ImageMagick as a fallback, following the same
   principle: let the image backend decode, transform, and encode together when
   it can.
5. **Do not chase feature parity by default.** Adding accounts, ML, mobile
   sync, or a database would change microgallery's deployment and maintenance
   model. Optional integrations should preserve the static, portable core.

## Possible directions informed by prior art

- **Incremental planning and caching:** reuse an archive/member fingerprint or
  metadata cache so repeat runs only touch new or changed inputs, similar to
  gosgal, thumbsup, and Obscura.
- **Responsive output variants:** emit multiple WebP sizes and `srcset` markup,
  following Obscura's approach, while keeping the default single-size flow.
- **Metadata sidecars and reports:** carry ingest statistics and EXIF-derived
  dates/titles through to `microgallery index` for gallery display.
- **Remote and archive output backends:** support remote input/output through
  an fsspec-like abstraction while retaining the local static contract.
- **Hosting guidance:** document cache headers and static-host configuration
  for private galleries, which the library servers handle through their own
  application layer.

## References

- [Photoview README][photoview]
- [Photoview: Why yet another self-hosted photo gallery][photoview-why]
- [Photoview mobile app status][photoview-mobile]
- [Piwigo][piwigo]
- [Piwigo mobile apps][piwigo-mobile]
- [LibrePhotos][librephotos]
- [LibrePhotos Mobile][librephotos-mobile]
- [PhotoPrism][photoprism]
- [PhotoPrism PWA and native-app notes][photoprism-mobile]
- [Lychee][lychee]
- [Lychee-Mobile][lychee-mobile]
- [Immich][immich]
- [HomeGallery][homegallery]
- [Nextcloud Photos][nextcloud-photos]
- [Nextcloud Memories][nextcloud-memories]
- [Nextcloud Memories installation/mobile notes][memories-mobile]
- [Photonix][photonix]
- [PiGallery2][pigallery2]
- [PiGallery2 apps/PWA notes][pigallery2-mobile]
- [Ente Photos][ente]
- [Chevereto][chevereto]
- [Pixelfed][pixelfed]
- [Pixelfed apps][pixelfed-apps]
- [Koken status][koken-status]
- [FileRun][filerun]
- [FileRun mobile apps][filerun-mobile]
- [FOSS Photo Libraries comparison][foss-photo-libraries]
- [gallery-maker][gallery-maker]
- [thumbsup][thumbsup]
- [Sigal][sigal]
- [gosgal][gosgal]
- [Obscura][obscura]
- [Static image gallery generator comparison][static-gallery-comparison]
- [cataract Gallery Generator][cataract]
- [fgallery][fgallery]
- [gthumb][gthumb]
- [igal2][igal2]
- [lazygal][lazygal]
- [llgal][llgal]
- [swiggle][swiggle]
- [digiKam][digikam]
- [PhotoStructure][photostructure]
- [PhotoStructure home-screen/PWA notes][photostructure-mobile]
- [Ars Technica: self-hosted photo-management alternatives][ars-technica]

[photoview]: https://github.com/photoview/photoview
[photoview-why]: https://github.com/photoview/photoview#why-yet-another-self-hosted-photo-gallery
[photoview-mobile]: https://photoview.github.io/
[piwigo]: https://github.com/Piwigo/Piwigo
[piwigo-mobile]: https://piwigo.org/mobile-applications
[librephotos]: https://github.com/LibrePhotos/librephotos
[librephotos-mobile]: https://docs.librephotos.com/docs/user-guide/mobile/librephotos-mobile/
[photoprism]: https://github.com/photoprism/photoprism
[photoprism-mobile]: https://docs.photoprism.app/user-guide/pwa/
[lychee]: https://github.com/LycheeOrg/Lychee
[lychee-mobile]: https://github.com/LycheeOrg/Lychee-Mobile
[immich]: https://github.com/immich-app/immich
[homegallery]: https://github.com/xemle/home-gallery
[nextcloud-photos]: https://github.com/nextcloud/photos
[nextcloud-memories]: https://memories.gallery/
[memories-mobile]: https://memories.gallery/install
[photonix]: https://photonix.org/
[pigallery2]: https://github.com/bpatrik/pigallery2
[pigallery2-mobile]: https://bpatrik.github.io/pigallery2/third-party
[ente]: https://github.com/ente-io/ente
[chevereto]: https://github.com/chevereto/chevereto
[pixelfed]: https://github.com/pixelfed/pixelfed
[pixelfed-apps]: https://pixelfed.org/apps
[koken-status]: https://www.koken.me/
[filerun]: https://filerun.com/
[filerun-mobile]: https://docs.filerun.com/mobile_apps
[foss-photo-libraries]: https://github.com/meichthys/foss_photo_libraries
[gallery-maker]: https://github.com/vedranaa/gallery_maker
[thumbsup]: https://github.com/thumbsup/thumbsup
[sigal]: https://github.com/saimn/sigal
[gosgal]: https://github.com/rp-/gosgal
[obscura]: https://github.com/macintux/obscura
[static-gallery-comparison]: https://www.nico.schottelius.org/docs/static-image-gallery-generator-comparison/
[cataract]: https://cgg.bzatek.net/
[fgallery]: https://gitlab.com/wavexx/fgallery
[gthumb]: https://gitlab.gnome.org/GNOME/gthumb/
[igal2]: https://github.com/solbu/igal2
[lazygal]: https://github.com/niol/lazygal
[llgal]: https://github.com/bgoglin/llgal
[swiggle]: https://github.com/nyan-/swiggle
[digikam]: https://www.digikam.org/
[photostructure]: https://photostructure.com/
[photostructure-mobile]: https://photostructure.com/getting-started/add-to-home-screen
[ars-technica]: https://arstechnica.com/gadgets/2021/06/the-big-alternatives-to-google-photos-showdown/
