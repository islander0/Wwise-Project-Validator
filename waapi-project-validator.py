import csv
import json
import re
import sys
from configparser import ConfigParser
from pathlib import Path

from waapi import CannotConnectToWaapiException, WaapiClient

VALIDATOR_VERSION: str = "1.3"
WORK_UNIT_LIST: str = Path(__file__).resolve().parent / "work_unit_list.json"
DEFAULT_WORKUNIT: list[str] = ['"\\Containers\\Default Work Unit"']

# CLI colors:
RED = "\033[31m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
BLUE = "\033[36m"
BOLD = "\033[1m"
RESET = "\033[0m"

if not Path("config.ini").is_file():
    p = Path("config.ini")
    p.write_text(
        "[wwise_info]\n"
        "year = 2000\n"
        "\n"
        "[validation_settings]\n"
        "checking_inclusion = False\n"
        "checking_empty_events = True\n"
        "checking_spaces_in_names = True\n"
        "checking_main_bus = True\n"
        "checking_no_attenuation = True\n"
        "checking_short_opus = True\n"
        "checking_long_kill_voice = True\n"
        "\n"
        "[sound_duration]\n"
        "opus_min_duration = 0.2\n"
        "long_kill_voice_max_duration = 2",
        encoding="utf-8"
    )

config = ConfigParser()
config.read("config.ini")

# Get Wwise version year.
try:
    with WaapiClient() as client:
        config.set(
            "wwise_info",
            "year",
            str(client.call("ak.wwise.core.getInfo")["version"]["year"]),
        )
        try:
            with open("config.ini", "w") as configfile:
                config.write(configfile)
        except PermissionError:
            print(
                f"Cannot write config.ini. Move the validator to a "
                "folder you can write to.",
                file=sys.stderr,
            )
            sys.exit(1)
except (
    CannotConnectToWaapiException,
    ConnectionRefusedError,
    RuntimeError,
) as e:
    print(
        f"{RED}\n{e}{RESET}, please check if WAAPI is enabled in "
        "Project -> User Preferences or if another program is using its port."
    )
    sys.exit(1)

if int(config["wwise_info"]["year"]) < 2021:
    # WAQL (the "waql" argument of ak.wwise.core.object.get) isn't
    # available before 2021.1 and WAAPI wasn't implemented until 2017.1.
    print(
        f"\nYour version: {config["wwise_info"]["year"]}.1\n"
        "This program is only compatible from Wwise version 2021.1.0.7575 "
        "and up. Please try again with a compatible version."
    )
    sys.exit(1)
elif int(config["wwise_info"]["year"]) < 2025:
    DEFAULT_BUS_NAME = "Master Audio Bus"
else:
    DEFAULT_BUS_NAME = "Main Audio Bus"

Path("reports").mkdir(parents=True, exist_ok=True)

def save_work_unit(work_unit_list: list[str]) -> None:
    with WORK_UNIT_LIST.open("w", encoding="utf-8") as f:
        json.dump(work_unit_list, f, indent=4, ensure_ascii=False)


def load_work_unit() -> list[str]:
    if not WORK_UNIT_LIST.exists():
        try:
            save_work_unit(DEFAULT_WORKUNIT)
        except PermissionError:
            print(
                f"Cannot write {WORK_UNIT_LIST}. Move the validator to a "
                "folder you can write to.",
                file=sys.stderr,
            )
            sys.exit(1)
        return DEFAULT_WORKUNIT.copy()

    with WORK_UNIT_LIST.open(encoding="utf-8") as f:
        return json.load(f)


work_unit_list = load_work_unit()


def check_empty_container() -> None:
    if work_unit_list == []:
        input(
            f"\n{RESET}There are currently no {YELLOW}Work Units{RESET} "
            "inside the list. Press enter to continue: "
        )
        accept_input()


def work_unit_query() -> str:
    return ", ".join(work_unit_list)


def validate_project() -> None:
    check_empty_container()

    def create_report_name() -> None:
        report_name = input(
            f"{RESET}\nInsert report file name (entering nothing defaults to "
            "'validator_report'): "
        )

        if report_name == "":
            report_name = "validator_report.csv"
        else:
            report_name = f"{report_name}.csv"

        for report in Path("reports").iterdir():
            if str(report) == f"reports\\{report_name}":
                print(f"\n{RESET}{report_name} already exists, do you want to overwrite its contents? (y/n)")
                overwrite = input()
                if overwrite.lower() == "n" or overwrite.lower() == "no":
                    create_report_name()
                elif overwrite.lower() == "y" or overwrite.lower() == "yes":
                    return report_name
                else:
                    print(f"\n{RED}Error: {RESET}Please type 'y' or 'n'.")
                    create_report_name()
            
        return report_name

    def make_finding(rule, severity, obj, fix) -> dict:
        finding = {
            "rule": rule,
            "severity": severity,
            "name": obj["name"],
            "type": obj["type"],
            "path": obj["path"],
            "id": obj["id"],
            "fix": fix,
        }

        return finding

    def check_empty_events(client) -> list[str]:
        findings = []
        inclusion_flag = ""
        if config.getboolean("validation_settings", "checking_inclusion"):
            inclusion_flag = " and Inclusion = true"
        args = {
            "waql": (
                "$ from type event where childrenCount = 0"
                f"{inclusion_flag}"
            )
        }
        options = {"return": ["name", "type", "path", "id"]}
        result = client.call(
            "ak.wwise.core.object.get", args, options=options
        )

        for obj in result["return"]:
            findings.append(
                make_finding(
                    "empty-event",
                    "Error",
                    obj,
                    "Add an Action to the Event, or delete it if it is "
                    "unused.",
                )
            )
        return findings

    def check_spaces_in_names(client) -> list[str]:
        findings = []
        inclusion_flag = ""
        if config.getboolean("validation_settings", "checking_inclusion"):
            inclusion_flag = " where Inclusion = true"
        args = {
            "waql": (
                f"$ {work_unit_query()} select descendants "
                'where type != "AudioFileSource"'
                f"{inclusion_flag}"
            )
        }
        options = {"return": ["name", "type", "path", "id"]}
        result = client.call(
            "ak.wwise.core.object.get", args, options=options
        )

        prev_path = ""
        for obj in result["return"]:
            if obj["path"] == prev_path or obj["type"] == "WorkUnit":
                continue
            prev_path = obj["path"]

            if re.search(r"\s", obj["name"]):
                findings.append(
                    make_finding(
                        "space-in-name",
                        "Warning",
                        obj,
                        "Rename the object with _, -, or another symbol to "
                        "remove the space.",
                    )
                )
        return findings

    def check_main_bus(client) -> list[str]:
        findings = []
        inclusion_flag = ""
        if config.getboolean("validation_settings", "checking_inclusion"):
            inclusion_flag = " and Inclusion = true"
        args = {
            "waql": (
                f"$ {work_unit_query()} select descendants "
                'where type != "AudioFileSource" and type != "Folder" '
                f'and outputBus = "Bus:{DEFAULT_BUS_NAME}"'
                f"{inclusion_flag}"
            )
        }
        options = {"return": ["name", "type", "path", "id"]}
        result = client.call(
            "ak.wwise.core.object.get", args, options=options
        )

        prev_path = ""
        for obj in result["return"]:
            if obj["path"] == prev_path:
                continue
            prev_path = obj["path"]

            findings.append(
                make_finding(
                    "main-bus",
                    "Warning",
                    obj,
                    "Manually assign a bus to the object.",
                )
            )
        return findings

    def check_no_attenuation(client) -> list[str]:
        findings = []
        inclusion_flag = ""
        if config.getboolean("validation_settings", "checking_inclusion"):
            inclusion_flag = " and Inclusion = true"
        args = {
            "waql": (
                f"$ {work_unit_query()} select descendants "
                "where ListenerRelativeRouting = true "
                'and Attenuation = "No Attenuation"'
                f"{inclusion_flag}"
            )
        }
        options = {
            "return": ["name", "type", "path", "id", "3DSpatialization"]
        }
        result = client.call(
            "ak.wwise.core.object.get", args, options=options
        )

        prev_path = ""
        for obj in result["return"]:
            if obj["path"] == prev_path:
                continue
            prev_path = obj["path"]

            if obj.get("3DSpatialization") in (1, 2):
                findings.append(
                    make_finding(
                        "no-attenuation",
                        "Warning",
                        obj,
                        "Assign an Attenuation ShareSet or set 3D "
                        "Spatialization to None.",
                    )
                )
        return findings

    def check_short_opus(client) -> list[str]:
        findings = []
        inclusion_flag = ""
        if config.getboolean("validation_settings", "checking_inclusion"):
            inclusion_flag = " and Inclusion = true"
        args = {
            "waql": (
                f'$ {work_unit_query()} select descendants '
                'where type = "sound" '
                f'and duration.min <= {float(config["sound_duration"]["opus_min_duration"])} '
                'and conversionFormat = "WEM Opus"'
                f"{inclusion_flag}"
            )
        }
        options = {"return": ["name", "type", "path", "id"]}
        result = client.call(
            "ak.wwise.core.object.get", args, options=options
        )

        prev_path = ""
        for obj in result["return"]:
            if obj["path"] == prev_path:
                continue
            prev_path = obj["path"]

            findings.append(
                make_finding(
                    "short-opus",
                    "Warning",
                    obj,
                    "Change the Conversion Settings of the Sound to something other than WEM Opus."
                )
            )
        return findings

    def check_long_kill_voice(client) -> list[str]:
        findings = []
        inclusion_flag = ""
        if config.getboolean("validation_settings", "checking_inclusion"):
            inclusion_flag = " and Inclusion = true"
        args = {
            "waql": (
                f'$ {work_unit_query()} select descendants '
                'where type = "sound" '
                f'and duration.max > {float(config["sound_duration"]["long_kill_voice_max_duration"])} '
                f'and @@BelowThresholdBehavior = 1'
                f"{inclusion_flag}"
            )
        }
        options = {"return": ["name", "type", "path", "id"]}
        result = client.call(
            "ak.wwise.core.object.get", args, options=options
        )

        prev_path = ""
        for obj in result["return"]:
            if obj["path"] == prev_path:
                continue
            prev_path = obj["path"]

            findings.append(
                make_finding(
                    "long-kill-voice",
                    "Warning",
                    obj,
                    "Shorten the sound, disable looping, or change its Virtual Voice Behavior to something other than Kill voice."
                )
            )
        return findings

    def write_csv(findings, filename) -> None:
        columns = ["rule", "severity", "name", "type", "path", "id", "fix"]

        with open(filename, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=columns)
            writer.writeheader()
            for finding in findings:
                writer.writerow(finding)

    try:
        with WaapiClient() as client:
            findings = []

            if config.getboolean(
                "validation_settings", "checking_empty_events"
            ):
                findings += check_empty_events(client)
            if config.getboolean(
                "validation_settings", "checking_spaces_in_names"
            ):
                findings += check_spaces_in_names(client)
            if config.getboolean(
                "validation_settings", "checking_main_bus"
            ):
                findings += check_main_bus(client)
            if config.getboolean(
                "validation_settings", "checking_no_attenuation"
            ):
                findings += check_no_attenuation(client)
            if config.getboolean(
                "validation_settings", "checking_short_opus"
            ):
                findings += check_short_opus(client)
            if config.getboolean(
                "validation_settings", "checking_long_kill_voice"
            ):
                findings += check_long_kill_voice(client)

    except (
        CannotConnectToWaapiException,
        ConnectionRefusedError,
        RuntimeError,
    ) as e:
        print(
            f"{RED}\n{e}{RESET}, please check if WAAPI is enabled in "
            "Project -> User Preferences or if another program is using "
            "its port."
        )
        accept_input()
    except TypeError:
        input(
            f"\n{RESET}Please update the {YELLOW}Work Unit{RESET} list to "
            "reflect your Wwise project's and try again: "
        )
        accept_input()

    csv_path = Path("reports") / f"{create_report_name()}"

    try:
        write_csv(findings, csv_path)
    except PermissionError as e:
        print(
            f"{RED}\n{e}{RESET}, cannot write {csv_path}. Close it if it is "
            "open in Excel, then run again."
        )
        accept_input()
    except OSError as e:
        print(
            f"{RED}\n{e}{RESET}, if on Windows, a file can't contain these "
            'characters: \\ / : * ? " < > |'
        )
        accept_input()

    # Count errors (warnings don't count)
    errors = 0
    errors = sum(1 for f in findings if f["severity"] == "Error")

    if not len(findings):
        print("\nThe selected object(s) contain(s) no findings.")
        accept_input()

    print(
        f"\n{len(findings)} finding(s), of which {errors} are errors "
        f"written to {csv_path}"
    )


def display_work_unit_list() -> None:
    work_unit_list = load_work_unit()
    check_empty_container()

    print(f"\n{RESET}Your {YELLOW}Work Units{RESET}:")

    for work_unit in work_unit_list:
        work_unit = work_unit.strip(r'"')
        print(f"\t- {YELLOW}{work_unit}{RESET}")

    input("\nPress enter to continue: ")
    accept_input()


def update_work_unit_list() -> None:
    if int(config["wwise_info"]["year"]) < 2025:
        autoWork_unit_query = (
            '$ "Actor-Mixer Hierarchy", "Interactive Music Hierarchy" '
            'select descendants where type = "WorkUnit"'
        )
    else:
        autoWork_unit_query = (
            r'$ "\Containers" select descendants where type = "WorkUnit"'
        )

    try:
        with WaapiClient() as client:
            result = client.call(
                "ak.wwise.core.object.get",
                {"waql": f"{autoWork_unit_query}"},
                options={"return": ["path"]},
            )
    except (
        CannotConnectToWaapiException,
        ConnectionRefusedError,
        RuntimeError,
    ) as e:
        print(
            f"{RED}\n{e}{RESET}, please check if WAAPI is enabled in "
            "Project -> User Preferences or if another program is using "
            "its port."
        )
        accept_input()

    if not result:
        input("\nNo Work Units detected. Press enter to continue: ")
        accept_input()

    work_unit_list[:] = [f'"{obj["path"]}"' for obj in result["return"]]
    save_work_unit(work_unit_list)
    print(
        f"\n{GREEN}{len(work_unit_list)} {YELLOW}Work Unit(s){RESET} are in "
        "the list."
    )
    accept_input()


def remove_work_units() -> None:
    check_empty_container()
    if int(config["wwise_info"]["year"]) < 2025:
        hierarchy = input(
            f"\n{RESET}In which hierarchy is the {YELLOW}Work Unit{RESET} "
            "in?\n"
            f"\t{GREEN}1{RESET} = {YELLOW}Actor-Mixer Hierarchy\n"
            f"\t{GREEN}2{RESET} = {YELLOW}Interactive Music Hierarchy"
            f"{RESET}\n\n"
        )

        try:
            if int(hierarchy) == 1:
                query_root = "\\Actor-Mixer Hierarchy\\"
            elif int(hierarchy) == 2:
                query_root = "\\Interactive Music Hierarchy\\"
            else:
                print(
                    f"\n{RED}Error: {RESET}Please pick the integer 1 or 2."
                )
                remove_work_units()
        except ValueError:
            print(
                f"\n{RED}Error:{RESET} Wrong type of value, please press "
                "enter and try again."
            )
            remove_work_units()
    else:
        query_root = "\\Containers\\"
    del_work_unit = str(
        input(
            f"\n{RESET}Type the name of the {YELLOW}Work Unit{RESET} you "
            "want to remove from the list (type nothing to go back to the "
            f"menu, type '{RED}*{RESET}' to clear the list):{YELLOW}\n"
            f"{query_root}{RESET}"
        )
    )

    if del_work_unit == "":
        del_work_unit = None
        main(option=accept_input())
    elif del_work_unit == "*":
        work_unit_list.clear()
        save_work_unit(work_unit_list)
        print(f"\n{YELLOW}Work Unit{RESET} list cleared.")
        accept_input()

    del_work_unit = '"' + f"{query_root}{del_work_unit}" + '"'

    for work_unit in work_unit_list:
        if del_work_unit == work_unit:
            work_unit_list.remove(del_work_unit)
            print(
                f"\n{YELLOW}{del_work_unit}{RESET} has been removed from the "
                "list of Work Units"
            )
            save_work_unit(work_unit_list)
            del_work_unit = None
            main(option=accept_input())

    print(f"\n{YELLOW}{del_work_unit}{RESET} does not exist.")
    remove_work_units()


def change_opus_min_duration():
    print("\nCurrently throwing a warning when sound objects are less than "
          f"{YELLOW}{config["sound_duration"]["opus_min_duration"]}{RESET} s "
          f"long and use the {YELLOW}WEM Opus Conversion Settings{RESET}.\n"
          f"{BOLD}(Recommended Length: {YELLOW}0.2 {RESET}{BOLD}s){RESET}")
    
    new_opus_min_duration = input(
        "\nType (in seconds) how long you would like the minimum duration to "
        "be (enter nothing to cancel).\n"
    )

    if new_opus_min_duration == "":
        display_settings()

    if not re.fullmatch(r"[0-9]+(\.[0-9]{1,5})?", new_opus_min_duration):
        print(
            f"\n{RED}Error: {RESET}Enter a positive whole or decimal number "
            "with 1 to 5 decimal places."
        )
        change_opus_min_duration()
    elif float(new_opus_min_duration) > 10000:
        print(f"\n{RED}Error: {RESET}The maximum value is 10000 seconds.")
        change_opus_min_duration()
    else:
        config.set(
            "sound_duration",
            "opus_min_duration",
            new_opus_min_duration,
        )
        with open("config.ini", "w") as configfile:
            config.write(configfile)

def change_kill_voice_max_duration():
    print("\nCurrently throwing a warning when sound objects are more than "
          f"{YELLOW}{config["sound_duration"]["long_kill_voice_max_duration"]}{RESET} s "
          f"long and whose {YELLOW}Virtual Voice Behavior{RESET} is set to '{RED}Kill voice{RESET}'.\n"
          f"{BOLD}(Recommended Length: {YELLOW}2 {RESET}{BOLD}s){RESET}")
    
    new_kill_voice_max_duration = input(
        "\nType (in seconds) how long you would like the minimum duration to "
        "be (enter nothing to cancel).\n"
    )

    if new_kill_voice_max_duration == "":
        display_settings()

    if not re.fullmatch(r"[0-9]+(\.[0-9]{1,5})?", new_kill_voice_max_duration):
        print(
            f"\n{RED}Error: {RESET}Enter a positive whole or decimal number "
            "with 1 to 5 decimal places."
        )
        change_kill_voice_max_duration()
    elif float(new_kill_voice_max_duration) > 10000:
        print(f"\n{RED}Error: {RESET}The maximum value is 10000 seconds.")
        change_kill_voice_max_duration()
    else:
        config.set(
            "sound_duration",
            "long_kill_voice_max_duration",
            new_kill_voice_max_duration,
        )
        with open("config.ini", "w") as configfile:
            config.write(configfile)

def display_settings() -> None:
    print(f"\n{BOLD}{RESET}Settings:")
    print(
        f"        {GREEN}1{RESET} = Include project's "
        f"{YELLOW}unchecked objects{RESET} in query:",
        config.getboolean("validation_settings", "checking_inclusion")
    )
    print(
        f"        {GREEN}2{RESET} = Check for empty "
        f"{YELLOW}Events{RESET}:",
        config.getboolean("validation_settings", "checking_empty_events")
    )
    print(
        f"        {GREEN}3{RESET} = Check for spaces in "
        f"{YELLOW}object{RESET} names:",
        config.getboolean("validation_settings", "checking_spaces_in_names")
    )
    print(
        f"        {GREEN}4{RESET} = Check for {YELLOW}objects{RESET} "
        f"routed directly to {YELLOW}Main Bus{RESET}:",
        config.getboolean("validation_settings", "checking_main_bus")
    )
    print(
        f"        {GREEN}5{RESET} = Check for missing "
        f"{YELLOW}Attenuations{RESET}:",
        config.getboolean("validation_settings", "checking_no_attenuation")
    )
    print(
        f"        {GREEN}6{RESET} = Check for short SFX using the "
        f"{YELLOW}WEM Opus Conversion Settings{RESET}:",
        config.getboolean("validation_settings", "checking_short_opus")
    )
    print(
        f"\t      {GREEN}7{RESET} = Current minimum duration = {YELLOW}{config["sound_duration"]["opus_min_duration"]}{RESET} s",
    )
    print(
        f"        {GREEN}8{RESET} = Check for long SFX whose "
        f"{YELLOW}Virtual Voice Behavior{RESET} is set to {RED}Kill voice{RESET}:",
        config.getboolean("validation_settings", "checking_long_kill_voice")
    )
    print(
        f"\t      {GREEN}9{RESET} = Current maximum duration = {YELLOW}{config["sound_duration"]["long_kill_voice_max_duration"]}{RESET} s",
    )

    try:
        setting = input(
            "\nType an number to change query flags (enter nothing to "
            "return): "
        )
        if setting == "":
            accept_input()
        setting = int(setting)
    except ValueError:
        print(
            f"\n{RED}Error:{RESET} Wrong kind of input, please try again."
        )
        display_settings()

    if setting <= 0:
        print(
            f"\n{RED}Error:{RESET} integer is too small, please press enter "
            "and try again: "
        )
        display_settings()
    elif setting > 9:
        print(
            f"\n{RED}Error:{RESET} integer is too big, please press enter "
            "and try again: "
        )
        display_settings()

    match setting:
        case 1:
            changed_setting = "checking_inclusion"
        case 2:
            changed_setting = "checking_empty_events"
        case 3:
            changed_setting = "checking_spaces_in_names"
        case 4:
            changed_setting = "checking_main_bus"
        case 5:
            changed_setting = "checking_no_attenuation"
        case 6:
            changed_setting = "checking_short_opus"
        case 7:
            change_opus_min_duration()
            display_settings()
        case 8:
            changed_setting = "checking_long_kill_voice"
        case 9:
            change_kill_voice_max_duration()
            display_settings()
        case _:
            display_settings()

    config.set(
        "validation_settings",
        changed_setting,
        str(not config.getboolean("validation_settings", changed_setting)),
    )
    with open("config.ini", "w") as configfile:
        config.write(configfile)

    display_settings()


def main(option) -> None:
    match option:
        case 1:
            validate_project()
        case 2:
            display_work_unit_list()
        case 3:
            update_work_unit_list()
        case 4:
            remove_work_units()
        case 5:
            display_settings()
        case 6:
            print(f"\n{RESET}Goodbye.\n")
            sys.exit(0)
        case _:
            accept_input()


def validatorMenu() -> int:
    print(f"""\n{RESET}{BOLD}Please select an option:{RESET}
    {GREEN}1{RESET} = Validate current project
    {GREEN}2{RESET} = Display the {YELLOW}Work Unit{RESET} list
    {GREEN}3{RESET} = Update the {YELLOW}Work Unit{RESET} list
    {GREEN}4{RESET} = Remove {YELLOW}Work Units{RESET} from the list (manual)
    {GREEN}5{RESET} = Settings
    {GREEN}6{RESET} = {RED}Exit{RESET}
    """)

    return input(
        f"Please type in an integer from {GREEN}1{RESET} to "
        f"{GREEN}6{RESET}:{GREEN} "
    )


def accept_input() -> None:
    while True:
        option = 0

        try:
            option = int(validatorMenu())

            if option <= 0:
                print(f"\n{RED}Error:{RESET} integer is too small.")
                continue
            elif option > 6:
                print(f"\n{RED}Error:{RESET} integer is too big.")
                continue

            main(option)
        except KeyboardInterrupt:
            print(
                f"\n{RESET}Exited through {RED}KeyboardInterrupt{RESET}.\n"
            )
            sys.exit(0)
        except ValueError:
            print(f"\n{RED}Error:{RESET} Wrong type of value.")
            continue
        # except Exception:
        #     print("Error: Something went wrong.")
        #     sys.exit(1)


print(f"""{BOLD}{BLUE}
┌--------------------------------┐
| WAAPI Project Validator (v{VALIDATOR_VERSION}) |
└--------------------------------┘{RESET}""")

update_work_unit_list()