# TODO: publish test results to the GitHub Pages dashboard

Goal: after each completed run, the buildbot test system writes a result folder
in the new dashboard format, validates it, commits it to the dashboard
repository clone and pushes it. The dashboard itself (site, schemas, writer
library, validator) is in the `test-web` repository
(`git@github.com:M-Vaittin/test-web.git`, branch `main`). Read these first:

- `test-web/docs/producer-guide.md` (what to write, which tools to call)
- `test-web/docs/data-format.md` (fields, status rules)
- `test-web/tools/fake_data.py` (a complete working example of spec + files)

Status of this document: analysis of the current code plus a step list. No
code has been changed yet. Nothing here could be run on the development
machine (no buildbot, labgrid or boards), so every step needs a verification
on the real system; ways to test offline are listed in section 7.

Decisions already made by the owner:

- Keep the old publishing (`publish_results_git` to the PMIC/Sensor/ADDAC
  branches) running in parallel. The new one is switched on and off by a
  flag in `configs/test_config.py`. The old one is removed later.
- The dashboard repository clone lives in
  `buildbot/master_root/master/workers/Test_Worker/tests/test-results/dashboard`
  (this folder is already covered by `.gitignore`).
- Per-test results come from a pytest hook in `driver_tests/conftest.py` that
  writes one JSON line per test. No change to the buildbot test steps is
  needed for that.
- First version publishes run results only. Bisect results are phase E
  (section 8), done after the first version works.
- Kernel config, device trees and UART logs are published as they are.
- The dashboard publishes exactly the builds the legacy reporting publishes
  (`factory_linux_build.publish_results_git` and the end of
  `build_deploy_kernel`): every builder except `linux_fast_test`; only when
  not `config.ENABLE_LOCALHOST`; never for bisect builds (`git_bisecting ==
  'True'`, `doStepIf_git_push`); failed builds (including a failed kernel
  build or preparation) are published too. The dashboard flag is a separate
  switch (`ENABLE_DASHBOARD_PUBLISH`), independent of `ENABLE_RESULT_PUBLISH`.
  So `linux_local_test` and `test_linux` are published, unlike what an
  earlier version of this plan proposed.
- UART logs (component `log` and the run level sanity log) are published for
  every build, as in the legacy reporting, so one can see what the tests did.
  `dmesg` is useful only for failure analysis: it is collected and uploaded
  only for components whose status is `fail`; passing components have
  `dmesg: None` and the dashboard shows "not collected (dmesg is only
  collected for failures)". Device trees are always published (small, and
  needed to reproduce a run), as are `results.txt` and the kernel config.
  The legacy code stored the dts only for failing products; it was fixed to
  store it for passing products too (commit `3c585bb39`, change in
  `factory_helpers.doStepIf_collect_dts`). A dts that was never generated
  (because the tests producing it failed) simply has no file.
- dmesg is its own artifact, `categories/<cat>/<product>/dmesg.txt`, stored in
  the component's `dmesg` field (not appended to `results.txt`). Long logs
  (UART log, dmesg) are shortened with `resultwriter.truncate_log` (keeps the
  first 200 KB and the last 1 MB, inserts a marker line).
- The buildbot master and `Test_Worker` run on the same host and share
  `/tmp`. The result collection relies on this (files under
  `/tmp/rohm_linux_driver_tests/`). This must be documented in
  `buildbot_doc.txt` (together with the A2 setup notes; checked in section 9)
  and in the producer guide.
- Question numbers (Q1...) are not renumbered when a question is resolved and
  removed from section 3, so references stay valid. Resolved: Q2, Q4, Q5, Q6.

Paths below are relative to
`buildbot/master_root/master/` unless they start with `workers/` (then they
are under that folder as well) or `test-web/`. "Test_Worker/tests" means
`workers/Test_Worker/tests`.

---------------------------------------------------------------------------

## 1. How reporting works today (what has to be replaced or extended)

All reporting is text files under `/tmp/rohm_linux_driver_tests/`:

| Item | Where it is produced |
|------|----------------------|
| Report folders `temp_results`, `temp_results_PMIC`, `temp_results_sensor`, `temp_results_ADDAC` | `driver_tests/mk_temp_dirs.sh`, `report_janitor.py initialize_report` |
| `summary.txt` header (BuildBot project, Linux version, commit hash) | `test_util.initialize_report`, called from `factory_linux_build.initialize_test_report` |
| Kernel config (`temp_results/kernel.config`) | `FileUpload` step "Copy kernel config to results" in `factory_linux_build.build_kernel_arm32` |
| Kernel build / overlay merger / chipselect dtbo errors in `summary.txt` | `report_janitor.py kernel_error / overlay_merger_error / chipselect_makedtb_error` |
| Sanity checks: login to first board, `iio_generic_buffer` check, two KUnit tests, UART log renamed to `sanitychecks_UART_LOG` | `factory_linux_build.sanity_checks`, `report_janitor.py finalize_sanitychecks` |
| Timestamp `YYYY_MM_DD_HHMMSS` (local time of the master) | `report_janitor.py get_timestamp` -> property `timestamp` |
| Per product: header, DTS build errors, `<product>_results.txt`, `<product>_UART_LOG`, `dmesg.txt`, generated `.dts` | `report_janitor.py initialize_product / dts_error / finalize_product`, `factory_helpers.collect_dmesg_and_dts`, `test_util.check_result` and the `_assert_*` functions |
| Copy per category into `test-results/{PMIC,Sensor,ADDAC}/<timestamp>_<builder>` | `report_janitor.py copy_results`, `factory_helpers.copy_temp_results` |
| `_PASSED` / `_FAILED` suffix, commit, pull, push, 30-day cleanup | `report_janitor.py publish_results_git / rm_old_results`, `factory_linux_build.publish_results_git / clean_local_results` |

The flow of one run (`factory_linux_build.build_deploy_kernel`):

1. Main builder (one per kernel project): initialize report, build kernel,
   build overlay merger / chipselect dtbo, get timestamp, sanity checks.
2. `copy_results_for_factories`: copies `temp_results/*` into the three
   per-category folders.
3. `trigger_test_factories`: triggers the pmic and sensor factories, then the
   addac factory, with `waitForFinish=True`. The factories
   (`factory_pmic.py`, `factory_sensor.py`, `factory_addac.py`) run in
   `Test_Worker`, write only to their own `temp_results_<type>` folder and
   finish with `copy_temp_results`.
4. Back in the main builder: `get_factory_properties`,
   `set_factory_result_properties` (LINUX/PMIC/SENSOR/ADDAC_RESULT),
   bisect (if enabled), cleanup, publish (if `ENABLE_RESULT_PUBLISH`).

Consequences for the new system:

- One dashboard run = one main-builder build. **Assembling and publishing the
  run belongs in the main builder, after the `Trigger` steps**, where all
  three categories are finished. This matches the dashboard's "one run per
  kernel release, all categories" model.
- The factories run in separate builds, so they can only share data through
  files in `/tmp/rohm_linux_driver_tests/` (as the legacy code does) or
  through properties. Use files; the master and `Test_Worker` run on the same
  host with a shared `/tmp` (decided, former Q2). If that ever changes, this
  must be redone: see section 10.
- There is **no** per-test data today. Each `test_NNN_*.py` file is one
  pytest invocation = one buildbot step (`GenerateStagesCommand`), and the
  only outcome is the pytest return code / the word `FAILURES` in stdout
  (`extract_*_driver_tests`). After the first failing test file of a product,
  `<product>_do_steps` becomes `False` and the remaining test files of that
  product are skipped. These skipped tests must become `not_run` in the new
  data.
- `_PASSED` suffix semantics are not used by the new system. The dashboard
  derives pass/fail from the test statuses.

---------------------------------------------------------------------------

## 2. Target: what one run must produce

Full specification: `test-web/docs/producer-guide.md` sections 3-4. Summary of
what this codebase must supply.

Run folder `site/data/runs/<run_id>/` in the dashboard clone:

```
manifest.json                         (written by resultwriter, last)
summary.txt                           (human text; reuse the legacy summary.txt content)
artifacts/kernel.config.txt           <- temp_results/kernel.config
artifacts/board.dts.txt               <- temp_results/converted_am335x-boneblack.dtb.dts (base device tree, see "Base device tree" below)
artifacts/sanity.log.txt              <- temp_results/sanitychecks_UART_LOG
categories/<pmic|sensor|addac>/<product>/results.txt   <- <product>_results.txt
categories/<pmic|sensor|addac>/<product>/uart.log.txt  <- <product>_UART_LOG (every component, truncate_log)
categories/<...>/<product>/<test_id>.log.txt           <- failure text of a failing test
categories/<...>/<product>/dmesg.txt                   <- dmesg.txt (failed components only; truncate_log; component field `dmesg`)
categories/<...>/<product>/dts/<devicetree_id>.dts.txt <- ALL device tree sources the product's tests ran with (see "Device trees" below)
```

### Device trees (dashboard feature, `test-web` commit for `devicetrees[]`)

The dashboard shows, per component, every device tree used (with file link and
build status) and, per test, which device tree it ran with. Only the generated
**overlay/test device tree source** is published, not the merged board tree.
Device trees are never pruned. The collector must therefore fill, per product:

- `devicetrees[]`: one entry per device tree built for the product:
  `{"id", "name", "file", "description", "build_status"}`.
  - `id` `default` = the product's default generated dts
    (`dts_generated/<product>/generated_dts_<dts>.dts`, or `<product>_test.dts`
    for sensor/addac products), copied to
    `categories/<cat>/<product>/dts/default.dts.txt`.
  - `id` `<dts>` = each extra variant from `kernel_modules['dts_tests']` (today
    `bd71847`/`bd71815`: `ramprate2`, `bd9576`: `ovd_uvd_disable`), copied to
    `.../dts/<dts>.dts.txt`.
  - `build_status`: `pass` when the dtb was built, `fail` when `<product>_dts_fail`
    (or the matching variant build step) failed, `unknown` when not recorded.
    A failed build also sets the component `failure_kind: "build"` and the
    tests that needed it are `not_run`.
- each test's `devicetree`: the `--dts` value the test ran with (the hook
  records it, C1), `default` for tests directly in `<product>/`, `<dts>` for
  tests in `<product>/dts/<dts>/`. Leave it out for the sanity-check test and
  anything unknown (`None`).
- The device tree ids are the folder names under `<product>/dts/`; they are the
  same strings as the `--dts` pytest option, so no mapping table is needed.

### Base device tree (`artifacts/board.dts.txt`)

The base device tree (the BeagleBone Black board tree that the overlays are
applied on) is published for **every build** where a kernel was built. How the
current code produces it (`factory_linux_build.py`):

- `build_kernel_arm32` builds `am335x-boneblack.dtb` with `dtc` for all kernel
  versions; only the source directory differs (`arch/arm/boot/dts/ti/omap/`,
  or `arch/arm/boot/dts/` for kernels <= 6.1, see `check_boneblack_old_dir`).
  The "old dir" check is therefore **not** a limit on which kernels get a
  base device tree. (An earlier version of this document wrongly said "older
  kernels only".)
- `copy_kernel_binaries_to_tftpboot` copies that dtb to `config.TFTPBOOT_PATH`
  and the final step "Convert BeagleBone .dtb to .dts" runs
  `dtc -I dtb -O dts` on `/var/lib/tftpboot/am335x-boneblack.dtb` into
  `/tmp/rohm_linux_driver_tests/temp_results/converted_am335x-boneblack.dtb.dts`.
  The legacy result folders contain it for every build (for example the
  `2026_12_07_011804_Linux_Mainline_PASSED` folder in the PMIC branch).
  Because it is converted from the dtb that was actually booted, it is the
  true base tree of the test.
- The convert step used to have no `doStepIf`: after a failed kernel build or
  `dtc` step it converted the **stale dtb of an earlier build**. This is
  fixed in the legacy code (commit `b66439fd8`): the step now runs only when
  `kernel_build_failed` and `boneblack_dts_failed` are not `'True'`. The
  converted file therefore exists only when it belongs to the tested kernel;
  `temp_results/` is also wiped by `initialize_report`. Collector rule:
  if the file does not exist, `artifacts.dts` is `None` (the dashboard shows
  "not recorded"); no extra check is needed.
- The file name is `converted_am335x-boneblack.dtb.dts`; the legacy `dtc`
  output is plain `.dts` source text (the original dtso mention in the
  question was the same file). The new name is `artifacts/board.dts.txt`.

Manifest content to derive (field names per `build_manifest(spec)`):

| Manifest field | Source in the current system |
|----------------|------------------------------|
| `started_at`, `finished_at` | UTC time at "Initialize test report" step / at publish step. (Legacy `timestamp` is local time; do not use it for `started_at`.) |
| `run_id` | `make_run_id(started_at, kernel.project)`. Must be unique and used for the folder name. |
| `kernel.project` | builder name = `projects[...]["builderNames"][0]` (e.g. `linux-next`, `Linux_Mainline`, `linux_stable_linux-6_18_y`, `linux-rohm-devel`). These strings are the stream keys in `test-web/site/site-config.json`; they must match exactly. |
| `kernel.source` | map from project: `linux-next` -> `linux-next`, `Linux_Mainline` -> `mainline`, `linux_stable_*` -> `stable`, `linux-rohm-devel` -> `development`; `Test_Linux` and `linux-local-test` -> `development` (they publish like in the legacy code; the dashboard adds a card for a builder not listed in `site-config.json` automatically, using the builder name as label; add a labelled `streams` entry there if wanted). `linux-fast-test` never publishes. Put the map in `test_config.py` or a small dict in the new module. |
| `kernel.ref` | property `commit-description` (the `git describe` result, e.g. a tag or `next-2026...`). |
| `kernel.commit` | property `revision` (always pass it through `normalize_commit`, see Q1). |
| `kernel.branch` | property `branch`. |
| `stages` build | pass unless `kernel_build_failed`, `overlay_merger_build_failed` or `chipselect_spi0_dtbo_build_failed` is `True` (stage `details` = which one; error text goes to `summary.txt`). |
| `stages` boot | the sanity check login to the first board (`sanitycheck_login_failed`, `sanitycheck_login_tried`). `not_run` if build failed or login was never tried. |
| `stages` kunit and `kunit[]` | two suites: `test_linear_ranges`, `iio_test_gts` (`sanity_checks` in `factory_linux_build.py`). `extract_kunit_test_error` sets `preparation_step_failed` on any failure. If the IIO GTS test was not run for this kernel (`check_kunit_iio_gts_test` false), record that suite `not_applicable`. |
| `categories[]` | for each of `pmic`, `sensor`, `addac` in `test_boards`: every product of every board. |
| component `failure_kind` | `infrastructure`: login failure (`<product>_login_failed`, `single_login_failed`), sanity check failure, power-port problems; `build`: dts build failure (`<product>_dts_fail`); `boot`: reserved; `test`: not used (a failing test sets the test to `fail`). `failure_message` required whenever `failure_kind` is set. |
| tests | one per `test_NNN_*.py` file of the product (including `test_000_sanitycheck`, which `generate_steps.py` excludes, and the files below `<product>/dts/<dts>/`). Status from the pytest hook (section 4); `not_run` when `<product>_do_steps` was `False`; `not_applicable` when the product is not supported by this kernel version (`check_tag`). |

Rules to remember: a component or category that was never run still has to be
listed. Status derivation (component, category, run) is done by `resultwriter`;
never set those fields by hand.

---------------------------------------------------------------------------

## 3. Open questions to verify on the real system (answer before coding the step that depends on them)

- Resolved, **Q1** (no need to know what `revision` contains): the dashboard
  accepts only a full SHA (40 hex, or 64 for SHA-256), lower case. The
  producer always runs the value through `resultwriter.normalize_commit(revision,
  kernel_repo_dir)` (test-web, done): a full SHA is only lower-cased, anything
  else is resolved with `git rev-parse --verify <value>^{commit}` in the
  kernel tree (`<Linux_Worker>/<builder>/build`). If that fails, the dashboard
  step logs the error and does **not** publish the run (`kernel.commit` is
  mandatory for real runs); the legacy publishing is not affected. The same
  helper is used for the bisect SHAs (E5). Log the raw `revision` value in
  the first real runs, to see whether it ever needed resolving.
- **Q3** (no decision needed, only a check on a real result folder) Which dts
  files exist after a run, and under which names. From the code
  (`collect_dmesg_and_dts`, `copy_generated_dts` in `factory_helpers.py`):
  - PMIC: the tests generate `generated_dts_<dts>.dts`, where `<dts>` is
    `default` for the normal test group and the variant name (`ramprate2`,
    `ovd_uvd_disable`) for a `dts_tests` group. The collect step copies it to
    `temp_results_PMIC/<product>/`. Different names, so variants do not
    overwrite each other.
  - Sensor and ADDAC: one file `<product>_test.dts` to
    `temp_results_<CAT>/<product>/` (they have no dts variants today).
  - The names in `kernel_modules['dts_files']` (for example
    `bd71847_test_oor_rampr1.dts`) are the **source** test dts of a product,
    not the collected names; the collector does not use them.
  Check: after one real run with the fixed legacy code, list
  `temp_results_PMIC/bd71847/`; expect `generated_dts_default.dts` and
  `generated_dts_ramprate2.dts`. If the names differ, only the file name
  mapping in C3b changes.
- **Q7** Bisect (phase E): the questions Q7a-Q7c are in section 8.4.

---------------------------------------------------------------------------

## 4. Step-by-step TODO

### Implementation status (read this first)

Phases A-E and retention are implemented in small local commits (see
`git log`), all behind `ENABLE_DASHBOARD_PUBLISH = False`. Nothing could be run
on a real Buildbot/labgrid/board setup during development: the worker-side
code has unit and local-bare-repository tests (`Test_Worker/tests/dashboard_selftest`),
the Buildbot step definitions were only syntax-checked and reviewed. Tick the
boxes below only after the real-system checks (T5, E8) have passed. Where the
implementation differs from the step text below, the implementation is the truth:

- One `tests.jsonl` in the work folder (the conftest hook appends to it)
  instead of one file per lg-log directory (C1-C3).
- Build/boot/kunit stages are derived at publish time from the main build's
  properties and the test records; there are no separate B2/B3 steps.
- `dash_component` snapshots a product's files before `finalize_product`
  moves them, instead of reading the live folders at publish time (B4/B5).
- If the kernel commit cannot be resolved at `dash_init`, the run is still
  published with `commit: null` (the format allows it); the older text that
  says such a run must not be published no longer applies.
- `Test_Linux` is in `DASHBOARD_STREAMS`; check that the dashboard's
  `site-config.json` stream list handles it.
- Bisect (E): the `running` state is not recorded, the run gets its bisect
  entry when the chain ends (`success`, `cannot_start`, `failed`). A bisect
  whose chain dies stays without an entry.
- Retention (D4): `prune.py` is run by `dash_publish` at most once a day
  (stamp `/tmp/rohm_linux_driver_tests/dashboard_last_prune`), not by a
  separate step or cron.


Order matters; each numbered step is small enough for its own commit. Steps
marked (P) are on the worker/pytest side, (M) are buildbot master config.

### Phase A: preparation and the new module

- [ ] **A1** Config (M): in `configs/test_config.py` add
      `ENABLE_DASHBOARD_PUBLISH = False`, `DASHBOARD_REPO_DIR` (absolute path
      of the clone, default as decided above), `DASHBOARD_STREAMS`
      (builder name -> `kernel.source` map). All builders in the map publish
      except `linux_fast_test`, which must be left out, as in the legacy
      `publish_results_git`; the new publish step is added in the same place as
      the legacy one (inside `if not config.ENABLE_LOCALHOST:`) and uses the
      same `doStepIf_git_push` condition. `test_config.py` is where all other switches live
      (`ENABLE_RESULT_PUBLISH` etc.). Do not hard-code the repository URL or
      branch anywhere: read them from `test-web/config/project.json` in the
      clone.
- [ ] **A2** Clone (setup, once, on the buildbot machine): clone
      `git@github.com:M-Vaittin/test-web.git` (branch `main`) into
      `DASHBOARD_REPO_DIR`. Give the buildbot user a write credential (deploy
      key with write access to that one repository). Document the commands in
      `buildbot_doc.txt`.
- [ ] **A3** New module (P): `Test_Worker/tests/dashboard_report.py`. Plain
      Python 3, standard library only, imports `resultwriter` by adding
      `<DASHBOARD_REPO_DIR>/tools` to `sys.path` (so the format library is not
      copied into this repository and cannot drift). It owns:
      - the working folder `/tmp/rohm_linux_driver_tests/dashboard/` (events,
        copies of files to publish);
      - small functions `init_run`, `record_stage`, `record_kunit`,
        `record_component`, `assemble_and_publish` that the new
        `report_janitor.py` subcommands call (A4);
      - all error handling: **any exception must be caught, logged to a file
        and turn into exit code 0** so a reporting bug never fails or
        changes the result of a test build (the dashboard step must not set
        any buildbot property that the test logic reads).
- [ ] **A4** `report_janitor.py`: add subcommands that delegate to
      `dashboard_report` (all no-ops when run with the flag disabled; the
      flag is evaluated on the master, so use `doStepIf` in section B):
      `dash_init`, `dash_stage`, `dash_component`, `dash_publish`.
      `report_janitor.py` already re-exports a flat argv-based interface; keep
      that style. Keep every legacy subcommand unchanged.

### Phase B: capture run information (buildbot steps, behind the flag)

Add a helper in `factory_helpers.py`, e.g. `dashboard_enabled(step)`
(`config.ENABLE_DASHBOARD_PUBLISH and not git_bisecting and builder is in
DASHBOARD_STREAMS`) and use it in every `doStepIf`. New steps must use
`hideStepIf=skipped` like the other helper steps so the web UI stays clean.

- [ ] **B1** Run initialization (M): right after "Initialize test report" in
      `factory_linux_build.initialize_test_report`, add a step calling
      `dash_init <builder> <commit-description> <revision> <branch>`. It
      records `started_at` (UTC, now), kernel info, wipes
      `/tmp/rohm_linux_driver_tests/dashboard/` and `.../tests_*.jsonl`.
- [x] **B6** Base device tree (done, commit `b66439fd8`): the legacy "Convert
      BeagleBone .dtb to .dts" step no longer runs after a failed kernel or
      dtc build. Remaining for the collector (part of B4/D1): copy
      `temp_results/converted_am335x-boneblack.dtb.dts` to
      `artifacts/board.dts.txt` and set `artifacts.dts`; if the file is
      missing, `artifacts.dts` is `None`.
- [ ] **B2** Build stage (M): after `build_kernel_arm32`, overlay merger and
      chipselect dtbo steps, add `dash_stage build ...` using the existing
      properties `kernel_build_failed`, `overlay_merger_build_failed`,
      `chipselect_spi0_dtbo_build_failed`. Copy `temp_results/kernel.config`.
      Failure text stays in `summary.txt` (already written by
      `kernel_error_report` etc.) and in the stage `details` (first line).
- [ ] **B3** Sanity checks (M): at the end of `sanity_checks`, add
      `dash_stage boot` (from `sanitycheck_login_failed` / `..._tried`) and
      `dash_kunit` records for the two KUnit tests (extract from the
      `extract_kunit_test_error` results; the properties `preparation_step_failed`
      and the doStepIf conditions tell run / not run). Copy the
      `sanitychecks_UART_LOG` file (after `finalize_sanitychecks`).
- [ ] **B4** Per-product records (M): in `factory_helpers.finalize_product`
      (already runs per product in each factory, with `product`,
      `result_dir` and `<product>_do_steps`), add a step before it that calls
      `dash_component <category> <product> ...` with: category
      (`pmic`/`sensor`/`addac`), whether the product was skipped by `check_tag`
      (-> not applicable), whether the login failed, whether the dts build
      failed (and the dts error text), `<product>_do_steps`, and the names of
      files to collect, including every generated dts it can find (default and
      `dts_tests` variants) and the build result of each. Must also run for products that were skipped, so every
      product is listed.
      Use the same `doStepIf` pattern as `finalize_product` but without the
      version gate, because skipped products must be reported as
      `not_applicable`. **Check**: the legacy `finalize_product` is also gated
      on `check_tag`, so the new step needs its own, more permissive,
      condition (only `git_bisecting == 'True'` stops it).
- [ ] **B5** Make sure per-product files are copied before they are moved or
      deleted: `report_janitor.py finalize_product` renames
      `temp_results.txt` and `console_main`. The dashboard collector must read
      the renamed files (`<product>_results.txt`, `<product>_UART_LOG`) after
      the rename, or the new step must run after `finalize_product`.

### Phase C: per-test results (pytest side)

- [ ] **C1** (P) Add a hook to `Test_Worker/tests/driver_tests/conftest.py`
      using `pytest_runtest_logreport(report)`: for `report.when == "call"`
      (and setup/teardown failures), append one JSON line
      `{"nodeid", "product", "test", "dts", "outcome", "duration", "failure_text"}`
      (`dts` = the `--dts` option value, or `default` when absent; the
      dashboard shows it as the device tree of the test)
      to `<lg-log dir>/dashboard_tests.jsonl`. The lg-log directory is the
      `--lg-log` option that every factory step already passes
      (`/tmp/rohm_linux_driver_tests/temp_results_{PMIC,sensor,ADDAC}/`,
      `temp_results/` for the sanity checks and dts tests, see
      `GenerateStagesCommand.run`). The hook must work when `--lg-log` is
      absent (do nothing), when pytest is run by hand, and must catch all
      exceptions. Outcomes: passed -> `pass`, failed -> `fail`, skipped ->
      `skip`.
- [ ] **C2** (P) Determine `product` and `test` from the node id
      (`<product>/test_NNN_name.py::test_NNN_name`, or
      `<product>/dts/<dts>/test_..` when `--dts` is given). The test id in the
      dashboard is `test_NNN_name` for default tests and
      `dts/<dts>/test_NNN_name` for dts tests.
- [ ] **C3** (P) Problem to solve: dts-test steps write to
      `temp_results/` (the generic folder, `GenerateStagesCommand` for
      `test_type == "dts"`), not to the category folder, and the legacy flow
      loses them for the category copy. The hook output for dts tests must end
      up with the right product. Because the hook records `product` and
      `dts` itself, the collector (`dash_component`) reads both
      `dashboard_tests.jsonl` files and filters by product. Verify this on the
      real system.
- [ ] **C3b** (M) Device tree collection in `dash_component`, **for every
      product, passing or failing**. The legacy "Collect <dts>.dts" step used
      to copy the dts into the result folder only after a failure
      (`doStepIf_collect_dts`); this was fixed in the legacy code (commit
      `3c585bb39`): it now also runs for passing products, once per test group
      (default and each dts variant), and a missing file cannot fail the
      build. The collector reads the files from the result folder
      `/tmp/rohm_linux_driver_tests/temp_results_<CAT>/<product>/`
      (`generated_dts_<dts>.dts` for PMICs, `<product>_test.dts` for sensors
      and ADDACs) and copies them to
      `categories/<cat>/<product>/dts/<id>.dts.txt`. Verify on the real system
      that passing runs now have the files, and where the variant dts of a
      dts-test ends up (Q3).
      **The dts is produced as part of the tests**: if the step producing it
      failed or never ran (for example a dts build failure or a skipped
      test group), the file does not exist. Then: add the `devicetrees[]`
      entry with `file: None`; `build_status: "fail"` when
      `<product>_dts_fail` is set, else `"unknown"`; and do not invent a file.
      Build `devicetrees[]` and set each test's `devicetree` from the jsonl
      `dts` value. Every `dts` value in the jsonl must have a matching
      `devicetrees[]` entry, otherwise `validate.py` fails the run. Not-run
      dts tests (C5) take their device tree id from their folder name.
- [ ] **C3c** (M) UART log and dmesg in `dash_component`: for every component
      copy `<product>_UART_LOG` to `uart.log.txt` through `truncate_log` and
      set `log` (`None` when the file does not exist, e.g. login failure
      before any log). Only when the component status is `fail`, also copy
      `dmesg.txt` (present only when the legacy "Collect dmesg" step ran, i.e.
      once per product after its first failed test file, and not after
      login/dts-build failures) to `categories/<cat>/<product>/dmesg.txt`
      through `truncate_log` and set `dmesg`; otherwise leave `dmesg` `None`.
      Per-test failure logs (C4) are written only for failing tests anyway.
      No change to the legacy dmesg collection is needed.
- [ ] **C4** (P) When the legacy `test_util.check_result` writes a failure
      description to `temp_results.txt` (the long text blocks plus
      `test_info` help text), keep that: it becomes `results.txt`. In
      addition, the failure text of the pytest report goes to
      `<test_id>.log.txt` (one file per failed test). Do not change the
      legacy assertion functions.
- [ ] **C5** (P) Tests that were never executed (skipped by `do_steps == False`)
      cannot appear in the jsonl: the collector adds them as `not_run` by
      listing the product's test files (same filtering as
      `driver_tests/generate_steps.py`; reuse its code by moving the
      directory-listing part into a helper both can import, not by
      copy-paste).

### Phase D: assemble, validate, publish

- [ ] **D1** (M) New step in `factory_linux_build.py`, after
      `get_factory_properties` / `set_factory_result_properties` and before the
      legacy `publish_results_git` calls (so both coexist): run
      `python3 report_janitor.py dash_publish <builder> ...` in
      `../../Test_Worker/tests`. Guard with `dashboard_enabled`. Do not add it
      inside the bisect-only (`git_bisecting == 'True'`) builds.
- [ ] **D2** (P) `dashboard_report.assemble_and_publish`:
      1. read everything collected in `/tmp/rohm_linux_driver_tests/dashboard/`
         and the two `dashboard_tests.jsonl` files;
      2. build the `spec` (see `test-web/tools/fake_data.py:build_run` for the
         shape) and the `files` map (relative path -> content, apply the
         `truncate_log` for UART logs and dmesg);
      3. `git pull --rebase origin <branch>` in the clone first (retrying
         when another build is publishing; use a lock file, e.g.
         `fcntl.flock` on a file in the dashboard folder, so two builders
         finishing at the same time are serialised);
      4. `build_manifest`, `write_run(<clone>/<data_dir>, ...)`,
         `rebuild_index(...)`;
      5. run `tools/validate.py <data_dir> --expect real` (import the
         `validate` function; do not push when it reports errors, keep the
         generated folder in `/tmp/rohm_linux_driver_tests/dashboard/failed/`
         and write the errors to a log);
      6. `git add <data_dir>`, `git commit -m "Results: <run_id>"`,
         `git push origin <branch>`; on a rejected push: pull --rebase
         (regenerate `runs-index.json` with `rebuild_index` instead of
         merging it, then `git add` it), retry a few times;
      7. read repository URL, branch and folders from
         `<clone>/config/project.json`.
- [ ] **D3** (P) Crash safety: if the build failed early (kernel build failure,
      sanity check failure, no tests ran) the run must still be published with
      `fail`/`not_run`/`unknown` statuses, never skipped. If collecting data
      itself fails, publish a minimal manifest with `unknown` statuses and a
      `failure_summary` saying the producer failed, rather than nothing.
- [ ] **D4** (M) Retention: add a periodic step (or cron) that runs
      `test-web/tools/prune.py <data_dir> --apply`, validates, commits and
      pushes. Do not run it from every build. Replace the 30-day
      `rm_old_results` thinking: the new retention is in
      `test-web/docs/data-format.md` (logs 90 days, failed runs 180 days,
      manifests forever).
- [ ] **D5** (M) After the first successful run: set `default_dataset` to
      `real` in `test-web/site/site-config.json` (a change in the dashboard
      repository, not here).

---------------------------------------------------------------------------

## 5. Details that are easy to get wrong

- Timestamps: the legacy `timestamp` is local time (`datetime.now()`); the
  dashboard needs UTC `YYYY-MM-DDTHH:MM:SSZ`. Keep the legacy value for the
  old results, compute a separate UTC value for the new data.
- `run_id` must equal the folder name and may only contain letters, digits,
  `_`, `.`, `-`. Builder names like `linux_stable_linux-6_18_y` are fine.
- Every referenced file must exist in the run folder, or `validate.py` (and
  the GitHub deploy workflow) fails; this is intended. A log that cannot be
  produced is `null` in the spec, not a missing file.
- `failure_kind` is set only on whole-component failures (login, build, dts).
  A normal failing test is `status: "fail"` on the test, no failure kind.
- The run fails if any test failed, any stage failed, or any component had an
  infrastructure failure. There is no "known issue" filtering yet.
- File names in the run folder must end in `.txt` for readable text (see the
  producer guide).
- Several legacy log files are large (`console_main` UART logs, full dmesg).
  Apply `resultwriter.truncate_log` before writing (decided size rule: first
  200 KB + last 1 MB). Check real sizes on the first runs and adjust the two
  numbers if the repository grows too fast.
- Do not push from the test code with a tool that needs interaction. The push
  must use the deploy key and fail fast (set a timeout) so a git problem
  cannot hang the builder.

---------------------------------------------------------------------------

## 6. Mapping of legacy results to the new files

| Legacy file (per category folder) | New location |
|-----------------------------------|--------------|
| `summary.txt` (run-wide text, also repeated per category) | `summary.txt` (once) |
| `<product>/<product>_results.txt` | `categories/<cat>/<product>/results.txt` |
| `<product>/<product>_UART_LOG` | `categories/<cat>/<product>/uart.log.txt` (every component) |
| `<product>/dmesg.txt` | `categories/<cat>/<product>/dmesg.txt` and component `dmesg` (failed components only; the legacy file only exists after a failure) |
| `<product>/*.dts` (every generated dts) | `categories/<cat>/<product>/dts/<id>.dts.txt`, listed in the component's `devicetrees[]`; each test's `devicetree` is its id |
| `kernel.config` | `artifacts/kernel.config.txt` |
| `sanitychecks_UART_LOG` | `artifacts/sanity.log.txt` |
| `kunit_<name>_result.txt`, `full_kunit_dmesg.txt` | include in `summary.txt`; keep a copy as `artifacts/kunit_<name>.txt` if desired |
| `converted_am335x-boneblack.dtb.dts` | `artifacts/board.dts.txt` (always, when the kernel was built; see "Base device tree") |
| folder suffix `_PASSED` / `_FAILED` | dropped (status in the manifest) |

See also `test-web/docs/legacy-mapping.md`.

---------------------------------------------------------------------------

## 7. Tests that can be done on a development machine

Neither buildbot, labgrid nor targets are available there, so test the parts
that do not need them:

- [ ] **T1** Unit-test `dashboard_report.py` with fabricated input: a fake
      `/tmp/rohm_linux_driver_tests/dashboard` tree and fake
      `dashboard_tests.jsonl` files (pass, fail, not run, not applicable,
      infrastructure failure, build failure, a product with `default` plus a
      variant device tree, a failed variant dts build, a jsonl `dts` value with
      no dts file). Write into a scratch copy of
      the dashboard clone and run `test-web/tools/validate.py --expect real`.
- [ ] **T2** Test the conftest hook with plain `pytest` on a tiny scratch test
      folder (no labgrid): check the jsonl content for pass, fail, skip,
      import error, and with and without `--lg-log`.
- [ ] **T3** Run the publish function against a local bare git repository
      instead of GitHub (`git init --bare`) to test pull --rebase, index
      regeneration after a conflict, lock handling, push failure handling.
- [ ] **T4** Python syntax / import check of every modified file
      (`python3 -m py_compile`). `master.cfg` and the `configs/*.py` cannot be
      imported without buildbot; review those changes by reading and, when
      possible, with a stub of `buildbot.plugins` (`util`, `steps`) that only
      records the added steps, to catch typos in property names.
- [ ] **T5** First real run on the buildbot machine with
      `ENABLE_DASHBOARD_PUBLISH = True` but the clone pointing to a scratch
      branch or a fork (set in `test-web/config/project.json` in the clone
      only), compare the generated site with the legacy result folder of the
      same build, then switch to `main`.

---------------------------------------------------------------------------

## 8. Phase E: bisect results (after the first version works)

Decisions (user): the run is published at once and the bisect result is added
later (no holding of the publish); scope is `any_failure` as today, because the
tests depend on each other and running only the failed test would not work;
confidence stays `unverified`. Keep the change small: no change to how bisect
decides, only to where its result goes.

### 8.1 Facts from the code

- Bisect is enabled by `ENABLE_GIT_BISECT` and runs inside the main builder
  after the test factories (`git_bisect`, added before the publish step).
  The main build runs `git bisect start/good/bad`; the `extract_git_bisect_output`
  function sets `git_bisect_state`: `running`, `cannot_start` (no good/bad
  commit, e.g. no good commit saved yet), `failed` (git error or unknown
  output) or `success`.
- If the state is `running`, `Trigger` starts a new build of the same builder
  with `git_bisecting='True'` (no `waitForFinish`, priority 10) and the main
  build goes on, so the main build **publishes while the bisect is still
  running**. Each sub-build builds and tests one commit, answers `git bisect
  good/bad` and triggers the next one, carrying the properties along through
  `set_properties` (`timestamp`, `timestamped_dir`, ...). Sub-builds skip
  `initialize_test_report`, `get_timestamp`, `finalize_product`, dmesg/dts
  collection and publishing.
- The last sub-build (state `success`) and the main build (state
  `cannot_start`/`failed`) run `report_janitor.py bisect_result`, which only
  appends the `git bisect` text to the old
  `test-results/<branch>/<timestamp>_<builder>/summary.txt`. The good commit
  comes from `bisect_good_commits.py` (written by `bisect_good_commit.py` when
  a run passes all tests); for linux-next the good side is the `stable` branch.
- Seen while reading, **not** fixed in this work: the non-next trigger and
  start conditions ignore `addac_single_test_failed` (the next variant has
  it) and the non-next report is written for PMIC and Sensor only.

### 8.2 Target

The run is published as before. In its manifest `bisects` has one entry:

| situation at publish time | entry |
|---|---|
| bisect not enabled / run passed / sub-build | `bisects: []` |
| `git_bisect_state == 'running'` | `status: running`, `scope: any_failure`, `bad_ref` = the tested revision, `last_good_commit` = the saved good commit (full SHA), `good_ref` = branch name or `next/stable` |
| `cannot_start` | `status: inconclusive`, `note` = reason (for example "no known good commit") |
| `failed` | `status: failed`, output saved |

When the last sub-build ends, the same entry is updated in place: `success` ->
`found` with `first_bad_commit`, `commit_title`, `commit_author`,
`commit_date` and `log: artifacts/bisect.txt` (the whole `git bisect` output);
`failed`/`cannot_start` -> `failed`/`inconclusive`. The dashboard already
renders this (Bisect section, "suspected commit", and the index flags a stream
whose consecutive runs point at the same commit); the text there already says
the result can be wrong.

### 8.3 Steps

- [x] **E1** test-web (done): `resultwriter.set_bisect(...)`,
      `resultwriter.parse_git_bisect_output(text)` and the command
      `test-web/tools/set_bisect.py DATA_ROOT RUN_ID --state <git_bisect_state>
      --output-file F [--good-sha ...] [--good-ref ...] [--bad-ref ...] [--note ...]`.
      It stores `artifacts/bisect.txt`, updates the manifest entry in place
      and rebuilds the index; it does not commit. The overview's "same suspect
      commit as previous run" marking is unchanged.
- [ ] **E2** `dashboard_publisher.py` (phase A module): add the command
      `bisect-result <stream> <run_id> <state> <output-file>` that takes the
      lock (E3), pulls, runs `set_bisect.py`, validates, commits and pushes.
      Parsing is already done by test-web (E1); a `success` whose output names
      no commit is stored as `failed` there.
- [ ] **E3** Locking: `publish_run` and `bisect-result` both modify and push the
      same clone, and a bisect finishes at an arbitrary time while a normal
      build may publish. Take an exclusive `fcntl.flock` on a lock file next
      to the clone for the whole "pull --rebase, write, validate, commit, push"
      sequence in both commands. (Both run on the same host, see section 2.)
- [ ] **E4** Main build, publish step (phase D): build the `bisects` entry from
      the table in 8.2 using `git_bisect_state` and the properties below.
      Missing good commit -> `inconclusive`.
- [ ] **E5** `git_bisect()` in `factory_linux_build.py`, both variants: add
      the properties `dashboard_run_id`, `dashboard_stream`, `bisect_bad_sha`
      and `bisect_good_sha` to the `Trigger` `set_properties` so every
      sub-build can address the run. `bisect_bad_sha` is `git rev-parse HEAD`
      of the main build (before `git bisect start`; this is the same value as
      `revision`, Q1). `bisect_good_sha` is `git rev-parse <good_commit>`
      (linux-next: `git rev-parse stable`), so a name or abbreviated value is
      always turned into a full SHA.
- [ ] **E6** Add a step after the existing `Report git bisect results`: run
      `dashboard_publisher.py bisect-result ...` with the same `doStepIf`
      (`doStepIf_git_bisect_report` / `_next`), only when
      `ENABLE_DASHBOARD_PUBLISH`, and with `flunkOnFailure=False`. Pass the
      `git_bisect_output` through a file, not a command line argument (it is
      long). Check that the lock (E3) makes it safe against a parallel publish.
- [ ] **E7** Tests on a development machine (no boards needed): feed saved
      `git bisect` outputs (success, cannot_start, failed) to the parser;
      run `set_bisect` on sample data and the validator; run two processes
      that take the lock at the same time on a temporary clone.
- [ ] **E8** Real system check (Q7a below), then a real bisect on a deliberately
      broken commit in `Test_Linux`.

### 8.4 Questions to verify on the real system (before E4/E5)

- Resolved, **Q7a**: `ENABLE_GIT_BISECT` is on in production.
  `bisect_good_commits.py` is rewritten whenever a build passes everything
  (`save_good_commit`), and only one build per release runs at a time, so the
  saved good commit of a running build is the last passing build of that
  release. The saved value is used as `last_good_commit`; E5 still converts it
  with `git rev-parse` to a full SHA. If a stream has never passed, there is no
  entry: the bisect is `cannot_start` and the dashboard shows it as
  `inconclusive` ("no known good commit").
- Resolved, **Q7b**: every bisect sub-build runs the same full set of tests as
  the failing build did. A bisect therefore takes (number of steps) x (one full
  build + test cycle), so the entry stays `running` for hours; this is why the
  run is published first.
- Resolved, **Q7c** (keep the existing logic, no change): the bisect schedulers
  have priority 10, the normal schedulers 0 (default), so within one builder
  a queued bisect build is started before a queued normal build. The next
  sub-build is queued while the current one is still running, so a normal
  build of the same builder cannot slip in between, and one bisect chain
  finishes before the next normal build of that builder starts. Therefore
  the properties in E5 (run id, good/bad SHA) belong to one chain at a time
  for each builder. Observations from `master.cfg`, to be **verified** on the
  real system, no change planned:
  - `Linux_Worker` has `max_builds=1`, so only one main build runs at a time
    over all builders. The priority only orders requests inside one builder.
    Buildbot's default builder ordering is by the age of the oldest queued
    request, so a build of another builder that was queued earlier may run
    between two bisect steps. That does not disturb the bisect (each builder
    has its own `build` directory and its own `git bisect` state), it only
    makes the bisect slower.
  - The test builders (`PMIC_tests`, `Sensor_tests`, `ADDAC_tests`, priority 5)
    are triggered with `waitForFinish` by whichever main build is running, and
    the main build is exclusive (above), so test runs of bisect and normal
    builds do not overlap on the boards.
- Known limitation, documented only: if a sub-build is stopped, crashes, or
  Buildbot is restarted in the middle of a chain, no later sub-build reports
  the result and the dashboard entry stays `running` forever. Possible later
  improvement (not planned now): show a `running` entry older than some days
  as "no result" on the dashboard, or have the next build of the same builder
  mark it `failed`.

### 8.5 Further development (not part of Phase E)

- Require that the same test fails during the bisect (compare per-test
  results of each sub-build against the failing test of the original run), so
  that two independent problems do not disturb the result. Needs the per-test
  results of phase C in the sub-builds and a "good only if the target test
  passes" rule. Then `scope: "test"` with `targets`.
- Running only the failing test is **not** possible without test dependency
  information (later tests need earlier ones to have run).
- `confidence: "reproduced"`: after `success`, build and test the found commit
  and its parent. Costs two extra build+test cycles per bisect.

---------------------------------------------------------------------------

## 9. Definition of done for the first version

- [ ] With `ENABLE_DASHBOARD_PUBLISH = False` the buildbot behaviour and the
      legacy results are exactly as before (verify by diff of a complete run).
- [ ] With the flag on, a complete build pushes exactly one run folder and an
      updated `runs-index.json`; `validate.py --expect real` is clean; the
      "Deploy dashboard to Pages" workflow succeeds; the run page lists every
      configured product with correct statuses and per-test results.
- [ ] Every run with a built kernel has `artifacts.dts` set (base device tree
      of that kernel); a failed kernel or dtc build has `None`. (Stale-tree
      protection is in the legacy code, commit `b66439fd8`.)
- [ ] Every component page lists all device trees used (default and variants)
      with working source links, and every test is shown under the device tree
      it ran with (compare against the `--dts` options in the buildbot log).
- [ ] A failed kernel build, a failed sanity-check login and a failing test
      each produce a published run showing the right failure reason.
- [ ] A reporting error (bad file, git failure) never changes a build result
      and is visible in a log.
- [ ] `buildbot_doc.txt` states that the master and `Test_Worker` must run on
      the same host with a shared `/tmp`, and describes the new flag, the clone, the deploy key and
      the troubleshooting steps (where the failed-run folders and error logs
      are, how to re-publish).

---------------------------------------------------------------------------

## 10. Known limitations of this plan

- Assumes master and `Test_Worker` share the same host and `/tmp` (decided
  by the owner; must stay documented in `buildbot_doc.txt`). Otherwise per-category data would have to be uploaded with
  `FileUpload` / properties.
- Everything was derived by reading the code; nothing was executed. Phase B/C
  hook points (property names, step order) must be confirmed against a real
  build log before the steps are finalized.
- The single `report` / `log` per component limits what the dashboard can link
  (Q4); other extra files are stored but not linked unless the dashboard is
  extended. Device trees are the exception (`devicetrees[]`).
