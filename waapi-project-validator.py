from waapi import WaapiClient, CannotConnectToWaapiException
from pathlib import Path
from configparser import ConfigParser
import re, csv, json, sys, os

VALIDATOR_VERSION: str = "1.2"
BASE_DIR: str = Path(__file__).resolve().parent
WORKUNITLIST_FILE: str = BASE_DIR / "workUnitList.json"
DEFAULT_WORKUNIT: list[str] = ['"\\Containers\\Default Work Unit"']

# CLI colors
RED = "\033[31m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
BLUE = "\033[36m"
TEST = "\033[5m"
PURPLE = "\033[35m"
UNDERLINE = "\033[4m"
BOLD = "\033[1m"
RESET = "\033[0m"

# Move to a .cfg file later

config_file = 'settings.cfg'
config = ConfigParser()

print(config.sections())

sys.exit(0)

settingFlag = {
    "oldVersion": False,
    "checkingInclusion": False,
    "checkingEmptyEvents": True,
    "checkingSpacesInNames": True,
    "checkingMainBus": True,
    "checkingNoAttenuation": True
}

# Get Wwise version
try:
    with WaapiClient() as client:
        WWISE_YEAR: int = client.call("ak.wwise.core.getInfo")['version']['year']
        settingFlag["oldVersion"] = WWISE_YEAR < 2025
except (CannotConnectToWaapiException, ConnectionRefusedError, RuntimeError) as e:
    print(f"{RED}\n{e}{RESET}, please check if WAAPI is enabled in Project -> User Preferences or if another program is using its port.")
    sys.exit(1)

def saveWorkUnit(workUnitList: list[str]) -> None:
    with WORKUNITLIST_FILE.open("w", encoding="utf-8") as f:
        json.dump(workUnitList, f, indent=4, ensure_ascii=False)

def loadWorkUnit() -> list[str]:
    if not WORKUNITLIST_FILE.exists():
        try:
            saveWorkUnit(DEFAULT_WORKUNIT)
        except PermissionError:
            print(f"Cannot write {WORKUNITLIST_FILE}. Move the validator to a folder you can write to.", file=sys.stderr)
            sys.exit(1)
        return DEFAULT_WORKUNIT.copy()

    with WORKUNITLIST_FILE.open(encoding="utf-8") as f:
        return json.load(f)

workUnitList = loadWorkUnit()

def checkEmptyContainer() -> None:
    if workUnitList == []:
        input(f"\n{RESET}There are currently no {YELLOW}Work Units{RESET} inside the list. Press enter to continue: ")
        acceptInput()

def workUnitQuery() -> str:

    query = ', '.join(workUnitList)
    print(query)

    input("DEBUG: enter to continue")
    return ', '.join(workUnitList)

def validateProject() -> None:
    checkEmptyContainer()
    
    def makeFinding(rule, severity, obj, fix) -> dict:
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

    def checkEmptyEvents(client) -> list[str]:
        findings = []
        if settingFlag["checkingInclusion"]: args = {'waql': r'$ from type event where childrenCount = 0'}
        else: args = {'waql': r'$ from type event where childrenCount = 0 and Inclusion = true'}
        options = {'return': ['name', 'type', 'path', 'id']}
        result = client.call("ak.wwise.core.object.get", args, options=options)

        for obj in result["return"]:
            findings.append(makeFinding(
                "empty-event", "Error", obj,
                "Add an Action to the Event, or delete it if it is unused."))

        return findings

    def checkSpacesInNames(client) -> list[str]:
        findings = []
        if settingFlag["checkingInclusion"]: args = {'waql': f'$ {workUnitQuery()} select descendants'}
        else: args = {'waql': f'$ {workUnitQuery()} select descendants where Inclusion = true'}
        options = {'return': ['name', 'type', 'path', 'id']}
        result = client.call("ak.wwise.core.object.get", args, options=options)

        for obj in result["return"]:
            if re.search(r"\s", obj["name"]):
                findings.append(makeFinding(
                    "space-in-name", "Warning", obj,
                    "Rename the object with _, -, or another symbol to remove the space."))
        
        return findings

    def checkMainBus(client) -> list[str]:
        findings = []
        if settingFlag["checkingInclusion"]: args = {'waql': f'$ {workUnitQuery()} select descendants where type != "AudioFileSource" and type != "Folder" and outputBus = "Bus:Main Bus"'}
        else: args = {'waql': f'$ {workUnitQuery()} select descendants where type != "AudioFileSource" and type != "Folder" and outputBus = "Bus:Main Bus" and Inclusion = true'}
        options = {'return': ['name', 'type', 'path', 'id']}
        result = client.call("ak.wwise.core.object.get", args, options=options)

        for obj in result["return"]:
            findings.append(makeFinding(
                "main-bus", "Warning", obj,
                "Manually assign a bus to the object."))
            
        return findings

    def checkNoAttenuation(client) -> list[str]:
        findings = []
        if settingFlag["checkingInclusion"]: args = {'waql': f'$ {workUnitQuery()} select descendants where ListenerRelativeRouting = true and Attenuation = "No Attenuation"'}
        else: args = {'waql': f'$ {workUnitQuery()} select descendants where ListenerRelativeRouting = true and Attenuation = "No Attenuation" and Inclusion = true'}
        options = {'return': ['name', 'type', 'path', 'id', '3DSpatialization']}
        result = client.call("ak.wwise.core.object.get", args, options=options)

        for obj in result["return"]:
            if obj.get("3DSpatialization") in (1, 2):
                findings.append(makeFinding(
                    "no-attenuation", "Warning", obj,
                    "Assign an Attenuation ShareSet or set 3D Spatialization to None."))
                
        return findings

    def checkLongOpus(client) -> list[str]:
        #check each SFX that has the Opus conversion with length >= 200 ms
        ...

    def checkLongKill(client) -> list[str]:
        ...

    def writeCsv(findings, filename) -> None:
        columns = ["rule", "severity", "name", "type", "path", "id", "fix"]

        with open(filename, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=columns)
            writer.writeheader()
            for finding in findings:
                writer.writerow(finding)

    try:
        with WaapiClient() as client:
            findings = []

            # for flag in settingFlag in range(1):
            #     print(settingFlag[flag])
            if settingFlag["checkingEmptyEvents"]:
                findings += checkEmptyEvents(client)
            if settingFlag["checkingSpacesInNames"]:
                findings += checkSpacesInNames(client)
            if settingFlag["checkingMainBus"]:
                findings += checkMainBus(client)
            if settingFlag["checkingNoAttenuation"]:
                findings += checkNoAttenuation(client)
    except (CannotConnectToWaapiException, ConnectionRefusedError, RuntimeError) as e:
        print(f"{RED}\n{e}{RESET}, please check if WAAPI is enabled in Project -> User Preferences or if another program is using its port.")
        acceptInput()
    except TypeError:
        input(f"\n{RESET}Please update the {YELLOW}Work Unit{RESET} list to reflect your Wwise project's and try again: ")
        acceptInput()
    
    reportName = input(f"{RESET}\nInsert report file name (entering nothing defaults to 'validator_report'): ")

    if reportName == "":
        reportName = "validator_report.csv"
    else:
        reportName = f"{reportName}.csv"
    
    scriptDir = os.path.dirname(os.path.abspath(__file__))
    csvPath = os.path.join(scriptDir, reportName)

    try:
        writeCsv(findings, csvPath)
    except PermissionError as e:
        print(f"{RED}\n{e}{RESET}, cannot write {csvPath}. Close it if it is open in Excel, then run again.")
        acceptInput()
    except OSError as e:
        print(f"{RED}\n{e}{RESET}, if on Windows, a file can't contain these characters: \\ / : * ? \" < > |")
        acceptInput()

    # Count errors (warnings don't count)
    errors = 0
    errors = sum(1 for f in findings if f["severity"] == "Error")

    if not len(findings):
        print("\nThe selected object(s) contain(s) no findings.")
        acceptInput()
    
    print(f"\n{len(findings)} finding(s), of which {errors} are errors written to {csvPath}")

def displayWorkUnits() -> None:
    workUnitList = loadWorkUnit()
    checkEmptyContainer()

    print(f"\n{RESET}Your {YELLOW}Work Units{RESET}:")

    for workUnit in workUnitList:
        workUnit = workUnit.strip(r'"')
        print(f"\t- {YELLOW}{workUnit}{RESET}")

    input("\nPress enter to continue: ")
    acceptInput()

def addWorkUnitsAuto() -> None:
    if settingFlag["oldVersion"]:
        print("OLD VERSION") # DEBUG
        autoWorkUnitQuery = r'$ "Actor-Mixer Hierarchy", "Interactive Music Hierarchy" select descendants where type = "WorkUnit"'
    else:
        print("NEW VERSION") # DEBUG6
        autoWorkUnitQuery = r'$ "\Containers" select descendants where type = "WorkUnit"'
    
    try:
        with WaapiClient() as client:
            result = client.call("ak.wwise.core.object.get", {'waql': f"{autoWorkUnitQuery}"}, options={'return': ['path']})
    except (CannotConnectToWaapiException, ConnectionRefusedError, RuntimeError) as e:
        print(f"{RED}\n{e}{RESET}, please check if WAAPI is enabled in Project -> User Preferences or if another program is using its port.")
        acceptInput()

    if not result:
        input("\nNo Work Units detected. Press enter to continue: ")
        acceptInput()

    workUnitList[:] = [f'"{obj["path"]}"' for obj in result["return"]]
    saveWorkUnit(workUnitList)
    print(f"\n{GREEN}{len(workUnitList)} {YELLOW}Work Unit(s){RESET} added.")
    acceptInput()

def addWorkUnitsManual() -> None:
    isDuplicate: bool = False

    newWorkUnit: str = str(input(f'\n{RESET}Type the name of the {YELLOW}Work Unit{RESET} you want to add (type nothing to go back to the menu):{YELLOW}\n\\Containers\\'))

    if newWorkUnit == "":
        newWorkUnit = None
        acceptInput()

    newWorkUnit = rf'"\Containers\{newWorkUnit}"'

    isDuplicate = newWorkUnit in workUnitList

    if isDuplicate:
        print(f'\n{YELLOW}{newWorkUnit}{RESET} already exists, please choose another name.')
        newWorkUnit = None
        addWorkUnitsManual()
    else:
        workUnitList.append(newWorkUnit)
        print(f"\n{YELLOW}{newWorkUnit}{RESET} has been added to the list of Work Units")
        saveWorkUnit(workUnitList)
        newWorkUnit = None
        main(option = acceptInput())

def removeWorkUnits() -> None:
    checkEmptyContainer()
    delWorkUnit: str = str(input(f"\nType the name of the {YELLOW}Work Unit{RESET} you want to delete (type nothing to go back to the menu, type '{RED}*{RESET}' to clear the list):{YELLOW}\n\\Containers\\{RESET}"))
    
    if delWorkUnit == "":
        delWorkUnit = None
        main(option = acceptInput())
    elif delWorkUnit == "*":
        workUnitList.clear()
        saveWorkUnit(workUnitList)
        print(f"\n{YELLOW}Work Unit{RESET} list cleared.")
        acceptInput()

    delWorkUnit = '"\\Containers\\' + delWorkUnit + '"'

    for workUnit in workUnitList:
        if delWorkUnit == workUnit:
            workUnitList.remove(delWorkUnit)
            print(f"\n{YELLOW}{delWorkUnit}{RESET} has been removed from the list of Work Units")
            saveWorkUnit(workUnitList)
            delWorkUnit = None
            main(option = acceptInput())

    print(f"\n{YELLOW}{delWorkUnit}{RESET} does not exist.")
    removeWorkUnits()

def displaySettings() -> None:
    print(f"""\n{BOLD}{RESET}Settings:
        {GREEN}1{RESET} = Search inside {YELLOW}'\\Actor-Mixer Hierarchy'{RESET} and {YELLOW}'\\Interactive Music Hierarchy'{RESET} instead of {YELLOW}'\\Containers'{RESET}: {settingFlag["oldVersion"]}
        {GREEN}2{RESET} = Include project's {YELLOW}unchecked objects{RESET} in query: {settingFlag["checkingInclusion"]}
        {GREEN}3{RESET} = Check for empty {YELLOW}Events{RESET}: {settingFlag["checkingEmptyEvents"]}
        {GREEN}4{RESET} = Check for spaces in {YELLOW}object{RESET} names: {settingFlag["checkingSpacesInNames"]}
        {GREEN}5{RESET} = Check for {YELLOW}objects{RESET} routed directly to {YELLOW}Main Bus{RESET}: {settingFlag["checkingMainBus"]}
        {GREEN}6{RESET} = Check for missing {YELLOW}Attenuations{RESET}: {settingFlag["checkingNoAttenuation"]}""")
    
    try:
        setting = input("\nType an number to change query flags (enter nothing to cancel): ")
        if setting == "":
            acceptInput()
        setting = int(setting)
    except ValueError:
        input("\nWrong kind of input, please try again.")
        displaySettings()

    if setting <= 0:
        input(f"\n{RED}Error:{RESET} integer is too small, please press enter and try again: ")
        displaySettings()
    elif setting > 7:
        input(f"\n{RED}Error:{RESET} integer is too big, please press enter and try again: ")
        displaySettings()

    match setting:
        case 1:
            settingFlag["oldVersion"] = not settingFlag["oldVersion"]
        case 2:
            settingFlag["checkingInclusion"] = not settingFlag["checkingInclusion"]
        case 3:
            settingFlag["checkingEmptyEvents"] = not settingFlag["checkingEmptyEvents"]
        case 4:
            settingFlag["checkingSpacesInNames"] = not settingFlag["checkingSpacesInNames"]
        case 5:
            settingFlag["checkingMainBus"] = not settingFlag["checkingMainBus"]
        case 6:
            settingFlag["checkingNoAttenuation"] = not settingFlag["checkingNoAttenuation"]
        case _: displaySettings()

    displaySettings()

def main(option) -> None:
    match option:
        case 1: validateProject()
        case 2: displayWorkUnits()
        case 3: addWorkUnitsAuto()
        case 4: addWorkUnitsManual()
        case 5: removeWorkUnits()
        case 6: displaySettings()
        case 7:
            print(f"\n{RESET}Goodbye.\n")
            sys.exit(0)
        case _: acceptInput()

def validatorMenu() -> int:
    print(f"""\n{RESET}{BOLD}Please select an option:{RESET}
    {GREEN}1{RESET} = Validate current project
    {GREEN}2{RESET} = Display {YELLOW}Work Units{RESET}
    {GREEN}3{RESET} = Add {YELLOW}Work Units{RESET} to the list (automatic)
    {GREEN}4{RESET} = Add {YELLOW}Work Units{RESET} to the list (manual)
    {GREEN}5{RESET} = Remove {YELLOW}Work Units{RESET} from the list (manual)
    {GREEN}6{RESET} = Settings
    {GREEN}7{RESET} = {RED}Exit{RESET} 
    """)

    return input(f"Please type in an integer from {GREEN}1{RESET} to {GREEN}7{RESET}:{GREEN} ")

def acceptInput() -> None:
    while True:
        option = 0

        try:
            option = int(validatorMenu())

            if option <= 0:
                input(f"\n{RED}Error:{RESET} integer is too small, please press enter and try again: ")
                continue
            elif option > 7:
                input(f"\n{RED}Error:{RESET} integer is too big, please press enter and try again: ")
                continue

            main(option)
        except KeyboardInterrupt:
            print(f"\n{RESET}Exited through {RED}KeyboardInterrupt{RESET}.\n")
            sys.exit(0)
        except ValueError:
            input(f"\n{RED}Error:{RESET} Wrong type of value, please press enter and try again: ")
            continue
        # except Exception:
        #     print("Error: Something went wrong.")
        #     sys.exit(1)

print(f"""{BOLD}{BLUE}
┌--------------------------------┐
| WAAPI Project Validator (v{VALIDATOR_VERSION}) |
└--------------------------------┘{RESET}""")

acceptInput()