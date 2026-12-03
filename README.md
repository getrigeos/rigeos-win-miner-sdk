# RigeOS Win Miner SDK

This SDK shows any third-party miner developer how to wrap an official Windows miner as a RigeOS package, so that RigeOS Win Client can install it, start it, and show its hashrate and shares. It contains the rules, a copyable set of R-script templates, a `pack` / `verify` tool that needs only Python 3.9+, and a complete example (pfminer). Below, `xxminer` stands for your miner.

## 1. How the ecosystem fits together

```
Official miner repository (the only source of versions)
    github.com/<miner-org>/<miner>/releases          e.g. github.com/pearlfortune/pearl-miner/releases
        |  take the latest official Windows release; the miner files stay byte-for-byte unchanged
        v
Wrapper repository (publishes GitHub releases only)
    github.com/<org>/xxminer-rigeos-win-release
        tag v<official version>  ->  asset xxminer-rigeos-win-<official version>.zip
        = official miner + R-config / R-run / R-stats + rigeos-miner.json (adapter r-scripts) at the ZIP root
        |  the flight sheet's install_url is this asset
        v
Windows flight sheet (built into the client, a public sheet, or a RigeOS web farm sheet)
        |  download, verify, run
        v
RigeOS Win Client (one runner for every miner)
    starts and configures the miner only through R-config / R-run,
    reads hashrate and shares only through R-stats
```

## 2. The rules

These rules are authoritative. The tool in this SDK enforces the ones a file can show.

1. **The miner's official GitHub repository is the only source of versions**, for example `github.com/pearlfortune/pearl-miner/releases`.
2. **One wrapper repository per miner, `<org>/<miner>-rigeos-win-release`, which publishes releases only.** Tag `v<official version>`, asset `<miner>-rigeos-win-<official version>.zip` (no `v` in the file name). The package holds the latest official miner, unmodified, plus the R-* wrapper (`R-config.wsf`, `R-run.wsf`, `R-stats.wsf`) and `rigeos-miner.json` at the ZIP root with `"adapter": "r-scripts"`. The package version equals the official release version one-to-one: no fourth segment, no numbering of your own.
3. **R-* fixes for the same official version never replace a published ZIP.** Publish a new release with an `-r1`, `-r2`, … suffix: tag `v2.4.3-r1`, asset `pfminer-rigeos-win-2.4.3-r1.zip`. The first package of an official version has no suffix.
4. **RigeOS Win Client runs only these rigeos-win packages.** Official ZIPs and packages without R-* scripts are never run. The R-* scripts are the compatibility layer: the client starts and configures a miner only through R-config and R-run, and gets hashrate and shares only through R-stats. It never reads a miner's API or log itself and never branches on a miner's name.
5. **A Windows flight sheet's install address is only the GitHub download URL of the wrapper release.** Never add ghfast or any other mirror by default. The client installer may carry the newest wrapped package; when a flight sheet's address is exactly the address of a carried package, the client uses the carried copy and does not download. A user may also host the same ZIP on the local network, as a LAN HTTP address or a file share path (`\\\\NAS\\miners\\...`); the client accepts those, downloads the ZIP once and, as the bytes are identical, reuses the installed copy. Only public plain HTTP is refused.
6. **Before publishing, `verify` must pass** (package name, version, `rigeos-miner.json`, the three hooks, file digests), **and the public address must be downloaded back and compared.**

Also:

- A package never contains a wallet, pool account, password, launcher BAT, or any state from a test machine.
- `<org>` is the GitHub account that publishes the wrapper. The flight sheets RigeOS itself ships (built-in and public) point to `getrigeos/<miner>-rigeos-win-release`.
- Keep the R-script sources in the wrapper repository. Never commit the ZIP or the official binaries; they reach users only as release assets.
- Scripts only translate data. They never download anything, never start the miner themselves, never stay running in the background, and never install services. Stopping, restarting, temperature limits, overclocking, fans and the watchdog belong to the client, the same for every miner.
- **The tool and the client refuse only real risks, with the same rules.** Ids, hook names and algorithm names keep your spelling and are compared without case; fields the client does not know are warnings, not errors; the limits protect the rig's disk: at most 1 GiB per archive and per file, 4 GiB expanded and 10000 entries, and no zip bombs (an entry over 1 MiB that expands more than 1000 times). Still refused: unsafe or reserved Windows paths, the retired GOST proxy, protected environment variables, the id `custom` and ids containing `rigeos-win` (in any case), an `-rN` suffix in an official version, and a mirror, query or fragment in the public URL.

## 3. What is in this SDK

```
README.md                    this guide
LICENSE                      MIT for the SDK, plus the JSON 3 notice
templates/
  runtime.json               example "runtime" section of rigeos-miner.json
  r-scripts/                 copy this folder into your wrapper repository
    R-config.wsf             flight sheet -> miner arguments ("state")
    R-run.wsf                state -> launch plan
    R-stats.wsf              miner API or console output -> statistics
    R-io.js                  shared stdin/stdout JSON helpers
    vendor/json3.js          JSON for Windows Script Host (JScript has no built-in JSON)
    vendor/LICENSE-json3     its MIT license; ship it with json3.js
tools/
  rigeos_pack.py             pack and verify (Python 3.9+, standard library only)
tests/
  test_rigeos_pack.py        self-tests of the tool: python3 -m unittest discover -s tests
examples/
  pfminer/                   how pfminer is wrapped, with a flight sheet
```

## 4. Step by step

### Step 1: Get the official release

Take the latest release from the miner's official GitHub repository and download its Windows asset. Write down three things: the version (the tag without its leading `v`), the SHA-256 that GitHub shows for the asset, and the path of the miner `.exe` inside the ZIP.

```sh
gh release download v1.2.3 -R <miner-org>/xxminer -p 'xxminer-1.2.3-windows.zip'
unzip -l xxminer-1.2.3-windows.zip        # find the .exe, e.g. xxminer-1.2.3/xxminer.exe
```

Make sure the miner's license allows redistribution, and carry its license file into the package (see `--include` in step 5).

### Step 2: Create the wrapper repository

Create `<org>/xxminer-rigeos-win-release` and copy the templates into it:

```
xxminer-rigeos-win-release/
  xxminer/          <- copy of templates/r-scripts (R-config.wsf, R-run.wsf, R-stats.wsf, R-io.js, vendor/)
  runtime.json      <- copy of templates/runtime.json
  README.md         what the package is, which official release it wraps
  .gitignore        dist/  *.zip
```

### Step 3: Write runtime.json

`runtime.json` becomes the `runtime` object of `rigeos-miner.json`. It tells the client how to prepare flight data for your scripts. The client understands the fields below. A field it does not know (from a newer protocol, or a typo) is ignored by the client and shown by `pack` and `verify` as a `WARN` line, so read every warning.

| Field | Values (default) | Meaning |
| --- | --- | --- |
| `hooks` | required | `{"config": "R-config.wsf", "run": "R-run.wsf", "stats": "R-stats.wsf"}`. Names match the files without regard to case (`R-Run.WSF` finds `R-run.wsf`); each may end in `.wsf`, `.cmd`, `.ps1` or `.exe`; the files sit at the ZIP root. Roles other than these three are ignored. |
| `devices_kind` | `cpu`, `gpu`, `mixed` (`mixed`) | Which hardware the miner uses; the client watches GPU temperatures unless this is `cpu`. |
| `algorithms` | `{"COIN": "algorithm"}` | Default algorithm for each coin, passed as `flight.algorithm`. Coin symbols may use any case. |
| `algorithm_aliases` | `{"alias": "algorithm"}` | Other names a sheet may use for an algorithm, in any case. The client looks them up without case, the exact spelling first; `pack` warns about two names that differ only in case but map to different algorithms. |
| `pool_format` | `literal`, `stratum` (`literal`) | `stratum`: the client turns every pool into `scheme://host:port`; a bare `host:port` gets `stratum+ssl://` when `tls` is true, else `stratum+tcp://`. `literal`: pools are passed exactly as typed. |
| `pool_schemes` | list | Allowed URL schemes, e.g. `["stratum+ssl", "stratum+tcp"]`; other pools are rejected. |
| `tls` | `true`, `false` (`false`) | The default for pools typed without a scheme. |
| `wire_login` | `wallet`, `wallet.worker` (`wallet`) | Use `wallet` for new packages; `wallet.worker` only for a miner that needs the old combined login. |
| `failover` | `native`, `selectable` (`native`) | `native`: the miner switches between the ordered pools itself. `selectable`: your scripts implement `flight.failover_mode` (`primary` or `rotate`). |
| `reserved_prefixes` | list | Extra arguments starting with any of these are rejected. List every flag your scripts set (pool, wallet, worker, algorithm, devices, API, config file) and every overclock, fan and temperature flag, which belong to the client. |
| `environment` | `{"NAME": "value"}` | Fixed variables for the hooks and the miner; same limits as R-run's `environment`. Prefer setting them in R-run. |

### Step 4: Write the three R-scripts

Start from `templates/r-scripts`. Every place marked `REPLACE` is where your miner's flags, API path or log pattern go.

**How the client calls a script.** Each call is a new process started in the package folder:

| Extension | Command |
| --- | --- |
| `.wsf` (recommended) | `cscript.exe //I //Nologo .\R-config.wsf` |
| `.cmd` | `cmd.exe /d /q /v:off /c .\R-config.cmd` |
| `.ps1` | `powershell.exe -NoLogo -NoProfile -NonInteractive -File .\R-config.ps1` (Windows PowerShell 5.1, subject to the rig's execution policy) |
| `.exe` | run directly |

- stdin is one JSON object in ASCII (other characters arrive as `\uXXXX` escapes), ended by EOF. stdout must be exactly one UTF-8 JSON object (a BOM and a trailing newline are fine). Diagnostics go to stderr; the client shows only the stage and the reason, never raw output.
- Exit code 0 means success. Requests and responses are limited to 1 MiB each.
- Time limits: R-config 10 seconds, R-run 10 seconds, R-stats 4 seconds; R-stats calls never overlap.
- Never show a window or wait for keyboard input. In WSF, `WScript.Echo` writes to stdout, so use it only through `reply()` in `R-io.js`.
- Do not rely on environment variables or the working directory of an earlier call. Values pass between scripts only as JSON (`state`).
- Wallets, passwords, pool addresses and extra arguments are data. Keep each one a separate element of `args`; never build a command line string or call a shell. Expect quotes, `%`, spaces and non-ASCII characters in them.
- The client checks every file against its SHA-256 when it installs the package, and checks a hook again before calling it. An installed package cannot be edited in place.

**Fields in every request:**

| Field | Meaning |
| --- | --- |
| `protocol` | `1` |
| `role` | `config`, `run` or `stats` |
| `package_dir` | absolute path of the installed package |
| `data_dir` | absolute path reserved for this miner's files; it may not exist yet, so create it if you write there |
| `executable` | the package's default miner `.exe`, relative to `package_dir` |
| `api` | `{"host": "127.0.0.1", "port": ..., "token": ..., "id": ...}`, new for every run; wire the port (and the token, if supported) to the miner's API in R-config or R-run |

**R-config** receives `flight` and returns any JSON object, which the client keeps as this run's `state` and passes to R-run and R-stats. It does not need to write a config file. The `flight` object holds:

| Field | Meaning |
| --- | --- |
| `coin`, `algorithm` | coin symbol and the algorithm to mine (from the sheet, else from `runtime.algorithms`) |
| `miner`, `miner_version` | package id and version |
| `account` | the wallet or pool account |
| `login` | the rendered login from the sheet template (`%WAL%` or `%WAL%.%WORKER_NAME%`); use it as the pool user |
| `worker` | the rig's worker name, for miners with a separate worker flag |
| `password` | pool password (often `x`) |
| `pools` | ordered list of pools, primary first |
| `devices` | `all` or GPU indexes such as `0,2` |
| `failover_mode` | `native`, or `primary` / `rotate` when `runtime.failover` is `selectable` |
| `pool_tls` | `true`, `false` or `null` (not set) |
| `extra_args` | the operator's extra arguments, already split into strings |
| `custom_options` | a free-form map from the sheet; your scripts decide what keys mean |
| `backends` | the compute switches the sheet set explicitly, e.g. `{"cuda": true}` |
| `temp_limit`, `temp_stop` | the client's temperature settings in degrees Celsius (the client enforces them) |

A missing field means "not set". Treat backend switches as hints and interpret them by what your miner can do.

**R-run** receives `flight` and `state` and returns the launch plan:

```json
{"args": ["--pool", "stratum+ssl://pool.example.com:443", "--api-port", "41234"], "cwd": "bin"}
```

- `args` (required): the miner's arguments, one string per element.
- `executable` (optional): another `.exe` listed in the package; default is the package `executable`.
- `cwd` (optional): a folder inside the package; default is the package root.
- `environment` (optional): string variables for the miner. At most 32; names match `[A-Za-z_][A-Za-z0-9_]*`; values up to 8192 characters. Names the client protects are refused: `PATH`, `PATHEXT`, `COMSPEC`, `SYSTEMROOT`, `WINDIR` and other interpreter hooks, anything starting with `LD_`, `DYLD_`, `PYTHON`, `RIGEOS_` or `HASHMASTER_`, and anything containing `TOKEN`, `SECRET`, `PASSWORD`, `PASSWD`, `CREDENTIAL`, `AUTH`, `API_KEY`, `PRIVATE_KEY` or `PROXY`.
- Any other field is rejected. The client starts the miner itself, in the foreground, inside a job object.

**R-stats** receives `state`, the miner's `pid`, and `output`: the newest console lines of this run, oldest first, at most 200 lines and 128 KiB, already redacted. Clients before 0.1.32 send no `output`; treat that as "no sample". R-stats returns one of:

- a statistics object (all fields optional):

```json
{"total_hashrate_khs": 18.7, "accepted_shares": 4, "rejected_shares": 0, "stale_shares": 0,
 "pool_connected": true, "version": "1.2.3", "algorithm": "example-algo",
 "devices": [{"index": 0, "pci_bus_id": "0000:01:00.0", "hashrate_khs": 18.7,
              "accepted_shares": 4, "rejected_shares": 0, "stale_shares": 0}]}
```

- `{}`, a non-zero exit code, or an exception: there is no fresh sample. This never stops the miner.

| Field | Rule |
| --- | --- |
| `total_hashrate_khs`, `hashrate_khs` | kH/s, finite and non-negative (divide H/s by 1000) |
| `accepted_shares`, `rejected_shares`, `stale_shares`, `invalid_shares` | non-negative integers |
| `devices` | one entry per device, identified by `index`, `uuid`, `pci_bus_id` or `bus_number`, with its own hashrate and shares; CPU miners may omit it |
| `pool_connected`, `version`, `algorithm` | connection state, the miner's own version, the algorithm in use |
| `sampled_at` | optional Unix time when the source measured the values; readings older than 10 seconds are not new samples, and times more than 5 seconds in the future are invalid |
| `cpu_only` | `true` when this run uses no GPU; the client then watches only CPU temperatures |

The last valid reading expires after 10 seconds. A missing value and a measured zero mean different things, so leave out what you do not know. Never report an old value as new: if your source is a cache, a file or a log, check that it belongs to this run and is fresh. Temperatures come from the client's own sensors; do not report them.

The template shows two statistics sources: (A) a local HTTP API on `api.port`, read with `WinHttp.WinHttpRequest.5.1` and short timeouts; (B) console lines in `output`, trusted only when the line's own timestamp is recent. Prefer an API when the miner has one.

### Step 5: Pack

```sh
python3 tools/rigeos_pack.py pack \
  --official xxminer-1.2.3-windows.zip \
  --official-exe xxminer-1.2.3/xxminer.exe \
  --official-sha256 <SHA-256 GitHub shows for the official asset> \
  --include 'xxminer-1.2.3/LICENSE*' \
  --miner xxminer --version 1.2.3 --coin EXAMPLE \
  --scripts xxminer --runtime runtime.json \
  --repo <org>/xxminer-rigeos-win-release \
  --output dist
```

`pack` copies the miner `.exe`, and any official files you name with `--include`, byte-for-byte from the official ZIP; files keep their paths relative to the folder of the `.exe` and land at the package root (or under `--dest`). It adds every file of the scripts folder (hidden files and system metadata are skipped), generates `rigeos-miner.json` (never write it by hand), writes `dist/xxminer-rigeos-win-1.2.3.zip` with fixed entry order and timestamps, so the same inputs give the same bytes, and runs `verify` on the result. A file over 1 MiB that would compress more than 1000 times (for example a zero-filled table) is stored uncompressed, so the client does not take it for a zip bomb. It prints the SHA-256, the size, the tag and the download URL. Other options: `--revision N` for an `-rN` package, `--worker-max-length` (default 64), `--dest` for a subfolder.

### Step 6: Verify

```sh
python3 tools/rigeos_pack.py verify dist/xxminer-rigeos-win-1.2.3.zip \
  --official xxminer-1.2.3-windows.zip --official-exe xxminer-1.2.3/xxminer.exe
```

`verify` checks what RigeOS Win Client checks, and a little more:

- the file name is `<id>-rigeos-win-<version>.zip` and matches `id` (ignoring case) and `version` inside; the version is shown as the official version plus any `-rN` revision, and you confirm that it equals the official release tag;
- `rigeos-miner.json` is at the ZIP root with every required field: `adapter` `r-scripts`, `adapter_version` 1, `platform` `windows-x64`, valid coins, `executable` and `worker_max_length`, and a valid `runtime`;
- the three hooks are declared and present at the root (in any case);
- the ZIP holds exactly the listed files, each with the listed SHA-256, within the client's limits: the archive and each file at most 1 GiB, at most 4 GiB expanded and 10000 entries, no entry over 1 MiB that expands more than 1000 times (zip bomb), and safe Windows paths;
- with `--official`, the miner files are byte-identical to the official release.

Every check line must say `PASS` and the last line `RIGEOS_VERIFY PASSED`; a failure blocks the release. `WARN` lines do not fail the build, because the client accepts the package: a field the client does not know, a `rigeos-miner.json` that `pack` did not write (not in canonical form), coins with blanks or repeats, a file name that differs from the id only in case. Read each one; it usually means a typo or a hand edit.

### Step 7: Publish the release

```sh
gh release create v1.2.3 dist/xxminer-rigeos-win-1.2.3.zip \
  -R <org>/xxminer-rigeos-win-release --title 'xxminer-rigeos-win 1.2.3' --notes-file notes.md

python3 tools/rigeos_pack.py verify dist/xxminer-rigeos-win-1.2.3.zip \
  --official xxminer-1.2.3-windows.zip --official-exe xxminer-1.2.3/xxminer.exe \
  --public-url https://github.com/<org>/xxminer-rigeos-win-release/releases/download/v1.2.3/xxminer-rigeos-win-1.2.3.zip
```

The second command downloads the asset anonymously and compares it with your file; the release is done only when it passes. `--public-url` accepts only the plain GitHub release address of `<org>/xxminer-rigeos-win-release`, so a mirror address fails. The release notes should link the official release and list the official asset SHA-256 and the package SHA-256. Never delete or replace an asset after publishing; if something is wrong, publish the next `-rN`.

### Step 8: Write a flight sheet

A shareable sheet carries no wallet; the operator picks one when importing it.

```json
{
  "name": "EXAMPLE.xxminer.examplepool.win.1.2.3",
  "coin": "EXAMPLE",
  "items": [
    {
      "miner": "custom",
      "pool_urls": [
        "stratum+ssl://pool.example.com:443",
        "stratum+ssl://backup.pool.example.com:443"
      ],
      "miner_config": {
        "miner": "xxminer",
        "software_version": "1.2.3",
        "install_url": "https://github.com/<org>/xxminer-rigeos-win-release/releases/download/v1.2.3/xxminer-rigeos-win-1.2.3.zip",
        "cuda": true,
        "cpu": false,
        "opencl": false,
        "template": "%WAL%.%WORKER_NAME%",
        "url": "stratum+ssl://pool.example.com:443",
        "pass": "x"
      }
    }
  ]
}
```

- `name`: by convention `<COIN>.<miner>.<pool>.win.<package version>`.
- `coin`: one of the package's `coins`.
- `items`: exactly one item with `"miner": "custom"`.
- `pool_urls`: the ordered pools (1 to 32); `miner_config.url` is the first of them.
- `miner_config.miner`: the package id. `software_version`: the full package version, including any `-rN` suffix.
- `install_url`: the release asset URL, exactly as published. No mirror, and no `windows_download_urls`.
- `template`: `%WAL%`, or `%WAL%.%WORKER_NAME%` when the pool expects `wallet.worker`. `pass`: the pool password.
- `cuda`, `cpu`, `opencl`: the compute switches your scripts receive as `flight.backends`.
- Optional: `algo` overrides the algorithm; `user_config` holds extra miner arguments as one string (rejected when they hit `reserved_prefixes`).

Import it in RigeOS Win Client with "Import flight sheet", or on the RigeOS web flight sheet page.

### Step 9: Keep it current

- **New official release:** repeat steps 1 to 8 with the new version and no suffix, then move every flight sheet to the new `install_url` and `software_version`.
- **R-script fix for the same official release:** change the scripts, pack with `--revision 1` (then 2, 3, …), publish tag `v1.2.3-r1` with `xxminer-rigeos-win-1.2.3-r1.zip`, and set `software_version` to `1.2.3-r1` in the sheets. The `-r1` package must contain the same official files.

## 5. rigeos-miner.json reference

`pack` writes this file in canonical form (sorted keys, no spaces), so `verify` can tell a hand-edited copy and warns about it. Shown here formatted, from `pfminer-rigeos-win-2.4.3.zip` (`files` and `runtime` shortened):

```json
{
  "adapter": "r-scripts",
  "adapter_version": 1,
  "coins": ["PEARL", "PRL"],
  "executable": "miner.exe",
  "files": {
    "R-config.wsf": "690fc936...",
    "R-io.js": "b9d2085e...",
    "R-run.wsf": "ef72536b...",
    "R-stats.wsf": "80d1b185...",
    "miner.exe": "cb28b6da...",
    "vendor/LICENSE-json3": "33272088...",
    "vendor/json3.js": "eeae054d..."
  },
  "id": "pfminer",
  "platform": "windows-x64",
  "runtime": {"hooks": {"config": "R-config.wsf", "run": "R-run.wsf", "stats": "R-stats.wsf"}, "devices_kind": "gpu"},
  "schema_version": 1,
  "version": "2.4.3",
  "worker_max_length": 64
}
```

| Field | Rule |
| --- | --- |
| `schema_version` | `1` |
| `id` | package id as the publisher spells it: letters in any case, digits, `.`, `_`, `+`, `-`, starting with a letter or digit, at most 64 characters; not `custom` and not containing `rigeos-win` (in any case). The client compares ids without case. |
| `version` | official version, or official version plus `-rN` |
| `platform` | `windows-x64` |
| `adapter`, `adapter_version` | `r-scripts`, `1` |
| `coins` | coin symbols the package mines; blanks around a symbol and repeats (ignoring case) are dropped, with a warning |
| `executable` | default miner `.exe`, a path listed in `files` |
| `files` | every file in the ZIP except this one, with its SHA-256 (at most 9999) |
| `runtime` | the content of `runtime.json` (step 3) |
| `worker_max_length` | longest worker name the miner accepts, 1 to 64 |

Every field in this table is required. Other fields are ignored by the client and reported by `verify` as warnings.

## 6. Naming and version rules

| Item | Rule | Example |
| --- | --- | --- |
| Package id | letters in any case, digits, `.`, `_`, `+`, `-`, at most 64; not `custom`, never containing `rigeos-win` | `pfminer`, `SRBMiner-Multi` |
| Wrapper repository | `<org>/<id>-rigeos-win-release` (GitHub ignores case) | `getrigeos/pfminer-rigeos-win-release` |
| Package version | official version; `-rN` for the N-th script fix | `2.4.3`, `2.4.3-r1` |
| Tag | `v<package version>` | `v2.4.3`, `v2.4.3-r1` |
| Asset and file name | `<id>-rigeos-win-<package version>.zip` | `pfminer-rigeos-win-2.4.3-r1.zip` |
| Install URL | `https://github.com/<org>/<id>-rigeos-win-release/releases/download/v<version>/<file>` | see examples/pfminer |
| Sheet `software_version` | the package version | `2.4.3-r1` |

Never: a fourth version segment of your own, a `v` in the file name, a replaced asset, a mirror in the install URL, an official ZIP or an unwrapped package in a sheet.

## 7. Common errors

| What you see | Cause | Fix |
| --- | --- | --- |
| The client says the package lacks `rigeos-miner.json` | The ZIP was built by hand, or a folder was zipped instead of its contents | Build with `pack` |
| The client refuses the package as not RigeOS-wrapped | The install URL file name is not `<id>-rigeos-win-<version>.zip` (for example the official ZIP), or `adapter` is not `r-scripts` | Point the sheet at the wrapper release asset |
| The client asks for the config, run and stats entries, or says a hook is not a listed file | A hook is missing, has the wrong name or extension (case does not matter), or is not at the ZIP root | Fix `runtime.hooks` and the file names, then pack again |
| `pack` or `verify` prints `WARN ... unknown` | `runtime.json` or `rigeos-miner.json` has a field the client does not know; the client ignores it | Fix the spelling if it is a typo; a field meant for a newer client may stay |
| The package is too large, has too many files, or looks like a zip bomb | The archive or a file is over 1 GiB, it expands beyond 4 GiB or 10000 entries, or another tool compressed a file over 1 MiB more than 1000 times | Build with `pack`, which stores such files uncompressed; split very large data out of the package |
| Unknown files, failed integrity check | The ZIP was changed after `pack` | Never touch the ZIP; pack again |
| Miner, version, address and digest do not match | `miner` or `software_version` in the sheet differs from the file name (often a missing `-r1`) | Use the exact package id and version |
| The launch plan has unknown fields, or `args` is not a string array | R-run returned more than `args`, `executable`, `cwd`, `environment`, or a number in `args` | Return only those fields; convert numbers with `String()` |
| A UTF-8 JSON object is required | The script printed something besides one JSON object, e.g. a debug `WScript.Echo` | Print diagnostics to stderr |
| Cancelled, timed out or output too large | A script ran past 10 s (R-config, R-run) or 4 s (R-stats), e.g. an HTTP call without timeouts or a miner started in R-config | Use short timeouts; never start the miner in a script |
| Extra arguments rejected, set GPU values through the overclock template | An extra argument starts with a `reserved_prefixes` entry | Use the client's fields, or drop the argument |
| The pool protocol is not supported | A pool scheme is not in `pool_schemes` | Fix the sheet, or add the scheme if the miner supports it |
| The version does not support the coin | The sheet's coin is not in `coins` | Add `--coin` when packing (a new `-rN`), or fix the sheet |
| The worker name is too long | The worker exceeds `worker_max_length` | Shorten the worker name |
| No hashrate is shown | R-stats returns old data, H/s instead of kH/s, or `sampled_at` older than 10 s; console parsing needs client 0.1.32 or later | Test R-stats against a real run; follow the rules in step 4 |
| `verify --public-url` fails | The URL has a mirror prefix, a wrong tag or repository, or the asset differs | Use the plain GitHub release URL; if the asset is wrong, publish the next `-rN` |

## 8. License

The SDK is MIT-licensed (see `LICENSE`). `templates/r-scripts/vendor/json3.js` is JSON 3 v3.3.2 by Kit Cambridge under the MIT license in `vendor/LICENSE-json3`; ship that file with it. The official miner inside a package remains under its own license.

---

## 中文说明

本 SDK 面向任何第三方矿工开发者，说明如何把官方 Windows 矿工封装成 RigeOS 矿工包，让 RigeOS Win Client 能安装、启动它并显示算力和份额。内容包括规则、可直接复制的 R-脚本模板、只需 Python 3.9+ 的 `pack` / `verify` 工具，以及完整范例（pfminer）。下文用 `xxminer` 代指你的矿工。

### 1. 生态如何衔接

```
三方矿工官方仓库（版本唯一来源）
    github.com/<矿工组织>/<矿工>/releases          例：github.com/pearlfortune/pearl-miner/releases
        |  取官方最新 Windows 发布，矿工文件逐字节原样不改
        v
封装仓库（只发 GitHub release）
    github.com/<org>/xxminer-rigeos-win-release
        tag v<官方版本>  ->  资产 xxminer-rigeos-win-<官方版本>.zip
        = 官方矿工 + R-config / R-run / R-stats + 包根 rigeos-miner.json（adapter r-scripts）
        |  飞行表的 install_url 就是这个资产
        v
Windows 飞行表（客户端内置、公开飞行表、RigeOS 网页矿场飞行表）
        |  下载、校验、运行
        v
RigeOS Win Client（所有矿工共用一个运行器）
    只通过 R-config / R-run 启动和配置矿工，
    只通过 R-stats 读取算力和份额
```

### 2. 规则

以下规则为权威规则。本 SDK 的工具会检查其中能从文件上看出来的部分。

1. **三方矿工的官方 GitHub 仓库是版本的唯一来源**，例如 `github.com/pearlfortune/pearl-miner/releases`。
2. **每个矿工一个封装仓库 `<org>/<矿工>-rigeos-win-release`，只发 release。** tag 为 `v<官方版本>`，资产为 `<矿工>-rigeos-win-<官方版本>.zip`（文件名不带 `v`）。包内容 = 官方最新版矿工原样不改 + R-* 封装（`R-config.wsf`、`R-run.wsf`、`R-stats.wsf`）+ 包根 `rigeos-miner.json`（`"adapter": "r-scripts"`）。版本号与官方 release 一一对应，不加第四段、不自己编号。
3. **同一官方版本的 R-* 修复，不替换已发布的 zip。** 发新 release 并加 `-r1`、`-r2`……后缀：tag `v2.4.3-r1`，资产 `pfminer-rigeos-win-2.4.3-r1.zip`。某官方版本的第一个包不带后缀。
4. **RigeOS Win Client 只运行这种 rigeos-win 封装包。** 官方原包、没有 R-* 的包一律不运行。R-* 封装是兼容层：客户端只通过 R-config、R-run 启动和配置矿工，只通过 R-stats 取算力和份额；客户端自己不读矿工的 API 或日志，也不按矿工名分支。
5. **Windows 飞行表的安装地址只填封装 release 的 GitHub 下载地址。** 默认绝不加 ghfast 等任何镜像。客户端安装包可以预置最新的封装包；飞行表地址与预置包的地址完全一致时，客户端直接使用预置包，不下载。用户也可以把同一个 ZIP 放在局域网，使用局域网 HTTP 地址或共享盘路径（`\\\\NAS\\miners\\...`）；客户端接受这些地址，下载一次后因内容相同直接复用已安装的文件。只有公网明文 HTTP 会被拒绝。
6. **发布前必须用 `verify` 校验通过**（包名、版本、`rigeos-miner.json`、三个 hooks、文件摘要），**并对公网地址回读比对。**

另外：

- 包内绝不能有钱包、矿池账户、密码、启动 BAT，或测试机上的任何运行状态。
- `<org>` 是发布封装包的 GitHub 账户。RigeOS 自己提供的飞行表（内置和公开）指向 `getrigeos/<矿工>-rigeos-win-release`。
- R-脚本源码放在封装仓库里。zip 和官方程序不要提交到 git，只作为 release 资产发给用户。
- 脚本只做数据转换：不下载任何东西，不自己启动矿工，不在后台常驻，不安装服务。停止、重启、温控、超频、风扇和看门狗都归客户端，对所有矿工一致。
- **工具和客户端只拦截真实风险，规则完全一致。** 包 ID、hook 文件名和算法名保留你的写法，比较时不区分大小写；客户端不认识的字段只给警告，不报错；大小限制只为保护矿机磁盘：单个 zip 和单个文件最大 1 GiB，解压后合计最大 4 GiB、最多 10000 个条目，并拒绝压缩炸弹（超过 1 MiB 且解压后超过压缩大小 1000 倍的条目）。仍然拒绝的只有：不安全或 Windows 保留的路径、已退役的 GOST 代理、受保护的环境变量、ID 为 `custom` 或含 `rigeos-win`（不论大小写）、官方版本里带 `-rN` 后缀、公开地址带镜像前缀、查询参数或片段。

### 3. SDK 内容

```
README.md                    本指南
LICENSE                      SDK 的 MIT 许可，以及 JSON 3 的许可说明
templates/
  runtime.json               rigeos-miner.json 中 "runtime" 的示例
  r-scripts/                 把这个目录复制到你的封装仓库
    R-config.wsf             飞行表 -> 矿工参数（"state"）
    R-run.wsf                state -> 启动计划
    R-stats.wsf              矿工 API 或控制台输出 -> 统计
    R-io.js                  共享的 stdin/stdout JSON 读写
    vendor/json3.js          Windows Script Host 用的 JSON 库（JScript 没有内置 JSON）
    vendor/LICENSE-json3     它的 MIT 许可，必须与 json3.js 一起分发
tools/
  rigeos_pack.py             打包与校验（Python 3.9+，只用标准库）
tests/
  test_rigeos_pack.py        工具自测：python3 -m unittest discover -s tests
examples/
  pfminer/                   pfminer 的封装方式及飞行表示例
```

### 4. 分步教程

#### 第 1 步：取官方发布

从矿工官方 GitHub 仓库取最新 release，下载其 Windows 资产。记下三项：版本号（tag 去掉开头的 `v`）、GitHub 为该资产公布的 SHA-256、矿工 `.exe` 在 zip 内的路径。

```sh
gh release download v1.2.3 -R <miner-org>/xxminer -p 'xxminer-1.2.3-windows.zip'
unzip -l xxminer-1.2.3-windows.zip        # 找到 .exe，例如 xxminer-1.2.3/xxminer.exe
```

确认矿工的许可允许再分发，并把它的许可文件带进包里（见第 5 步的 `--include`）。

#### 第 2 步：建封装仓库

新建 `<org>/xxminer-rigeos-win-release`，把模板复制进去：

```
xxminer-rigeos-win-release/
  xxminer/          <- templates/r-scripts 的副本（R-config.wsf、R-run.wsf、R-stats.wsf、R-io.js、vendor/）
  runtime.json      <- templates/runtime.json 的副本
  README.md         说明这个包是什么、封装的是哪个官方发布
  .gitignore        dist/  *.zip
```

#### 第 3 步：写 runtime.json

`runtime.json` 会成为 `rigeos-miner.json` 中的 `runtime` 对象，告诉客户端如何为你的脚本准备飞行表数据。客户端认识下列字段。它不认识的字段（来自更新的协议，或者拼错了）会被客户端忽略，`pack` 和 `verify` 会以 `WARN` 行提示，请逐条看过。

| 字段 | 取值（默认） | 含义 |
| --- | --- | --- |
| `hooks` | 必填 | `{"config": "R-config.wsf", "run": "R-run.wsf", "stats": "R-stats.wsf"}`。文件名不区分大小写（`R-Run.WSF` 能找到 `R-run.wsf`），扩展名可为 `.wsf`、`.cmd`、`.ps1` 或 `.exe`，文件位于 zip 根目录。这三个以外的角色会被忽略。 |
| `devices_kind` | `cpu`、`gpu`、`mixed`（`mixed`） | 矿工使用哪类硬件；不是 `cpu` 时客户端会监控显卡温度。 |
| `algorithms` | `{"币种": "算法"}` | 各币种的默认算法，作为 `flight.algorithm` 传入。 |
| `algorithm_aliases` | `{"别名": "算法"}` | 飞行表里可用的其他算法名，大小写不限。客户端查找时不区分大小写，写法完全相同的优先；两个名字只差大小写却对应不同算法时，`pack` 会给出警告。 |
| `pool_format` | `literal`、`stratum`（`literal`） | `stratum`：客户端把每个矿池规范成 `协议://主机:端口`，只写 `主机:端口` 时，`tls` 为 true 补 `stratum+ssl://`，否则补 `stratum+tcp://`。`literal`：矿池按原样传入。 |
| `pool_schemes` | 列表 | 允许的地址协议，例如 `["stratum+ssl", "stratum+tcp"]`，其他矿池会被拒绝。 |
| `tls` | `true`、`false`（`false`） | 矿池未写协议时的默认值。 |
| `wire_login` | `wallet`、`wallet.worker`（`wallet`） | 新包用 `wallet`；只有需要旧式合并登录的矿工才用 `wallet.worker`。 |
| `failover` | `native`、`selectable`（`native`） | `native`：矿工自己按顺序切换矿池。`selectable`：由脚本实现 `flight.failover_mode`（`primary` 或 `rotate`）。 |
| `reserved_prefixes` | 列表 | 以其中任一前缀开头的附加参数会被拒绝。把脚本自己设置的所有参数（矿池、钱包、Worker、算法、设备、API、配置文件）以及所有超频、风扇、温度参数（这些归客户端）都列进去。 |
| `environment` | `{"变量名": "值"}` | 给 hooks 和矿工的固定环境变量，限制与 R-run 的 `environment` 相同，建议在 R-run 里设置。 |

#### 第 4 步：写三个 R-脚本

从 `templates/r-scripts` 开始。所有标注 `REPLACE` 的地方，换成你的矿工的参数、API 路径或日志格式。

**客户端如何调用脚本。** 每次调用都在包目录里启动一个新进程：

| 扩展名 | 命令 |
| --- | --- |
| `.wsf`（推荐） | `cscript.exe //I //Nologo .\R-config.wsf` |
| `.cmd` | `cmd.exe /d /q /v:off /c .\R-config.cmd` |
| `.ps1` | `powershell.exe -NoLogo -NoProfile -NonInteractive -File .\R-config.ps1`（Windows PowerShell 5.1，受本机执行策略限制） |
| `.exe` | 直接运行 |

- stdin 是一个 ASCII 编码的 JSON 对象（其他字符以 `\uXXXX` 转义），以 EOF 结束。stdout 必须恰好是一个 UTF-8 JSON 对象（可带 BOM 和末尾换行）。诊断信息写 stderr；客户端只显示阶段和原因，不显示原始输出。
- 退出码 0 表示成功。请求和响应各限 1 MiB。
- 时限：R-config 10 秒，R-run 10 秒，R-stats 4 秒；R-stats 不会并发调用。
- 禁止弹窗，禁止等待键盘输入。WSF 里 `WScript.Echo` 写的是 stdout，只能经 `R-io.js` 的 `reply()` 输出。
- 不要依赖上一次调用的环境变量或当前目录。脚本之间只通过 JSON（`state`）传值。
- 钱包、密码、矿池地址和附加参数都是数据。每个值都作为 `args` 的独立元素，绝不拼接命令行字符串，也不调用 shell。这些值里可能有引号、`%`、空格和非 ASCII 字符。
- 客户端安装时逐个文件核对 SHA-256，调用每个 hook 前还会再核对一次。已安装的包不能就地修改。

**每个请求都带的字段：**

| 字段 | 含义 |
| --- | --- |
| `protocol` | `1` |
| `role` | `config`、`run` 或 `stats` |
| `package_dir` | 已安装包的绝对路径 |
| `data_dir` | 客户端为该矿工预留的文件目录绝对路径，可能尚未创建，要写入时自行创建 |
| `executable` | 包的默认矿工 `.exe`，相对于 `package_dir` |
| `api` | `{"host": "127.0.0.1", "port": ..., "token": ..., "id": ...}`，每次运行重新生成；在 R-config 或 R-run 里把端口（矿工支持时还有令牌）接到矿工的 API 参数上 |

**R-config** 收到 `flight`，返回任意 JSON 对象，客户端把它保存为本次运行的 `state`，再传给 R-run 和 R-stats。不需要生成配置文件。`flight` 包含：

| 字段 | 含义 |
| --- | --- |
| `coin`、`algorithm` | 币种，以及要挖的算法（来自飞行表，否则取 `runtime.algorithms`） |
| `miner`、`miner_version` | 包 ID 和版本 |
| `account` | 钱包或矿池账户 |
| `login` | 按飞行表模板（`%WAL%` 或 `%WAL%.%WORKER_NAME%`）渲染好的登录串，作为矿池用户名使用 |
| `worker` | 矿机的 Worker 名，给有独立 Worker 参数的矿工用 |
| `password` | 矿池密码（常为 `x`） |
| `pools` | 有序矿池列表，主矿池在前 |
| `devices` | `all`，或显卡序号如 `0,2` |
| `failover_mode` | `native`；`runtime.failover` 为 `selectable` 时是 `primary` 或 `rotate` |
| `pool_tls` | `true`、`false` 或 `null`（未指定） |
| `extra_args` | 操作员填写的附加参数，已拆分成字符串数组 |
| `custom_options` | 来自飞行表的自由映射，键的含义由你的脚本决定 |
| `backends` | 飞行表显式设置的计算后端开关，例如 `{"cuda": true}` |
| `temp_limit`、`temp_stop` | 客户端的温度设置（摄氏度），由客户端执行 |

缺失的字段表示未指定。后端开关只是提示，按矿工自身能力解释。

**R-run** 收到 `flight` 和 `state`，返回启动计划：

```json
{"args": ["--pool", "stratum+ssl://pool.example.com:443", "--api-port", "41234"], "cwd": "bin"}
```

- `args`（必填）：矿工参数，每个元素一个字符串。
- `executable`（可选）：包内清单中的另一个 `.exe`，默认是包的 `executable`。
- `cwd`（可选）：包内目录，默认包根目录。
- `environment`（可选）：给矿工的字符串环境变量。最多 32 项；变量名符合 `[A-Za-z_][A-Za-z0-9_]*`；值最长 8192 字符。客户端保护的变量名会被拒绝：`PATH`、`PATHEXT`、`COMSPEC`、`SYSTEMROOT`、`WINDIR` 及其他解释器钩子变量，以 `LD_`、`DYLD_`、`PYTHON`、`RIGEOS_`、`HASHMASTER_` 开头的变量，以及名字中含 `TOKEN`、`SECRET`、`PASSWORD`、`PASSWD`、`CREDENTIAL`、`AUTH`、`API_KEY`、`PRIVATE_KEY` 或 `PROXY` 的变量。
- 其他字段一律拒绝。矿工由客户端自己在前台启动，并纳入 Job Object。

**R-stats** 收到 `state`、矿工 `pid` 和 `output`：本次运行最新的控制台输出行，按时间先后排列，最多 200 行、128 KiB，已脱敏。0.1.32 之前的客户端不提供 `output`，按“无采样”处理。R-stats 返回以下之一：

- 统计对象（所有字段可选）：

```json
{"total_hashrate_khs": 18.7, "accepted_shares": 4, "rejected_shares": 0, "stale_shares": 0,
 "pool_connected": true, "version": "1.2.3", "algorithm": "example-algo",
 "devices": [{"index": 0, "pci_bus_id": "0000:01:00.0", "hashrate_khs": 18.7,
              "accepted_shares": 4, "rejected_shares": 0, "stale_shares": 0}]}
```

- `{}`、非零退出码或脚本异常：表示没有新鲜采样。这绝不会让矿工停下。

| 字段 | 规则 |
| --- | --- |
| `total_hashrate_khs`、`hashrate_khs` | 单位 kH/s，非负有限数（H/s 除以 1000） |
| `accepted_shares`、`rejected_shares`、`stale_shares`、`invalid_shares` | 非负整数 |
| `devices` | 每个设备一项，用 `index`、`uuid`、`pci_bus_id` 或 `bus_number` 标识，带该设备自己的算力和份额；CPU 矿工可省略 |
| `pool_connected`、`version`、`algorithm` | 连接状态、矿工自身版本、正在使用的算法 |
| `sampled_at` | 可选，数据源测得这次读数的 Unix 时间；早于 10 秒的读数不算新样本，晚于当前时刻 5 秒以上视为无效 |
| `cpu_only` | 本次运行不用显卡时为 `true`，客户端只看 CPU 温度 |

最后一次有效读数最迟 10 秒过期。缺失值和实测零含义不同，不知道的字段就不要写。绝不能把旧值当新值上报：数据来自缓存、文件或日志时，要确认它属于本次运行且足够新。温度由客户端自己的传感器读取，脚本不要上报。

模板给出两种统计来源：(A) `api.port` 上的本地 HTTP API，用 `WinHttp.WinHttpRequest.5.1` 加短超时读取；(B) `output` 中的控制台行，只有行内时间戳足够新才采用。矿工有 API 时优先用 API。

#### 第 5 步：打包

```sh
python3 tools/rigeos_pack.py pack \
  --official xxminer-1.2.3-windows.zip \
  --official-exe xxminer-1.2.3/xxminer.exe \
  --official-sha256 <GitHub 为官方资产公布的 SHA-256> \
  --include 'xxminer-1.2.3/LICENSE*' \
  --miner xxminer --version 1.2.3 --coin EXAMPLE \
  --scripts xxminer --runtime runtime.json \
  --repo <org>/xxminer-rigeos-win-release \
  --output dist
```

`pack` 从官方 zip 中逐字节复制矿工 `.exe` 以及用 `--include` 指定的官方文件，这些文件保持相对于 `.exe` 所在目录的路径，放到包根目录（或 `--dest` 指定的子目录）。它加入脚本目录中的全部文件（跳过隐藏文件和系统元数据），生成 `rigeos-miner.json`（绝不手写），以固定的条目顺序和时间戳写出 `dist/xxminer-rigeos-win-1.2.3.zip`（相同输入得到相同字节），并对结果运行 `verify`。超过 1 MiB 且压缩比会超过 1000 倍的文件（例如全零的数据表）按不压缩存放，避免被客户端当成压缩炸弹。它会输出 SHA-256、字节数、tag 和下载地址。其他选项：`--revision N` 生成 `-rN` 包，`--worker-max-length`（默认 64），`--dest` 指定子目录。

#### 第 6 步：校验

```sh
python3 tools/rigeos_pack.py verify dist/xxminer-rigeos-win-1.2.3.zip \
  --official xxminer-1.2.3-windows.zip --official-exe xxminer-1.2.3/xxminer.exe
```

`verify` 检查 RigeOS Win Client 会检查的内容，并多查几项：

- 文件名为 `<id>-rigeos-win-<version>.zip`，与包内 `id`（不区分大小写）、`version` 一致；版本会拆成官方版本和 `-rN` 修订号显示，由你核对它与官方 release 的 tag 相同；
- `rigeos-miner.json` 位于 zip 根目录，必填字段齐全：`adapter` 为 `r-scripts`、`adapter_version` 为 1、`platform` 为 `windows-x64`，币种、`executable`、`worker_max_length` 有效，`runtime` 有效；
- 三个 hooks 已声明且位于根目录（大小写不限）；
- zip 内恰好是清单列出的文件，每个文件的 SHA-256 一致，并在客户端的限制之内：zip 和单个文件最大 1 GiB，解压后合计最大 4 GiB、最多 10000 个条目，没有超过 1 MiB 且解压超过 1000 倍的条目（压缩炸弹），Windows 路径安全；
- 带 `--official` 时，矿工文件与官方发布逐字节一致。

每一条检查都必须是 `PASS`，最后一行是 `RIGEOS_VERIFY PASSED`；任何失败都禁止发布。`WARN` 行不会让构建失败，因为客户端接受这样的包：客户端不认识的字段、不是 `pack` 写出的 `rigeos-miner.json`（非规范格式）、币种带空白或重复、文件名与 ID 只差大小写。请逐条看过，通常意味着拼写错误或手工改动。

#### 第 7 步：发布 release

```sh
gh release create v1.2.3 dist/xxminer-rigeos-win-1.2.3.zip \
  -R <org>/xxminer-rigeos-win-release --title 'xxminer-rigeos-win 1.2.3' --notes-file notes.md

python3 tools/rigeos_pack.py verify dist/xxminer-rigeos-win-1.2.3.zip \
  --official xxminer-1.2.3-windows.zip --official-exe xxminer-1.2.3/xxminer.exe \
  --public-url https://github.com/<org>/xxminer-rigeos-win-release/releases/download/v1.2.3/xxminer-rigeos-win-1.2.3.zip
```

第二条命令匿名下载该资产并与本地文件比对，通过后发布才算完成。`--public-url` 只接受 `<org>/xxminer-rigeos-win-release` 的 GitHub 原始 release 地址，带镜像的地址会失败。release 说明应链接官方 release，并列出官方资产 SHA-256 和封装包 SHA-256。发布后绝不删除或替换资产；有问题就发下一个 `-rN`。

#### 第 8 步：写飞行表

可分享的飞行表不含钱包，操作员导入时自己选择钱包。

```json
{
  "name": "EXAMPLE.xxminer.examplepool.win.1.2.3",
  "coin": "EXAMPLE",
  "items": [
    {
      "miner": "custom",
      "pool_urls": [
        "stratum+ssl://pool.example.com:443",
        "stratum+ssl://backup.pool.example.com:443"
      ],
      "miner_config": {
        "miner": "xxminer",
        "software_version": "1.2.3",
        "install_url": "https://github.com/<org>/xxminer-rigeos-win-release/releases/download/v1.2.3/xxminer-rigeos-win-1.2.3.zip",
        "cuda": true,
        "cpu": false,
        "opencl": false,
        "template": "%WAL%.%WORKER_NAME%",
        "url": "stratum+ssl://pool.example.com:443",
        "pass": "x"
      }
    }
  ]
}
```

- `name`：约定为 `<币种>.<矿工>.<矿池>.win.<包版本>`。
- `coin`：必须是包 `coins` 中的一个。
- `items`：恰好一项，`"miner": "custom"`。
- `pool_urls`：有序矿池（1 到 32 个），`miner_config.url` 是其中第一个。
- `miner_config.miner`：包 ID。`software_version`：完整的包版本，包括 `-rN` 后缀。
- `install_url`：release 资产地址，与发布时完全一致。不加镜像，也不写 `windows_download_urls`。
- `template`：`%WAL%`，矿池要求 `钱包.Worker` 时用 `%WAL%.%WORKER_NAME%`。`pass`：矿池密码。
- `cuda`、`cpu`、`opencl`：计算后端开关，脚本从 `flight.backends` 收到。
- 可选：`algo` 覆盖算法；`user_config` 以一个字符串写附加矿工参数（命中 `reserved_prefixes` 会被拒绝）。

在 RigeOS Win Client 中用“导入飞行表”导入，或在 RigeOS 网页的飞行表页面导入。

#### 第 9 步：保持更新

- **官方出新版：** 用新版本号（不带后缀）重复第 1 到第 8 步，再把所有飞行表改成新的 `install_url` 和 `software_version`。
- **同一官方版本的 R-脚本修复：** 修改脚本，用 `--revision 1`（之后依次 2、3……）打包，发布 tag `v1.2.3-r1` 和 `xxminer-rigeos-win-1.2.3-r1.zip`，飞行表的 `software_version` 改为 `1.2.3-r1`。`-r1` 包内的官方文件必须与原来相同。

### 5. rigeos-miner.json 字段说明

`pack` 以规范格式（键排序、无空格）写出此文件，`verify` 因此能识别手工改过的副本并给出警告。下面是 `pfminer-rigeos-win-2.4.3.zip` 中的内容，为便于阅读已格式化（`files` 和 `runtime` 有删节）：

```json
{
  "adapter": "r-scripts",
  "adapter_version": 1,
  "coins": ["PEARL", "PRL"],
  "executable": "miner.exe",
  "files": {
    "R-config.wsf": "690fc936...",
    "R-io.js": "b9d2085e...",
    "R-run.wsf": "ef72536b...",
    "R-stats.wsf": "80d1b185...",
    "miner.exe": "cb28b6da...",
    "vendor/LICENSE-json3": "33272088...",
    "vendor/json3.js": "eeae054d..."
  },
  "id": "pfminer",
  "platform": "windows-x64",
  "runtime": {"hooks": {"config": "R-config.wsf", "run": "R-run.wsf", "stats": "R-stats.wsf"}, "devices_kind": "gpu"},
  "schema_version": 1,
  "version": "2.4.3",
  "worker_max_length": 64
}
```

| 字段 | 规则 |
| --- | --- |
| `schema_version` | `1` |
| `id` | 包 ID，按发布方的写法：大小写字母、数字、`.`、`_`、`+`、`-`，以字母或数字开头，最长 64 个字符；不能是 `custom`，不能含 `rigeos-win`（不论大小写）。客户端比较 ID 时不区分大小写。 |
| `version` | 官方版本，或官方版本加 `-rN` |
| `platform` | `windows-x64` |
| `adapter`、`adapter_version` | `r-scripts`、`1` |
| `coins` | 包支持的币种；币种两侧的空白和重复项（不区分大小写）会被去掉，并给出警告 |
| `executable` | 默认矿工 `.exe`，必须是 `files` 中的路径 |
| `files` | zip 中除本文件外的每个文件及其 SHA-256（最多 9999 个） |
| `runtime` | `runtime.json` 的内容（见第 3 步） |
| `worker_max_length` | 矿工接受的最长 Worker 名，1 到 64 |

本表中的字段都是必填。其他字段客户端会忽略，`verify` 会以警告提示。

### 6. 命名与版本规则

| 项目 | 规则 | 示例 |
| --- | --- | --- |
| 包 ID | 大小写字母、数字、`.`、`_`、`+`、`-`，最长 64；不能是 `custom`，不能含 `rigeos-win` | `pfminer`、`SRBMiner-Multi` |
| 封装仓库 | `<org>/<id>-rigeos-win-release`（GitHub 不区分大小写） | `getrigeos/pfminer-rigeos-win-release` |
| 包版本 | 官方版本；第 N 次脚本修复加 `-rN` | `2.4.3`、`2.4.3-r1` |
| tag | `v<包版本>` | `v2.4.3`、`v2.4.3-r1` |
| 资产名与文件名 | `<id>-rigeos-win-<包版本>.zip` | `pfminer-rigeos-win-2.4.3-r1.zip` |
| 安装地址 | `https://github.com/<org>/<id>-rigeos-win-release/releases/download/v<版本>/<文件名>` | 见 examples/pfminer |
| 飞行表 `software_version` | 包版本 | `2.4.3-r1` |

禁止：自己加第四段版本号、文件名带 `v`、替换已发布的资产、安装地址加镜像、飞行表指向官方原包或未封装的包。

### 7. 常见错误

| 现象（客户端提示） | 原因 | 解决 |
| --- | --- | --- |
| “Windows 矿工包缺少 rigeos-miner.json” | 手工打的 zip，或压缩的是文件夹而不是其内容 | 用 `pack` 打包 |
| “只运行按 RigeOS 规则封装的矿工包……” | 安装地址的文件名不是 `<id>-rigeos-win-<version>.zip`（例如填了官方原包），或 `adapter` 不是 `r-scripts` | 飞行表改为封装 release 的资产地址 |
| “R-脚本包需要 config、run、stats 三个入口”或“R-config 必须声明为包根目录清单中的实际文件” | 缺少 hook，文件名或扩展名不对（大小写不影响），或不在 zip 根目录 | 修正 `runtime.hooks` 和文件名后重新打包 |
| `pack` 或 `verify` 输出 `WARN ... unknown` | `runtime.json` 或 `rigeos-miner.json` 含客户端不认识的字段，客户端会忽略它 | 如果是拼写错误就改正；为更新版客户端准备的字段可以保留 |
| 包过大、文件过多或疑似压缩炸弹 | zip 或某个文件超过 1 GiB，解压后超过 4 GiB 或 10000 个条目，或其他工具把超过 1 MiB 的文件压缩到 1000 倍以上 | 用 `pack` 打包（它会把这类文件按不压缩存放）；特别大的数据不要放进包里 |
| “安装包包含未知文件……”“安装包文件完整性校验失败” | `pack` 之后改动过 zip | 不要动 zip，重新打包 |
| “飞行表矿工版本、地址和摘要不一致” | 飞行表的 `miner` 或 `software_version` 与文件名不一致（常见是漏了 `-r1`） | 使用准确的包 ID 和版本 |
| “R-run 启动计划包含未知字段”或“R-run 需要返回字符串参数数组 args” | R-run 返回了 `args`、`executable`、`cwd`、`environment` 以外的字段，或 `args` 里有数字 | 只返回这些字段，数字用 `String()` 转换 |
| “需要 UTF-8 JSON 对象” | 脚本输出了 JSON 对象以外的内容，例如调试用的 `WScript.Echo` | 诊断信息写 stderr |
| “已取消、超时或输出过大” | 脚本超过 10 秒（R-config、R-run）或 4 秒（R-stats），例如 HTTP 请求没设超时、在 R-config 里启动了矿工 | 设置短超时，绝不在脚本里启动矿工 |
| “请通过超频模板和温控字段设置显卡参数……” | 附加参数以 `reserved_prefixes` 中的前缀开头 | 使用客户端对应字段，或去掉该参数 |
| “矿工包不支持该矿池协议” | 矿池协议不在 `pool_schemes` 中 | 修正飞行表；矿工确实支持时把协议加进去 |
| “所选矿工版本不支持该币种” | 飞行表币种不在 `coins` 中 | 打包时加 `--coin`（发新的 `-rN`），或修正飞行表 |
| “……的 Worker 最长 N 位……” | Worker 名超过 `worker_max_length` | 缩短 Worker 名 |
| 不显示算力 | R-stats 返回旧数据、用了 H/s 而不是 kH/s，或 `sampled_at` 早于 10 秒；解析控制台输出需要客户端 0.1.32 或更高版本 | 用真实运行测试 R-stats，遵守第 4 步的规则 |
| `verify --public-url` 失败 | 地址带镜像前缀、tag 或仓库不对，或资产内容不同 | 使用 GitHub 原始 release 地址；资产有误就发下一个 `-rN` |

### 8. 许可

SDK 采用 MIT 许可（见 `LICENSE`）。`templates/r-scripts/vendor/json3.js` 是 Kit Cambridge 的 JSON 3 v3.3.2，采用 `vendor/LICENSE-json3` 中的 MIT 许可，必须与它一起分发。包内的官方矿工仍适用其自身的许可。
