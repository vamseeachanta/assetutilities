# Changelog

All notable changes to the AssetUtilities project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

<!-- New entries go under [Unreleased]; cutting a release is described in docs/releasing.md -->

## [Unreleased]

### S-N curves: one helper for every single- and two-slope curve

- `calculations.sn_curve.sn_cycles_to_failure` gives cycles to failure on a one- or two-slope
  curve (DNV-RP-C203, October 2011, section 2.4.4). `scr_fatigue.fatigue_damage_tdz`,
  `scr_fatigue.scr_sn_fatigue_life`, `tlp_well_system.wellhead_fatigue_accumulation`,
  `wellhead_fatigue.sn_cycles_to_failure` and the `riser_viv` D-curve all call it (#290).
  Results for valid inputs are unchanged; tests pin the values computed before the change.
- **Behaviour change.** A zero, negative or non-finite stress range, or a non-positive A or m,
  raises `ValueError` naming the argument. A zero stress range raised `ZeroDivisionError` and a
  negative one gave negative damage.
- The DNV-RP-C203 D-curve rows (Tables 2-1 and 2-2) agree with digitalmodel
  `fatigue/c203_sn_tables.py` on main of 19 Dec 2026. Two test fixtures were labelled as published
  curves they are not (an SCR fixture as the D-curve in seawater with cathodic protection, a TLP
  fixture as API X); both are now labelled synthetic.

### Drilling riser integrity: invalid inputs are refused, each formula states its basis

- The functions of `calculations.drilling_riser_integrity` raise `ValueError` naming the argument for
  negative or non-finite inputs, zero diameter, wall, area, modulus, yield or allowable, a wall of half
  the diameter or more, a Poisson ratio outside 0 to 0.5 and a safety factor below 1 (#274).
- Behaviour changes: compression or a negative moment gave a low utilization and is now refused; a zero
  divisor raised `ZeroDivisionError` and now raises `ValueError`. Results for valid inputs are unchanged.
- `minimum_top_tension` documents its load case: a suspended riser carrying the LMRP or BOP stack. It is
  not the API RP 16Q minimum for a connected riser.

### common and workflow_api: catch-all handlers catch only the errors they expect

- **Behaviour change.** Ten `except Exception:` handlers in `common/` and `workflow_api/` now catch
  only the error each one expects; any other error is raised (#280). `data_reader` and `transform`
  catch `ValueError` (and `TypeError` for coordinates), the plot save retries at 100 dpi only on
  `ValueError` or `MemoryError`, the MSSQL driver fallback only on `SQLAlchemyError`, and
  `code_version` only on a missing package, a missing git or a git timeout.
- The two per-table database survey loops still continue past a failed table, by design, and now
  log the error with its traceback. The column survey's failure message no longer raises
  `AttributeError` when `self.analysis` is unset.
- `tests/unit/test_narrow_exception_handlers.py` pins that no unnamed catch-all handler in either
  package discards its error. The six `agent_os/` handlers are left for a second PR.

### Engine: every advertised basename is checked for a reachable runner

- `tests/unit/test_engine_registry_reachability.py` imports the handler each registered runner
  names in `run()` and checks the method it calls; a missing module, class or method fails the test
  with the basename (#279). All 17 registered basenames pass on `main`.

### Seawater functions: inputs outside 0 to 40 °C or 0 to 42 g/kg are refused

- **Behaviour change.** `seawater_density`, `seawater_dynamic_viscosity` and
  `seawater_kinematic_viscosity` raise `ValueError` naming the argument; they extrapolated before.
  Results inside the range are unchanged (#275).
- All three are tested at 12 points of ITTC 7.5-02-01-03 (2011), Tables 3 and 4. They agree within
  0.06 kg/m3 for density (practical salinity) and 0.1 % for viscosity.

### Gas energy units: MCF and SCF move to EIA's current heat content (+0.8 %)

- **Results change.** `MCF`, `SCF`, `MMCF`, `BCF` and `TCF` now use 1,036 Btu per cubic foot, in
  place of 1,028. Gas volumes converted to energy or BOE rise by 0.78 %; energy converted to gas
  volume falls by 0.77 %. 1 MCF is now 1.036 MMBTU and 0.17862 BOE (was 1.028 and 0.17724).
  Conversions between gas units, and between units that are not gas, are unchanged (#277).
- Source: US EIA, Monthly Energy Review, September 2026, Table A4, 2025 (preliminary), dry
  production and total consumption. The former 1,028 is the table's value for 2006.
- To reproduce earlier results, convert from the volume with an explicit 1,028 Btu/cf.
- The source of every custom energy unit is recorded in `units/registry.py`, with a test of each
  published factor and a round trip.

### Life-cycle cost: invalid inputs are refused

- `net_present_value`, `levelized_cost` and `annual_equivalent_cost` raise `ValueError` naming the
  argument for an empty or non-finite stream, streams of different length, a discount rate of -1 or
  below, a zero discounted output and a life below one year (#273).
- Behaviour changes: an empty cost list gave 0 and is now refused; a zero discounted output raised
  `ZeroDivisionError` and now raises `ValueError`; `annual_equivalent_cost` at a zero rate raised
  `ZeroDivisionError` and now returns `npv / life_years`, the limit of the formula.

### `riser_viv_screen` MCP adapter

- New `calculations.riser_viv_mcp.mcp_tool(payload)`: Strouhal shedding frequency, reduced
  velocity and the 4 <= Vr <= 8 lock-in check for one riser mode, from current speed, outside
  diameter, natural frequency and Strouhal number; out-of-range input is refused with the field
  name. Fixture `tests/fixtures/mcp/riser_viv_screen.json` (#287).
- The cross-flow amplitude A/D is returned as `null` with the reason: the peak correlation in
  `viv_amplitude_response` (attributed to Vandiver 1993, Eq. 9) and its Gaussian envelope have no
  traced published source. The library function is unchanged.

### Seawater viscosity: Sharqawy et al. (2010) salinity correction; `seawater_properties` MCP adapter

- `seawater_dynamic_viscosity` now applies the Sharqawy, Lienhard and Zubair (2010) Eq. (22)
  salinity correction. The former factor `1 + 0.001270 S` returned 1.1883e-3 Pa s at 15 degC and
  35 g/kg, which is the ITTC 7.5-02-01-03 kinematic viscosity number read as a dynamic viscosity.
- Effect: seawater dynamic and kinematic viscosity rise by 2.7 % at 15 degC, 35 g/kg; kinematic
  viscosity there is 1.1890e-6 m2/s against the ITTC table value 1.1883e-6 m2/s (+0.06 %).
  Fresh-water values change by less than 0.01 % (pure-water coefficients at full precision).
- New `constants.seawater_mcp.mcp_tool(payload)`: density, dynamic and kinematic viscosity from
  temperature (0 to 40 degC) and salinity (0 to 42 g/kg); out-of-range input is refused with the
  field name. Fixture `tests/fixtures/mcp/seawater_properties.json` (#285).

### `unit_convert` MCP adapter

- New `units.unit_convert_mcp.mcp_tool(payload)`: converts a value between two unit strings and
  returns the canonical unit names with the definition and published source of each custom unit
  (BOE, MCF, SCF, MMCF, BCF, TCF, MMBTU, therm, TOE). Registry factors are unchanged (#286).
- `bbl` is the 42 US gallon oil barrel here (31.5 gallons in pint). `MBTU`, `MBOE`, `MSCF` and
  `Mbbl` are refused as ambiguous, and so is `Hz` to `rad/s`. Fixture
  `tests/fixtures/mcp/unit_convert.json`.

### Casing collapse: API 5C3 factor equations; `casing_rating` MCP adapter

- `collapse_pressure_rating` now takes the collapse factors A, B, C, F, G and the D/t regime
  boundaries from the API 5C3 empirical functions of yield strength (`collapse_factors`), in place
  of nearest-grade lookup tables and a 0.45 plastic/transitional split. At 80,000 psi the
  functions give the tabulated A = 3.071, B = 0.0667, C = 1955, F = 1.998, G = 0.0434 and
  boundaries 13.38, 22.47, 31.02. Collapse is now continuous across the regime boundaries (#284).
- Effect: results change for yield strengths other than the five former table grades and for
  D/t near a boundary; for example the 80 ksi transitional/elastic boundary moves from 32.05 to
  31.02, and the 55 ksi transitional factors are no longer those of 110 ksi.
- New `collapse_regime(pipe)` and `casing_pipe_mcp.mcp_tool(payload)`: JSON in, JSON out, with
  units, method and reference in every result. Fixture `tests/fixtures/mcp/casing_rating.json`.

### YAML output: anchors are no longer turned off for the whole program

- Importing `assetutilities.common.saveData` (or `yml_utilities`, which imports it) no longer
  changes `yaml.safe_dump` and `yaml.SafeDumper` everywhere. Before, the module set
  `ignore_aliases` on `yaml.SafeDumper` itself, so an object used twice was written in full
  instead of as an anchor (`&id001`) and alias (`*id001`), depending on import order (#250).
- Effect: a program that calls `yaml.safe_dump` itself and writes the same list or mapping
  twice now gets an anchor and an alias again, which is the PyYAML default. Both forms load to
  the same data in a YAML reader that supports anchors. A program whose output goes to a
  reader without anchor support should pass a dumper without aliases, for example
  `Dumper=assetutilities.common.saveData.NoAliasDumper`.
- `saveDataYaml(..., "NonAlias")` and `saveDataYaml(..., "OrderedDumper")` write the same
  files as before: both use the new `NoAliasDumper` subclass. `noalias_dumper` stays as a name
  for it.
- digitalmodel pins assetutilities to tag v0.2.1 and is not affected until it moves to a
  release with this change. Its `yaml.safe_dump` calls whose files go to other programs should
  get a dumper without aliases first (#250, steps 2 and 3).

### Units

- `TrackedQuantity`: `2 * q`, `2 / q`, `-q`, `abs(q)`, `q ** 2`, `sum([...])` and the order
  comparisons work. New values add a step to the history. Before, all of them raised
  `TypeError` (#259).
- `TrackedQuantity`: `==` compares the value with its unit, so 1 m equals 100 cm. Before, it
  was true only for the same object. The class no longer has a hash, so it cannot be a
  dictionary key (#259).
- A pint quantity on the left of a `TrackedQuantity` gives a `TrackedQuantity` (#259).

### Shared modules

- `simpsons` raises `ValueError` for unevenly spaced points. Before, it returned a wrong
  integral.
- `table_interp_1d` returns NaN for NaN. Before, it returned the last table value.
- `TrackedQuantity.is_compatible` and `check_dimensions` read a unit name with the registry
  of the quantity. Before, a unit defined only in a custom registry was unknown.
- `run_workflow(cfg=...)` works without the workflow registry file. Before, every run in an
  installed package returned an error.
- `run_workflow(id)` works for all 15 registered workflows, from any folder. Before, ten of them
  failed. Nothing is written outside the temporary folder. It works in an installed package too,
  except `gitpython`, whose example inspects the repository around it (#256).
- `engine(embed=True)` accepts a configuration without a `default` block. Word, PDF, Excel and
  report outputs go under the given root folder (#256).
- `ymlInput(default, update)` raises `ValueError` with the file name when the update file is
  missing or invalid. Before, it returned the plain defaults. An empty default file gives
  `{}` instead of `None` (#257).
- `common.update_deep.AttributeDict` and `common.data.AttributeDict` are now one class.
- Removed `common.utilities.get_valid_file_name`, which did nothing and had no caller.
- The package no longer contains `assetutilities.tests`. Its 434 calculation tests, which no
  run collected, are now in `tests/modules/calculations`.

### Word files, reports, validation and command line

- `WordUtilities`: the task `search_strings` works. It reads the texts from
  `search_strings` in the configuration and puts the matching paragraphs in
  `cfg["word_utilities"]["search_strings"]`. Before, it always stopped with an error.
- `WordUtilities`: whole numbers in a CSV file stay whole numbers in the Word table.
- `explain_function` returns the result of the function. Before, a symbolic result came back
  as LaTeX text.
- `DataValidator`: blank cells count as missing data only, not as non-numeric values too. An
  empty configuration file gives the defaults.
- `engine()` never reads the command line of the program that calls it. Before, a script with
  its own arguments failed or ran the file named there. `python -m assetutilities` passes its
  arguments to `engine(inputfile, overrides=...)` (#258).
- `engine("input.yml")` and `engine(cfg={...})` use the values they are given. Before, outside
  pytest, both ran on the packaged defaults and took only `basename` from the input (#258).
- `python -m assetutilities` without an input file prints how to use it (#258).
- `create-module-agent --config FILE` reads the file. Before, every file was refused with a
  warning and its settings were ignored.
- Removed `modules/pdf_utilities/fillable_pdf.py`. It needs a package that is not a
  dependency, and nothing used it.

### Plot fixes

- `common.visualizations`: titled plots no longer get two empty axes on top, which hid the
  data. `axhline` works, plots side by side each get their own data, grouped bars do not
  overlap, and `orcaflex_range_plot` draws every file. Removed two example methods.
- XY and polar plots accept any number of groups and curves; more than four polar groups,
  groups of different sizes or more than 20 curves used to stop with `IndexError`. From the
  fifth group on, each group has its own marker.
- A group with several curves labels them `name, 1`, `name, 2`. Before, the second curve got
  the label of the next group. `label` may also be a list with one label per curve.
- Polar plots: groups that share one list of angles (a YAML anchor) are drawn at the right
  angles. Interactive polar plots draw all curves and read the angles correctly.
- Interactive XY plots can show markers, and day, week and year steps on date axes work.
- `locator: yearly` works in Matplotlib, and a legend keeps its position when a font is set.
- Removed `common/visualization/picture_manipulation.py`. It needs a package that is not a
  dependency and reads fixed file names.

### Downloads and data statistics

- `GetData.download_file_from_url` works. It needed the package `wget`, which is not a
  dependency. A failed download now leaves the previous file in place. `requests` is a
  declared dependency; the package already used it.
- `data_exploration` compares files with different numbers of columns, accepts empty files,
  and recognises date and text columns that have blank values. A text column whose first
  value reads as a date ("May") no longer stops the run. Settings of one group no longer
  reach the next, and the caller's DataFrame is not changed.
- `Database.get_timeline_statistics` finds the time column in any position. Before, it saved
  nothing unless that column came first.

### Plots from YAML, and HTML plots that work offline

- New registered workflow `yaml_to_plot`: plots arrays read from a YAML file and can add the
  input and version to the page (`plot_yml_data.report.provenance`).
- Plotly pages from the XY plots and the validation report embed the Plotly library instead of
  loading it from the internet. Each page grows by 3 to 4 MB.

### Clean-up of dead code and start-up races

- Runs that share a folder can start at the same time. The log folder was checked and then
  created, so the slower run stopped with `FileExistsError`.
- Removed `common.ApplicationManager.setupApplicationRuns`. It used two classes that do not
  exist in this package, so every decorated call failed with `NameError`.
- Removed the file `common/visualization.py`. The package `common/visualization/` has the
  same name and is the one Python loads, so the file could not be imported.
- `ContextCache.is_valid(max_age_hours=0)` is always false; it depended on the clock.

### Bug fixes found by new tests of the most-used modules

Behaviour changes callers may notice:

- `ExcelUtilitiesParallel`: groups that write to the same workbook now run one after another.
  Before, they ran at the same time and could lose sheets or leave a broken file. Results
  come back in the order of the groups.
- `ExcelUtilities.csv_copy_to_excel` skips a workbook when one of its CSV files is missing;
  before, the next CSV file of that workbook stopped the run.
- Removed `modules/excel_utilities/excel_utilities_enhanced.py`. Nothing used it, and it
  wrote all the sheets of one workbook at the same time.
- `units.UnitSystemPolicy(strict=True)` always raises on a wrong unit, as documented;
  before, it converted silently unless `auto_convert=False` was also given. With both
  switches off the value is returned unchanged and a warning is logged.
- `common.database.get_db_connection` and `set_up_db_connection` report `False` when a
  PostgreSQL, SQL Server or MongoDB connection fails; before, they reported success.
  Driver errors are redacted before logging. Messages go to `logging`, not stdout.
- `common.database.save_to_db` keeps every row when a frame needs several chunks and
  `if_exists="replace"`; before, the second chunk dropped the first million rows. It
  also honours `index=True` and works with SQLAlchemy 2.
- `SaveData.df_to_sheet_in_existing_workbook` writes to `saved_file_name` when that
  differs from `template_file_name`, and leaves the template unchanged.
- A new relative `file_management.output_directory` is created under the analysis root,
  not in the working directory.
- Plot settings of one group no longer leak into the following groups when
  `master_settings` is used.
- `file_management` filters accept a plain string; `contains: abc` used to match any
  file name holding the letters a, b and c.
- Zipping by stem no longer cuts a number in two: `run_1` used to pick up `run_10` as
  well. Text around the stem is still allowed, for example `run_1_part2.csv`.
- `common.utilities.get_repository_filepath` returns `filepath` inside `repository_path`,
  as `get_repository_filename` does; before, it ignored `filepath`.
- `Database.get_db_table_analysis_outputs` takes the table name and output columns it needs
  and returns the statistics; before, every call failed.
- `ReadData` honours `lines_from_end`, and its keyword search works with `.xlsx` files.
- `UnitFormatter.format_quantity(precision=...)` is applied and arrays can be formatted.
- `workflow_api` failure signatures are the same for Windows and POSIX stack frames, so
  signatures recorded on Windows before this change differ from new ones.
- `download_data` accepts its addresses as a mapping or a list, writes to the results folder by
  default and creates a missing output folder. Its packaged configuration no longer names a
  default address, so a run downloads only what its input lists.
- `web_scraping` reads `input_settings` in its packaged configuration too (it was named
  `settings_master`), and the `scrapy` engine warns that it does not start a crawl.

- The command line accepts a configuration file whose path contains the word `pytest`; it
  used to ignore the file and stop with an error.

Calls that always failed and now work: `ReadFromCSV.to_df`, the `NonAlias`, `ruamel` and
`round_trip_dump` styles of `SaveData.saveDataYaml`, `DataFrame_To_xlsx_xlsxwriter`,
`DataFrame_To_xlsx_openpyxl`, `get_colors("multi")`, `Database.get_table_columns`,
comparing YAML files that differ only by added or removed keys, and `unit_checked` on
functions with `*args` or `**kwargs`.

Type hints now cover the public functions of `common` (configuration, YAML, readers,
writers, database, paths), `units`, `modules.zip_utilities` and `workflow_api`.

### Logging

- All library modules log through loguru, so one set-up reaches every message. Without any
  set-up, loguru also shows debug and info messages on the error stream; standard logging
  showed warnings and errors only. `logger.remove()` turns them off.

### Engine registry

- Every built-in workflow is registered in `engine_registry.py`; the `if / elif` chain in
  `engine.py` is gone. Handlers are imported on first use, so importing the engine no longer
  loads Scrapy, python-docx and other optional packages.
- Handler classes are no longer importable from `assetutilities.engine`; import them from
  their own modules.
- Registering a built-in name again needs `replace=True`. An unknown `basename` lists the
  known ones.
- `engine(cfg, config_flag=False)` works for `file_management`; before, it failed.

### Constants and calculations — steel-grade data removed (#225)

assetutilities is generic and no longer ships SMYS/SMTS or steel-grade tables;
its copies disagreed (X65 448 vs 450 MPa, X70 482 vs 483 MPa, X65 SMTS 530 vs
535 MPa). Strengths are now caller inputs, or come from a table the caller owns.

- `constants.materials.get_steel_grade(name, table=None)`: new `table` argument
  (caller-owned mapping of name to `SteelGrade`). Omitting it is deprecated.
- `calculations.casing_pipe`: `CasingPipeProperties` and
  `wall_thickness_for_design_pressure` accept `yield_strength_psi`; `grade` is
  optional and may be any object exposing `yield_strength_psi`.
- Deprecated (DeprecationWarning, same values as before, removed in 0.3.0):
  `constants.FY_*`, `constants.materials.STEEL_GRADES`,
  `constants.casing_grades.CASING_GRADES`, `calculations.pipeline_dnv.MATERIAL_GRADES`,
  `calculations.casing_pipe.PipeGrade`. The deprecated dict names now return a
  fresh copy on each access.
- `tests/unit/test_no_steel_grade_literals.py` fails on any new grade literal in
  the package.

### Pipeline screening functions

- The burst, containment, combined-loading and buckle-arrest functions of `pipeline_dnv`
  raise `ValueError` for a zero, negative or non-finite diameter, wall, strength or factor.
  Before, a zero wall gave a combined utilization of 0, which reads as a pass.
- Their documentation says that they are simplified and do not reproduce the standard. The
  calculated values are unchanged.

## [0.2.0] - tag `v0.2.0` (pending)

First git-tagged release. Consumers (digitalmodel, worldenergydata) pin this tag
instead of a branch or an untagged commit. The `0.1.1` version string was carried
by many different `main` commits and is not tagged; the minor bump also covers the
behavior change below.

### Units

- Output templates match complete Pint dimensionality using dimension names such
  as `pressure` and `length`. Unit-name keys such as `pascal` and `psi`, and partial
  names, no longer select templates; unmatched quantities use the default format.
  Empty or whitespace-only template names now raise `ValueError` on registration.
