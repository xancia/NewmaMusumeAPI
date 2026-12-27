# Setup Guide

## Routine updates with GitHub Actions

The public repository tracks `global/master.mdb` and `JP/master.mdb` as binary files.
Only publish snapshots you intend to make public. Use the exact path casing on Linux.

### Global

1. On `main`, run `git pull --ff-only` to include the last automated export.
2. Replace `global/master.mdb` with the new game file.
3. Commit and push the database.

```bash
git add global/master.mdb
git commit -m "Update Global master.mdb"
git push
```

GitHub Actions runs Docker and the exporter. No local build or database reset is needed.

### JP

The [data workflow](.github/workflows/update-dependents.yml) checks
[y3nly's JP mirror](https://github.com/y3nly/UmaMusumeMetaMasterMDB/blob/master/master/master.mdb)
roughly every three days at 02:27 UTC. The schedule restarts on the first of each month.
The initial snapshot is from
[December 4, 2026](https://github.com/y3nly/UmaMusumeMetaMasterMDB/commit/81f783f26884dbb7a1a6d35f0f662218e58e3801).
The mirror can lag behind the game. Unchanged blobs skip the import. A different blob must
match GitHub's blob ID, pass SQLite and language checks and have a banner date at least
as recent as the tracked file. The workflow commits a validated database even if the
exported JSON is unchanged.

To check immediately, select **Actions → Refresh game data and update dependents → Run workflow**
on `main` with `sync-jp`. You can also push a new `JP/master.mdb` directly.
The `global`, `jp` and `both` options rebuild from tracked files without downloading a snapshot.
Use **`drafter-jp`** to catch up UmaDrafter from the committed JP exports, including after
adding translations to UmaGuide. This mode skips the mirror, Docker and all other PRs.

### What gets published

- Each changed database gets a fresh MariaDB import. Actions waits for the loader to finish and
  checks all eight endpoints before committing changes to `latest-data/` or `latest-data-jp/`.
  Failed exports, duplicate IDs and missing existing character, skill or support card IDs stop publication.
- The same run checks the final JSON against the state before the push, including directly
  committed JSON and the bot's own exports. Formatting, object key order, top-level row
  order and file deletions alone do not trigger downstream updates.
- Global changes go to UmaGuide (`dev`) and UmaDrafter (`main`). Global exports also refresh
  UmaGuide voice lines. Home conversations require game assets and a manual additive merge.
- UmaGuide gets a separate JP PR. Characters, skills and support cards get raw
  `JPOriginal` backups and translated `JP` files. Races and casual data use `JP` files only.
  JP factors and succession data stay in the API repo.
- When JP characters or support cards change, that PR also fills missing entries in
  `releaseorder.ts`, `supportreleaseorder.ts` (SSRs only) and `jpumas.json`. The updater uses
  the exported roster, the first JP pickup date for outfits and the JP start date for
  support cards, including event rewards. Existing entries retain their labels and order.
  The PR body lists alternate outfits, missing translations and uncertain dates for review.
- PRs need review. Check the UmaGuide job summary for missing translations, release metadata
  and images. Use **Re-run failed jobs** to retry a downstream failure with the same data.

### UmaDrafter JP

When JP characters or skills change, the workflow opens or updates
`chore/update-json-data-jp` against `xancia/UmaDrafter:main`. Each run rebuilds both files in
`packages/shared/src/data/assets/JP/` together so a skills-only change keeps any pending
character updates. The Global PR remains separate.

- The API supplies JP gameplay data. Shared cards use Drafter's Global names and titles.
  Existing English JP labels and skill descriptions take precedence over new dictionary
  entries. New rows and Japanese fallbacks use UmaGuide's `dev` dictionary, with Global
  skill text and JP master character names as additional sources. Check untranslated IDs
  in the PR before merging.
- New playable outfits go into `releaseOrder.ts` by JP pickup date. Existing variants stay
  intact. Review uncertain dates, seasonal tags and any missing portraits or character
  icons. Check `iconMappings.ts` when the dress ID differs from the card ID.
- Drafter's Node scripts regenerate `jpDisplayNames.json` from the original Japanese export
  and `broadcastUmaProfiles.jp.generated.json` from the English JP files. When a new outfit
  has a Latin-only title, the PR lists the ID and updates the fallback count in
  `draftText.test.ts`. An unexpected fallback change for an existing card stops the job.
  Missing broadcast skill icons are copied from UmaGuide if available. Unresolved icons,
  missing skills and conflicting Global lookup data stop the PR.

The export job requests `contents: write` and needs permission to push to `main`. The two
existing repository secrets `UMAGUIDE_REPO_TOKEN` and `DRAFTER_REPO_TOKEN` need contents and
pull request access in their respective repositories. The Drafter JP job uses both secrets
and only reads UmaGuide. No mirror secret is needed.

### Fill gaps in an existing UmaGuide checkout

To backfill release metadata without waiting for the next roster change, run the following
from the API checkout that matches the site's JP data. Python 3.10+ is sufficient.

```bash
python .github/scripts/jp_releases.py --guide /path/to/umaguide
```

The script reads the site's JP originals and `dictJP.json` and uses `JP/master.mdb` by default.
Pass `--mdb /path/to/master.mdb` for a different snapshot. Review the three files and the
printed IDs before committing. This command does not export data or open a PR.

## Local development prerequisites

- [.NET 8.0 SDK](https://dotnet.microsoft.com/download/dotnet/8.0)
- [Docker](https://www.docker.com/products/docker-desktop)
- Python 3 (only needed for `export_data.py`)
- `master.mdb` game data files:
  - Global version: `global/master.mdb`
  - JP version: `JP/master.mdb`

---

## 1. Database Setup

The API requires a MariaDB instance populated with data from `master.mdb`.

### Global Database (port 3306)

With the Global `master.mdb` in the `global/` folder, run:

```bash
docker compose up -d
```

Monitor import progress:
```bash
docker logs -f umamusume-db-loader
```

### JP Database (port 3308)

Place the JP `master.mdb` in the `JP/` folder, then:

```bash
docker compose -f docker-compose-jp.yml up -d
```

Monitor import progress:
```bash
docker logs -f umamusume-db-loader-jp
```

> **Note:** Both databases can run simultaneously on different ports.

### Reset a Database

To reset with a new `master.mdb`:

```bash
# Global
docker compose down -v
docker compose up -d

# JP
docker compose -f docker-compose-jp.yml down -v
docker compose -f docker-compose-jp.yml up -d
```

> If you see `Host '172.x.x.x' is not allowed to connect to this MariaDB server`, your DB volume was initialized with old grants. Run the reset commands above so MariaDB recreates users/database from compose env vars.

---

## 2. Configure the Connection String

Open `UmaMusumeAPI/Properties/launchSettings.json` and update the `MARIA_CONNECTION_STRING` for the profile you want to use:

```json
"MARIA_CONNECTION_STRING": "user id=root;password=yourpassword;host=localhost;database=umamusume;character set=utf8mb4"
```

| Field      | Value                                    |
|------------|------------------------------------------|
| `user id`  | MariaDB username (`root` by default)     |
| `password` | Password set in `docker-compose.yml`     |
| `host`     | `localhost` or the IP of the DB machine  |
| `database` | `umamusume`                              |

If connecting to a remote database, replace `host=localhost` with the remote IP (e.g. `host=192.168.1.101`).

---

## 3. Run the API (Optional/Verification)

### EN database (default)

```bash
dotnet run --project UmaMusumeAPI --launch-profile "UmaMusumeAPI"
```

### JP database

```bash
dotnet run --project UmaMusumeAPI --launch-profile "UmaMusumeAPI-JP"
```

The API will be available at:
- HTTP: http://localhost:5000
- HTTPS: https://localhost:5001
- Swagger UI: https://localhost:5001/index.html

---

## 4. Export Data to JSON

Wait for the loader to report `Done.` before exporting locally.

### Global Data

```bash
python export_data.py
```

Exports to `latest-data/` folder.

### JP Data

```bash
python export_data.py --jp
```

Exports to `latest-data-jp/` folder.

The script starts the API, fetches all Terumi endpoints, saves the results as JSON files, and shuts down automatically.

### Via Docker (no local .NET / Python needed)

With the database container(s) already running, from any directory:

```bash
docker compose -f /path/to/NewmaMusumeAPI/docker-compose-export.yml run --rm export        # Global
docker compose -f /path/to/NewmaMusumeAPI/docker-compose-export.yml run --rm export --jp   # JP
```

The first run builds the image and restores NuGet packages, so it takes longer. Set `DB_HOST` if the database isn't on the Docker host.

Exported files:
- `TerumiFactorData.json`
- `TerumiSimpleSkillData.json`
- `TerumiCharacterData.json`
- `TerumiSupportCardData.json`
- `TerumiRaceData.json`
- `TerumiCasualUmaData.json`
- `SuccessionRelationMember.json`
- `SuccessionRelation.json`

---
