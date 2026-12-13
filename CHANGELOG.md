# Changelog

## [0.3.10](https://github.com/ChrisFerro/ha-reiseverlauf/compare/v0.3.9...v0.3.10) (2026-12-13)


### 🐛 Fixed

* **travel-costs:** offer the home country in the country selection ([#72](https://github.com/ChrisFerro/ha-reiseverlauf/issues/72)) ([0fbd604](https://github.com/ChrisFerro/ha-reiseverlauf/commit/0fbd6040a7acfd51eae7f3d86b3aafbdf51be566))

## [0.3.9](https://github.com/ChrisFerro/ha-reiseverlauf/compare/v0.3.8...v0.3.9) (2026-12-13)


### 🎉 What's new

* **coordinator:** add logbook figures and stops to manual exports ([#67](https://github.com/ChrisFerro/ha-reiseverlauf/issues/67)) ([d0595ed](https://github.com/ChrisFerro/ha-reiseverlauf/commit/d0595ed60543289639ba7f1fc8f4f101ea9fa242))

## [0.3.8](https://github.com/ChrisFerro/ha-reiseverlauf/compare/v0.3.7...v0.3.8) (2026-11-26)


### 🎉 What's new

* **brand:** add integration icon ([#58](https://github.com/ChrisFerro/ha-reiseverlauf/issues/58)) ([506a1cf](https://github.com/ChrisFerro/ha-reiseverlauf/commit/506a1cf109f25e7eb929e158db6ecc43229b8ea6))

## [0.3.7](https://github.com/ChrisFerro/ha-reiseverlauf/compare/v0.3.6...v0.3.7) (2026-11-25)


### Features

* **select:** give the export selection the full title as attribute ([#54](https://github.com/ChrisFerro/ha-reiseverlauf/issues/54)) ([ce56f27](https://github.com/ChrisFerro/ha-reiseverlauf/commit/ce56f2799b7d0b10c8523e7355361202b96d8f68))

## [0.3.6](https://github.com/ChrisFerro/ha-reiseverlauf/compare/v0.3.5...v0.3.6) (2026-11-24)


### Features

* **map:** map symbols and ferry crossings (Feat-12) ([#52](https://github.com/ChrisFerro/ha-reiseverlauf/issues/52)) ([4d74f3f](https://github.com/ChrisFerro/ha-reiseverlauf/commit/4d74f3f71590e9515509717f0fbbac075f457138))

## [0.3.5](https://github.com/ChrisFerro/ha-reiseverlauf/compare/v0.3.4...v0.3.5) (2026-11-23)


### Features

* **logbook:** change and delete entries on the dashboard ([#49](https://github.com/ChrisFerro/ha-reiseverlauf/issues/49)) ([b0b4a97](https://github.com/ChrisFerro/ha-reiseverlauf/commit/b0b4a975e9b589eb8b5b1978ccc3469e41413960))

## [0.3.4](https://github.com/ChrisFerro/ha-reiseverlauf/compare/v0.3.3...v0.3.4) (2026-11-23)


### Features

* **tour:** show when a tour is being built ([#47](https://github.com/ChrisFerro/ha-reiseverlauf/issues/47)) ([880a45b](https://github.com/ChrisFerro/ha-reiseverlauf/commit/880a45b885cbc26632c8157372206095b0443d55))

## [0.3.3](https://github.com/ChrisFerro/ha-reiseverlauf/compare/v0.3.2...v0.3.3) (2026-11-23)


### Features

* **export:** mark manual exports and list all exports with their kind ([#45](https://github.com/ChrisFerro/ha-reiseverlauf/issues/45)) ([2235407](https://github.com/ChrisFerro/ha-reiseverlauf/commit/2235407de817d0d1d5ef49b61aa14933bc6ec593))

## [0.3.2](https://github.com/ChrisFerro/ha-reiseverlauf/compare/v0.3.1...v0.3.2) (2026-11-23)


### Bug Fixes

* **tour:** count manual exports as trips of a tour ([#43](https://github.com/ChrisFerro/ha-reiseverlauf/issues/43)) ([176b25f](https://github.com/ChrisFerro/ha-reiseverlauf/commit/176b25f99c5c4b6dd437cdc57ea25192a46e23e9))

## [0.3.1](https://github.com/ChrisFerro/ha-reiseverlauf/compare/v0.3.0...v0.3.1) (2026-11-23)


### Features

* **tour:** combine several trips into a tour (Feat-10) ([#39](https://github.com/ChrisFerro/ha-reiseverlauf/issues/39)) ([0b3d4e6](https://github.com/ChrisFerro/ha-reiseverlauf/commit/0b3d4e66a30a6848a891c630ca4b451557b161c1))

## [0.3.0](https://github.com/ChrisFerro/ha-reiseverlauf/compare/v0.2.5...v0.3.0) (2026-11-23)


### ⚠ BREAKING CHANGES

* **logbook:** sensor.<device>_tank_und_gaskosten_monat and sensor.<device>_tank_und_gaskosten_jahr are removed and replaced by sensor.<device>_reisekosten_monat and sensor.<device>_reisekosten_jahr (English: …_fuel_and_gas_costs_month/_year become …_travel_costs_month/_year). Their state holds all costs; fuel and gas alone are the attributes "diesel" and "gas". Update dashboards and automations that use the old sensors. In export.json and the reiseverlauftracker_beendet event, fahrtenbuch.kosten now includes the travel costs, listed by category in fahrtenbuch.reisekosten.

### Features

* **logbook:** late entries and travel costs (Feat-09) ([#36](https://github.com/ChrisFerro/ha-reiseverlauf/issues/36)) ([1b33c51](https://github.com/ChrisFerro/ha-reiseverlauf/commit/1b33c5172e898760829fc384b018455966cbb057))

## [0.2.5](https://github.com/ChrisFerro/ha-reiseverlauf/compare/v0.2.4...v0.2.5) (2026-11-20)


### Features

* **logbook:** count descent alongside ascent ([#34](https://github.com/ChrisFerro/ha-reiseverlauf/issues/34)) ([76b04d1](https://github.com/ChrisFerro/ha-reiseverlauf/commit/76b04d18ca26a7530699ea96cf6752c3462024fb))

## [0.2.4](https://github.com/ChrisFerro/ha-reiseverlauf/compare/v0.2.3...v0.2.4) (2026-11-20)


### Features

* **logbook:** estimate parked heating from read levels and count ascent ([#32](https://github.com/ChrisFerro/ha-reiseverlauf/issues/32)) ([0ac3fa4](https://github.com/ChrisFerro/ha-reiseverlauf/commit/0ac3fa4a0281fef15dc0425db94432753858cc4e))

## [0.2.3](https://github.com/ChrisFerro/ha-reiseverlauf/compare/v0.2.2...v0.2.3) (2026-11-20)


### Bug Fixes

* **downloads:** answer HEAD requests and record live test ([#30](https://github.com/ChrisFerro/ha-reiseverlauf/issues/30)) ([62ecfe7](https://github.com/ChrisFerro/ha-reiseverlauf/commit/62ecfe78b4cc42981dd6987eb5486bd64e46129b))

## [0.2.2](https://github.com/ChrisFerro/ha-reiseverlauf/compare/v0.2.1...v0.2.2) (2026-11-19)


### Features

* **downloads:** protected downloads of all files in the dashboard ([#28](https://github.com/ChrisFerro/ha-reiseverlauf/issues/28)) ([f523385](https://github.com/ChrisFerro/ha-reiseverlauf/commit/f523385b8d2f0ccde7780e779ab7171d5306be17))

## [0.2.1](https://github.com/ChrisFerro/ha-reiseverlauf/compare/v0.2.0...v0.2.1) (2026-11-18)


### Features

* **logbook:** add logbook with reminders, evaluation and CSV ([#24](https://github.com/ChrisFerro/ha-reiseverlauf/issues/24)) ([d6781b5](https://github.com/ChrisFerro/ha-reiseverlauf/commit/d6781b54e3186cd9c6379c24b0e459227c354eed))

## [0.2.0](https://github.com/ChrisFerro/ha-reiseverlauf/compare/v0.1.5...v0.2.0) (2026-11-17)


### ⚠ BREAKING CHANGES

* Home Assistant 2026.10 or newer is required.

### Features

* require Home Assistant 2026.10 ([f6c4207](https://github.com/ChrisFerro/ha-reiseverlauf/commit/f6c4207f630fd976ad47986113a444a4ec6fb1ef))


### Bug Fixes

* **config-flow:** reload through the options flow ([222627c](https://github.com/ChrisFerro/ha-reiseverlauf/commit/222627cf55bdfd3763bc91492fd0d37d0a178bc4))

## [0.1.5](https://github.com/ChrisFerro/ha-reiseverlauf/compare/v0.1.4...v0.1.5) (2026-11-17)


### Bug Fixes

* **coordinator:** coalesce position updates and merge stops ([a883340](https://github.com/ChrisFerro/ha-reiseverlauf/commit/a8833402f759556c7a229e9b38a443bef40e1ade))

## [0.1.4](https://github.com/ChrisFerro/ha-reiseverlauf/compare/v0.1.3...v0.1.4) (2026-10-09)


### Features

* **blueprint:** name the start place in the start notification ([3a76844](https://github.com/ChrisFerro/ha-reiseverlauf/commit/3a76844f64c977b26ecb4c4c010b58ecb038dd3e))
* **coordinator:** track start place, stops, stop time and average ([e3717b1](https://github.com/ChrisFerro/ha-reiseverlauf/commit/e3717b1fa46f9a093033575f12fa1fdcf4e8ddd0))

## [0.1.3](https://github.com/ChrisFerro/ha-reiseverlauf/compare/v0.1.2...v0.1.3) (2026-10-09)


### Features

* **blueprint:** open a dashboard view on tap instead of the image ([41ef224](https://github.com/ChrisFerro/ha-reiseverlauf/commit/41ef224f4cb5c96e2059fa56a8f0031dc48eb754))
* **coordinator:** report departure and arrival in export events ([4ab443a](https://github.com/ChrisFerro/ha-reiseverlauf/commit/4ab443a7a9e3179b0010d94e4bc465eb8f045fb9))

## [0.1.2](https://github.com/ChrisFerro/ha-reiseverlauf/compare/v0.1.1...v0.1.2) (2026-10-09)


### Bug Fixes

* **entity:** ship the image platform ([46eb26a](https://github.com/ChrisFerro/ha-reiseverlauf/commit/46eb26a74523c6c2c30af6d5346016a572e5c6b2))

## [0.1.1](https://github.com/ChrisFerro/ha-reiseverlauf/compare/v0.1.0...v0.1.1) (2026-10-09)


### Features

* **blueprint:** add push notification blueprint ([b41b3a0](https://github.com/ChrisFerro/ha-reiseverlauf/commit/b41b3a0e3a42a4d69f3cfd59d0319e51f39b7325))
* **config-flow:** replace blueprint example with trip recording setup ([6f0075c](https://github.com/ChrisFerro/ha-reiseverlauf/commit/6f0075c252ebd55c47f29c8bbc693642957405d0))
* **coordinator:** add trip detection state machine ([93215f5](https://github.com/ChrisFerro/ha-reiseverlauf/commit/93215f55e268a26148f797b94e28d01900198640))
* **coordinator:** detect and record trips from sensor changes ([8f41c99](https://github.com/ChrisFerro/ha-reiseverlauf/commit/8f41c99fa9fd25521b61bdbf22d00d33cf72709a))
* **coordinator:** export trips when they end and announce them ([b7d9b00](https://github.com/ChrisFerro/ha-reiseverlauf/commit/b7d9b000410e9690d8f70a0d1896eabe774d645a))
* **coordinator:** support manual trip start and end ([ee67aca](https://github.com/ChrisFerro/ha-reiseverlauf/commit/ee67acafaee5a9f01a5e0508b59014df967f367c))
* **diagnostics:** report trip state and exports without positions ([222fd95](https://github.com/ChrisFerro/ha-reiseverlauf/commit/222fd95f1ce1a56860b59ac6b2e2e9e227da8a13))
* **entity:** add trip status, last trip, image and export selection ([2b305c9](https://github.com/ChrisFerro/ha-reiseverlauf/commit/2b305c9cbe4d6a607aaa1ea664c1f478ed966214))
* **export:** add trip export library ([70e6aca](https://github.com/ChrisFerro/ha-reiseverlauf/commit/70e6aca26cf775b8feb20817774c9a7f9112ad62))
* **service-actions:** add export, cleanup, start and end trip actions ([c00369f](https://github.com/ChrisFerro/ha-reiseverlauf/commit/c00369fbcd274cd8d43eea27aa3a04bae091573c))
