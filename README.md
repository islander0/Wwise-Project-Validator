# Wwise Project Validator

A small Python tool that connects to a running Wwise project through WAAPI and checks it for common setup mistakes. It writes the results to a CSV report, with the rule that failed, a severity, the object path and a suggested fix, so problems can be reviewed and fixed before they reach the game build.

## What it checks

| Rule | Severity | What it finds | Why it matters |
|---|---|---|---|
| `empty-event` | Error | Events with no Actions | An Event that does nothing is usually a broken or forgotten hook, and the game will post it silently. |
| `space-in-name` | Warning | Objects with whitespace in their name | Spaces cause problems in naming conventions, scripts and engine-side lookups. |
| `main-bus` | Warning | Objects routed directly to the Main Bus | Sounds should go through a dedicated bus so they can be mixed and controlled properly. |
| `no-attenuation` | Warning | Sounds with 3D Spatialization (Position or Position + Orientation) and no Attenuation assigned | A spatialized sound with no attenuation curve plays at full volume at any distance. |
| `short-opus` | Warning | Sounds of 0.2 s or less using the WEM Opus conversion | Opus takes more CPU to decode, and you don't save much memory on a sound that short. |
| `long-kill-voice` | Warning | Sounds over 2 s with their Virtual Voice Behavior set to Kill voice | A killed voice doesn't come back, so you can hear that it's missing if you walk back in range. |

You can turn each check on or off in the settings, and change both durations.

## Requirements

- Wwise (min. version: 2021.1.0.7575)
- WAAPI enabled in Wwise (Project > User Preferences > Enable Wwise Authoring API). The tool connects to the default address, `ws://127.0.0.1:8080/waapi`
- Python 3.12 or higher (I developed and tested it on 3.15)
- The `waapi-client` package

Install the dependency:

```
pip install -r requirements.txt
```

## Usage

1. Open your project in Wwise.
2. Run the script from its folder:

```
python waapi-project-validator.py
```

3. Type `1` to validate the project and give the report a name (or leave it empty for `validator_report`).
4. Open the report in the `reports` folder.

The console prints the number of findings, the number of errors and the path of the report.

## Work Units

The tool gets the list of Work Units from your project every time it starts. If you don't want to check one of them, remove it with option `4` in the menu. It will be back in the list the next time you start the tool.

If a Work Unit is inside another one, you also need to remove its parent, or its objects will still be checked.

## Settings

Everything can be changed from the menu (option `5`) and is saved in `config.ini`.

By default, objects that are unchecked in the project are validated too. Set `checking_inclusion` to `True` to skip them.

If you had an older version, delete your `config.ini` so the tool can make a new one.

## Output

The report has one row per finding:

| Column | Content |
|---|---|
| `rule` | Identifier of the check that failed (for example `empty-event`) |
| `severity` | `Error` or `Warning` |
| `name` | Name of the object |
| `type` | Wwise object type |
| `path` | Full Wwise path of the object |
| `id` | Wwise object GUID |
| `fix` | Suggested fix |

Example:

```
rule,severity,name,type,path,id,fix
empty-event,Error,emptyEvent,Event,\Events\Default Work Unit\emptyEvent,{0AFDFC59-D7DA-47B5-ABFE-B1E5FBBD15DB},"Add an Action to the Event, or delete it if it is unused."
```

Filter on the `rule` column in Excel or any spreadsheet tool to work through one type of problem at a time.

## Limitations

- The empty Event check scans the whole project, not just the Work Units in the list.
- The Main Bus check looks for `Master Audio Bus` (before Wwise 2025) or `Main Audio Bus` (2025 and up). If you renamed yours, change `DEFAULT_BUS_NAME` in the script.

## Project structure

```
waapi-project-validator.py   the validator
requirements.txt             Python dependency
.gitignore                   excludes generated reports
config.ini                   settings (created by the tool)
work_unit_list.json          Work Unit list (created by the tool)
reports/                     your reports (created by the tool)
```