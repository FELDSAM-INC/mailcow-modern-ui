# Compatibility

Version 1.2.0 requires mailcow 2026-11 or 2026-12, with database schema `02112026_1600` or
`16122026_1435`. Versions 1.1.x and 1.0.x and Community Preview 7 require mailcow 2026-11 and
schema `02112026_1600`: update the Modern UI to 1.2.0 before, or together with, mailcow 2026-12.
Use the latest upstream patch release of either.
The installer checks the effective `php-fpm-mailcow` Compose environment. The API separately
checks the running database before migrations and startup.

Upstream [2026-11](https://github.com/mailcow/mailcow-dockerized/blob/2026-11/docker-compose.yml),
[2026-11a](https://github.com/mailcow/mailcow-dockerized/blob/2026-11a/docker-compose.yml) and
[2026-11b](https://github.com/mailcow/mailcow-dockerized/blob/2026-11b/docker-compose.yml)
declare the November schema;
[2026-12](https://github.com/mailcow/mailcow-dockerized/blob/2026-12/docker-compose.yml) and
[2026-12a](https://github.com/mailcow/mailcow-dockerized/blob/2026-12a/docker-compose.yml)
declare the December schema. A future schema change needs a validated API release: on a newer
schema the installer and the API stop and say that the Modern UI must be updated.

Both checks compare the schema, never the name of the mailcow release. A later mailcow release
that keeps one of these schemas, whether a further patch release or a monthly release without a
schema change, is accepted as it is, with no update of the Modern UI. The releases named on this
page are the ones this version was tested with; a later one is added once it has been tested.
Preview 6 was the last preview supporting the September/October schema.

What mailcow 2026-12 added is offered on mailcow 2026-12 only: the page Services → ACME with its
settings, and the record for switching the key type in the DNS check. Everything else works the
same on both releases.

## Schema history

The upstream 2025/2026 release tags were checked on 25 October 2026. These values come
from each release's `data/web/inc/init_db.inc.php`:

| Release tags | Database schema |
| --- | --- |
| `2026-12`, `2026-12a` | `16122026_1435` (Compose `DB_VERSION`) |
| `2026-11`, `2026-11a`, `2026-11b` | `02112026_1600` (Compose `DB_VERSION`) |
| `2026-09`, `2026-09a`, `2026-10` | `18082026_1200` |
| `2026-03` through `2026-07b`, including the intervening patch releases | `19022026_1220` |
| `2026-01` | `28012026_1000` |
| `2025-12`, `2025-12a` | `10312025_0525` |
| `2025-09c`, `2025-10`, `2025-10a` | `07102025_1015` |
| `2025-09`, `2025-09a`, `2025-09b` | `19082025_1436` |
| `2025-03` through `2025-07`, including the intervening patch releases | `27012025_1555` |
| `2025-01`, `2025-01a`, `2025-02` | `20112024_1105` |

The December schema adds the table `service_settings`, in which mailcow keeps the settings of
its service containers that are changed in the interface (today the ACME client's), and removes
the long-unsupported U2F entries from `tfa`. No existing table changed.

The September/October schema was introduced by
[`8bd9e12a` on 18 August 2026](https://github.com/mailcow/mailcow-dockerized/commit/8bd9e12a73ec68945db9e12f8af406b863d9e2d8).
It added `da_acl.alias_external_goto` for controlling aliases with external destinations.
That column is absent in `2026-07b`; the API uses it in domain-administrator permission
queries and writes. Supporting that older schema therefore requires compatibility handling
and tests, rather than just accepting its version number.

Earlier changes include `admin.attributes` and forced password/2FA settings in
[`ad5b94af`](https://github.com/mailcow/mailcow-dockerized/commit/ad5b94af5e48297631629c2a118e7f163a044a07),
`alias.sender_allowed` in
[`c06112b2`](https://github.com/mailcow/mailcow-dockerized/commit/c06112b26e6f41c7f9d5c2ea2549b266e66a44e3),
and mailbox EAS/DAV access attributes in
[`56ea4302`](https://github.com/mailcow/mailcow-dockerized/commit/56ea4302ed13ac9aa344dc840689c4dd6ac76b68).

## Community Preview 1 documentation

The `2026-09a` value in the frozen preview manifest records the original fixture baseline.
The preview's existing UI/API images also support `2026-10`; no replacement image is needed.
Installation guides archived under the `v0.1.0-preview.1` tag retain their original wording.
This page and the published release notes provide the updated compatibility guidance.
