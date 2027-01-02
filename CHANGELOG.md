# Changelog

## [6.0.1](https://github.com/tbaur/resonance/compare/v6.0.0...v6.0.1) (2027-01-02)


### Bug Fixes

* bump the backend group across 1 directory with 3 updates ([#154](https://github.com/tbaur/resonance/issues/154)) ([4d679ff](https://github.com/tbaur/resonance/commit/4d679ffb1ee033599cd95b04f7c55db015db6bd7))

## [6.0.0](https://github.com/tbaur/resonance/compare/v5.0.6...v6.0.0) (2027-01-01)


### ⚠ BREAKING CHANGES

* RESONANCE_API_TOKEN needs at least 12 characters, and the server stops at startup when it is shorter. Behind a reverse proxy, set RESONANCE_TRUSTED_PROXIES even when the proxy is on the same machine.

### Bug Fixes

* hold the size limits when a reply is compressed ([53b45ed](https://github.com/tbaur/resonance/commit/53b45edc4ef2d1bc31120ad2b26159bff270647c))
* keep real players working when a host poses as many ([53b45ed](https://github.com/tbaur/resonance/commit/53b45edc4ef2d1bc31120ad2b26159bff270647c))
* keep the server responsive when a player sends a bad web page ([53b45ed](https://github.com/tbaur/resonance/commit/53b45edc4ef2d1bc31120ad2b26159bff270647c))
* read diagnostics and the update message on BluOS 4.18 ([53b45ed](https://github.com/tbaur/resonance/commit/53b45edc4ef2d1bc31120ad2b26159bff270647c))
* refuse an API request body over 64 KB ([53b45ed](https://github.com/tbaur/resonance/commit/53b45edc4ef2d1bc31120ad2b26159bff270647c))
* refuse player addresses that point back at this machine ([53b45ed](https://github.com/tbaur/resonance/commit/53b45edc4ef2d1bc31120ad2b26159bff270647c))
* require a longer API token and limit wrong guesses ([#152](https://github.com/tbaur/resonance/issues/152)) ([53b45ed](https://github.com/tbaur/resonance/commit/53b45edc4ef2d1bc31120ad2b26159bff270647c))
* stop a cover address from sending commands to a player ([53b45ed](https://github.com/tbaur/resonance/commit/53b45edc4ef2d1bc31120ad2b26159bff270647c))
* tighten the page's content security policy ([53b45ed](https://github.com/tbaur/resonance/commit/53b45edc4ef2d1bc31120ad2b26159bff270647c))

## [5.0.6](https://github.com/tbaur/resonance/compare/v5.0.5...v5.0.6) (2026-12-30)


### Bug Fixes

* bump the backend group in /backend with 2 updates ([#141](https://github.com/tbaur/resonance/issues/141)) ([925becd](https://github.com/tbaur/resonance/commit/925becd451676ff1b46bab0bd65fd37f95d5a254))
* bump the backend group in /backend with 2 updates ([#146](https://github.com/tbaur/resonance/issues/146)) ([8b23fd2](https://github.com/tbaur/resonance/commit/8b23fd2e7075f406f13490f6b86e2686bb0bd8a2))
* bump the frontend group in /frontend with 4 updates ([#145](https://github.com/tbaur/resonance/issues/145)) ([930ed6a](https://github.com/tbaur/resonance/commit/930ed6a934551fa06efaa4626580ba8a62c388c8))

## [5.0.5](https://github.com/tbaur/resonance/compare/v5.0.4...v5.0.5) (2026-12-22)


### Bug Fixes

* update FastAPI to 0.168.3 and Starlette to 1.11.1 ([#137](https://github.com/tbaur/resonance/issues/137)) ([7971a34](https://github.com/tbaur/resonance/commit/7971a3433b1c8feeb435816e139968ee491443c4))

## [5.0.4](https://github.com/tbaur/resonance/compare/v5.0.3...v5.0.4) (2026-12-21)


### Bug Fixes

* always load the current page after an upgrade ([#133](https://github.com/tbaur/resonance/issues/133)) ([ac6ed9b](https://github.com/tbaur/resonance/commit/ac6ed9b28d0cb6732cb9eca6ca4cb51893d67978))

## [5.0.3](https://github.com/tbaur/resonance/compare/v5.0.2...v5.0.3) (2026-12-21)


### Bug Fixes

* stop the page flashing and showing false text on reload ([#131](https://github.com/tbaur/resonance/issues/131)) ([a4c802b](https://github.com/tbaur/resonance/commit/a4c802b503d4784089bf0adc05a7cf3fea15ee89))

## [5.0.2](https://github.com/tbaur/resonance/compare/v5.0.1...v5.0.2) (2026-12-21)


### Bug Fixes

* stop false timeouts, missed room updates and hidden poller stalls ([#129](https://github.com/tbaur/resonance/issues/129)) ([88fb19b](https://github.com/tbaur/resonance/commit/88fb19bb7835b5d3e1c833c4e90fb28cedeea424))

## [5.0.1](https://github.com/tbaur/resonance/compare/v5.0.0...v5.0.1) (2026-12-19)


### Bug Fixes

* bump fastapi, uvicorn and the other backend packages ([#125](https://github.com/tbaur/resonance/issues/125)) ([1c7fb36](https://github.com/tbaur/resonance/commit/1c7fb367466644fddc6be90e029709110ff13dcd))
* bump react-router to 8.5.4 and the frontend dev tools ([#120](https://github.com/tbaur/resonance/issues/120)) ([9e4f7ba](https://github.com/tbaur/resonance/commit/9e4f7ba31a107def38ae010b3f3bd8162f628c02))
* bump the frontend group in /frontend with 2 updates ([#128](https://github.com/tbaur/resonance/issues/128)) ([b98c548](https://github.com/tbaur/resonance/commit/b98c548666dbd111ddaf937c2183f59331a67c83))

## [5.0.0](https://github.com/tbaur/resonance/compare/v4.2.3...v5.0.0) (2026-11-27)


### ⚠ BREAKING CHANGES

* harden the API against cross-site use and fix review findings

### Bug Fixes

* harden the API against cross-site use and fix review findings ([731f4ab](https://github.com/tbaur/resonance/commit/731f4ab34661e4afc25d47bd44ebc0cc5699956c))

## [4.2.3](https://github.com/tbaur/resonance/compare/v4.2.2...v4.2.3) (2026-11-19)


### Bug Fixes

* revert the Dock app title bar and Valence window changes ([8bc98bb](https://github.com/tbaur/resonance/commit/8bc98bbd79db1661adc4dc56b3f63cd009a79647))

## [4.2.2](https://github.com/tbaur/resonance/compare/v4.2.1...v4.2.2) (2026-11-19)


### Bug Fixes

* keep the Dock app title bar and Valence in the app ([#90](https://github.com/tbaur/resonance/issues/90)) ([ff7c65b](https://github.com/tbaur/resonance/commit/ff7c65b0c3b03ab99fcad6b12cebad5cfaf07433))

## [4.2.1](https://github.com/tbaur/resonance/compare/v4.2.0...v4.2.1) (2026-11-18)


### Bug Fixes

* show the default BluOS port on player addresses ([7a6f823](https://github.com/tbaur/resonance/commit/7a6f8239e19e1475c7479f971754c715903109e8))

## [4.2.0](https://github.com/tbaur/resonance/compare/v4.1.2...v4.2.0) (2026-11-09)


### Features

* use a bolder waveform favicon that stays readable in tabs ([#76](https://github.com/tbaur/resonance/issues/76)) ([4717840](https://github.com/tbaur/resonance/commit/4717840cab11735f428f2c3af089c0e294c798e6))

## [4.1.2](https://github.com/tbaur/resonance/compare/v4.1.1...v4.1.2) (2026-11-08)


### Bug Fixes

* show only "Live" on live streams ([#74](https://github.com/tbaur/resonance/issues/74)) ([59ccbc8](https://github.com/tbaur/resonance/commit/59ccbc8c650dcdc6f1adb6418d2a3a5d4b3752d4))

## [4.1.1](https://github.com/tbaur/resonance/compare/v4.1.0...v4.1.1) (2026-11-08)


### Bug Fixes

* dim transport buttons a live station can't use ([#72](https://github.com/tbaur/resonance/issues/72)) ([b60142e](https://github.com/tbaur/resonance/commit/b60142e8939b1b626387f4bfe559f2ffabaf8308))
* keep the playback time after a page reload ([#70](https://github.com/tbaur/resonance/issues/70)) ([c4a5bee](https://github.com/tbaur/resonance/commit/c4a5bee7d4f5dd9e873c851ef7a1ee817ceeb6b4))
* show live time as "Live 12:42" ([#71](https://github.com/tbaur/resonance/issues/71)) ([989637b](https://github.com/tbaur/resonance/commit/989637b5f1054812c57a1a692526ed573845acb8))

## [4.1.0](https://github.com/tbaur/resonance/compare/v4.0.10...v4.1.0) (2026-11-08)


### Features

* show time played on live streams ([#68](https://github.com/tbaur/resonance/issues/68)) ([05b4542](https://github.com/tbaur/resonance/commit/05b4542eff7609f3f0c783f33e9993bec12c5729))


### Bug Fixes

* show the song title on Apple Music live stations ([#67](https://github.com/tbaur/resonance/issues/67)) ([c40ff5b](https://github.com/tbaur/resonance/commit/c40ff5be51ef26d00bb3549b65e00b833e1d65fe))

## [4.0.10](https://github.com/tbaur/resonance/compare/v4.0.9...v4.0.10) (2026-11-05)


### Bug Fixes

* shrink house remote mute and stop buttons ([#58](https://github.com/tbaur/resonance/issues/58)) ([6266a35](https://github.com/tbaur/resonance/commit/6266a35d71750fd38d05f19b1f5c2816f4862cde))

## [4.0.9](https://github.com/tbaur/resonance/compare/v4.0.8...v4.0.9) (2026-11-03)


### Bug Fixes

* **ui:** pipe separators, split artist and album, simplify house remote ([#54](https://github.com/tbaur/resonance/issues/54)) ([0edda9c](https://github.com/tbaur/resonance/commit/0edda9cde401fb38527abf269c1f8607e11a0463))

## [4.0.8](https://github.com/tbaur/resonance/compare/v4.0.7...v4.0.8) (2026-11-02)


### Bug Fixes

* load album art from any HTTPS host a player names ([#52](https://github.com/tbaur/resonance/issues/52)) ([1e3ec77](https://github.com/tbaur/resonance/commit/1e3ec7706d77ca5c8b0f2c008ed6171eb100bc42))

## [4.0.7](https://github.com/tbaur/resonance/compare/v4.0.6...v4.0.7) (2026-11-01)


### Bug Fixes

* say 'works with BluOS' instead of 'for BluOS' ([#50](https://github.com/tbaur/resonance/issues/50)) ([bc114f9](https://github.com/tbaur/resonance/commit/bc114f929b3f3faa7aec319fdbf38c6333e4b482))

## [4.0.6](https://github.com/tbaur/resonance/compare/v4.0.5...v4.0.6) (2026-11-01)


### Bug Fixes

* load Spotify album art from i.scdn.co ([#48](https://github.com/tbaur/resonance/issues/48)) ([f4de9fd](https://github.com/tbaur/resonance/commit/f4de9fd16d98c7dbda374127108d725b9949bddf))

## [4.0.5](https://github.com/tbaur/resonance/compare/v4.0.4...v4.0.5) (2026-11-01)


### Bug Fixes

* show the track title alone and artist on its own line ([#46](https://github.com/tbaur/resonance/issues/46)) ([fb96d89](https://github.com/tbaur/resonance/commit/fb96d89cc420f269164b9855f491fca6e3a1963d))

## [4.0.4](https://github.com/tbaur/resonance/compare/v4.0.3...v4.0.4) (2026-10-31)


### Bug Fixes

* show each stream format fact once ([#43](https://github.com/tbaur/resonance/issues/43)) ([c116a7e](https://github.com/tbaur/resonance/commit/c116a7e27dbdc68bcb210cae2c8656aba56960c5))

## [4.0.3](https://github.com/tbaur/resonance/compare/v4.0.2...v4.0.3) (2026-10-31)


### Bug Fixes

* flatten fleet row backgrounds ([#41](https://github.com/tbaur/resonance/issues/41)) ([e95dae8](https://github.com/tbaur/resonance/commit/e95dae8b51a1e376f7783706a0cdfe1b31e84bd0))

## [4.0.2](https://github.com/tbaur/resonance/compare/v4.0.1...v4.0.2) (2026-10-25)


### Bug Fixes

* **ui:** keep the phone header inside the screen ([#32](https://github.com/tbaur/resonance/issues/32)) ([71247f7](https://github.com/tbaur/resonance/commit/71247f7ce52b85bad0207447b430be7c8551b93d))

## [4.0.1](https://github.com/tbaur/resonance/compare/v4.0.0...v4.0.1) (2026-10-24)


### Bug Fixes

* **poller:** hold one long-poll so rooms stay online ([#30](https://github.com/tbaur/resonance/issues/30)) ([8e69882](https://github.com/tbaur/resonance/commit/8e698822a429d36c5b077aeb6ccf460ce26d15ed))

## [4.0.0](https://github.com/tbaur/resonance/compare/v3.1.0...v4.0.0) (2026-10-24)


### ⚠ BREAKING CHANGES

* Python 3.10 is no longer supported.

### Features

* require Python 3.11 ([48772c4](https://github.com/tbaur/resonance/commit/48772c4999788ee21a61ea539a4598f3055c5e97))

## [3.1.0](https://github.com/tbaur/resonance/compare/v3.0.2...v3.1.0) (2026-10-23)


### Features

* **ui:** link to Valence from the header ([#25](https://github.com/tbaur/resonance/issues/25)) ([24ad98e](https://github.com/tbaur/resonance/commit/24ad98edfc06445fad57ad6ef2abe2c82e25a119))

## [3.0.2](https://github.com/tbaur/resonance/compare/v3.0.1...v3.0.2) (2026-10-23)


### Bug Fixes

* **fleet:** read each room's live mute before a house volume write ([#22](https://github.com/tbaur/resonance/issues/22)) ([bf12dbf](https://github.com/tbaur/resonance/commit/bf12dbfd92f9a2050b45dab17869ad112a9a4f7d))

## [3.0.1](https://github.com/tbaur/resonance/compare/v3.0.0...v3.0.1) (2026-10-23)


### Bug Fixes

* **poller:** show a follower's own mute and volume at once ([#20](https://github.com/tbaur/resonance/issues/20)) ([95c6c8e](https://github.com/tbaur/resonance/commit/95c6c8ef3143631a2b7a258f2024217b85480dbf))

## [3.0.0](https://github.com/tbaur/resonance/releases/tag/v3.0.0) (2026-10-22)


### Features

* Resonance for BluOS ([d12d34b](https://github.com/tbaur/resonance/commit/d12d34b27dfaed7a85b05ecd3e04d12e6d7ef756))
