# Third-Party Notices

Dekisugi (Linux / SteamOS / Bazzite edition) is a control panel for the [mihomo](https://github.com/MetaCubeX/mihomo) proxy core.
Release archives bundle the following third-party components. They keep their own licenses and
copyrights; complete copies of their license texts are bundled under the `licenses/` directory of
every release package (`licenses/GPL-3.0.txt` and `licenses/MIT-zashboard.txt`).

## mihomo (Clash.Meta) core

Dekisugi distributes two Linux x86_64 release archives that differ **only** in the bundled `bin/mihomo`
binary (all other files—including `dekisugi.py`, `Start_Dekisugi.sh`, `Dekisugi.desktop`, `config/`,
`LICENSE`, `THIRD_PARTY_NOTICES.md`, and `licenses/`—are identical):

<!-- MIHOMO_KERNEL_TABLE_START -->
| Package Variant | Shipped Binary | Upstream Release Target | License |
| --- | --- | --- | --- |
| Standard (`dekisugi-linux-amd64-<ver>.tar.gz`) | `bin/mihomo` (unmodified `GOAMD64=v3`, AVX2) | [`MetaCubeX/mihomo`](https://github.com/MetaCubeX/mihomo/releases) (`mihomo-linux-amd64-<tag>.gz`) | GNU General Public License v3.0 |
| Compatible (`dekisugi-linux-amd64-<ver>-compatible.tar.gz`) | `bin/mihomo` (unmodified `GOAMD64=v1` compatible) | [`MetaCubeX/mihomo`](https://github.com/MetaCubeX/mihomo/releases) (`mihomo-linux-amd64-compatible-<tag>.gz`) | GNU General Public License v3.0 |
<!-- MIHOMO_KERNEL_TABLE_END -->

- **Source Repository**: <https://github.com/MetaCubeX/mihomo>
- **License Text**: Full GNU General Public License v3.0 text is in [`LICENSE`](LICENSE) (and bundled as `licenses/GPL-3.0.txt` in every release package).

Dekisugi launches `bin/mihomo` as a separate child/systemd user service process and communicates with
it strictly through its documented REST API and configuration files; it does not statically or
dynamically link against mihomo.

## zashboard (web dashboard)

<!-- ZASHBOARD_TABLE_START -->
| | |
| --- | --- |
| Shipped as | `config/Web/Zash/` (upstream [`Zephyruso/zashboard`](https://github.com/Zephyruso/zashboard/releases) `dist.zip`, unmodified) |
| License | MIT ([`licenses/MIT-zashboard.txt`](licenses/MIT-zashboard.txt)) |
| Source | <https://github.com/Zephyruso/zashboard> |
<!-- ZASHBOARD_TABLE_END -->

The zashboard build embeds the following font and emoji assets, each under its own license:

- **MiSans** (Xiaomi) - see the license published by the font's author: <https://hyperos.mi.com/font/>
- **Sarasa UI SC** - SIL Open Font License 1.1 - <https://github.com/be5invis/Sarasa-Gothic>
- **Twemoji Mozilla** (COLR/CPAL build of Twemoji) - <https://github.com/mozilla/twemoji-colr>

## QR Code generator library

- **`qrcodegen.py`**: [Project Nayuki QR Code generator library](https://www.nayuki.io/page/qr-code-generator-library) (Python), MIT License (license header preserved in `qrcodegen.py`).

## Geo data and rule sets

- `config/geoip.metadb` and `config/GeoSite.dat` are the standard data files used by mihomo, fetched and SHA-256 verified from <https://github.com/MetaCubeX/meta-rules-dat> during release packaging (not stored in Git).
- `config/rules/*.mrs` are compiled community rule lists. The upstream sources of the rule providers
  that Dekisugi's default configuration references are listed under `rule-providers` in `config/default.yaml`.
- Some rule providers (for example `AWAvenue-Ads-Rule`) are downloaded at runtime from their upstream
  repositories and are **not** bundled.

Please refer to each upstream repository for the license that applies to its data.

## Trademarks

Clash, mihomo, Steam, SteamOS, Bazzite, KDE, and other product names are trademarks of their
respective owners. Dekisugi is an independent open-source project and is not affiliated with or
endorsed by any of them.
