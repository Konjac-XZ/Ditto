"""Check Simplified Chinese coverage without launching Ditto.

Run from any directory with: uv run --no-project python scripts/check_i18n.py
"""

from pathlib import Path
import re
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
LANGUAGES = ROOT / "Debug" / "Language"
english = ET.parse(LANGUAGES / "English.xml").getroot()
chinese = ET.parse(LANGUAGES / "Chinese Simplified.xml").getroot()
errors = []


def decode(text):
    return (text or "").replace(r"\r", "\r").replace(r"\n", "\n").replace(r"\t", "\t")


def key(item):
    ident = item.get("ID")
    return ident, item.get("English_Text") if ident == "-1" else ""


for section in chinese:
    keys = [key(item) for item in section]
    if len(keys) != len(set(keys)):
        errors.append(f"Duplicate translation key in {section.tag}")
    for item in section:
        if not (item.text or "").strip():
            errors.append(f"Empty translation: {section.tag}/{item.get('ID')}")

for section in english:
    translated = chinese.find(section.tag)
    available = {key(item) for item in translated} if translated is not None else set()
    for item in section:
        if key(item) not in available:
            errors.append(f"Missing English template entry: {section.tag}/{key(item)}")

strings = {item.get("ID"): item.text for item in chinese.find("Ditto_String_Table")}
text_map = {
    decode(item.get("English_Text")): decode(item.text)
    for section in chinese
    for item in section
    if (item.text or "").strip()
}
literal = r'"((?:\\.|[^"\\])*)"'
get_string = re.compile(r"m_Language\.GetString\(\s*(?:_T\()?" + literal)
get_text = re.compile(r'm_Language\.Get(?:Text|FileFilter)\(\s*((?:_T\("(?:\\.|[^"\\])*"\)\s*)+)')
runtime_calls = 0
for source in (ROOT / "src").rglob("*.cpp"):
    code = source.read_text(encoding="utf-8-sig", errors="replace")
    if re.search(r"_T\(\s*theApp", code):
        errors.append(f"Translation call incorrectly wrapped in _T: {source}")
    for match in get_string.finditer(code):
        runtime_calls += 1
        if not strings.get(match[1]):
            errors.append(f"Missing runtime key: {source.name}/{match[1]}")
    for match in get_text.finditer(code):
        runtime_calls += 1
        text = decode("".join(re.findall(literal, match[1]))).replace(r'\"', '"')
        if text not in text_map:
            errors.append(f"Missing source text: {source.name}/{text!r}")

# These are resource-editor placeholders for containers or native controls,
# rather than human-facing labels. The numeric transparency values and key
# names (Win, Alt, Shift), format identifiers, and product names stay intact.
resource_placeholders = {"First", "Menu", "HotKey1", "List1", "Tree1", "Progress1", "Animate1"}
resource_count = 0
for resource in (ROOT / "CP_Main.rc", ROOT / "Addins" / "DittoUtil" / "DittoUtil.rc"):
    for line in resource.read_text(encoding="utf-8-sig").splitlines():
        if not re.match(r'\s*(CAPTION|POPUP|MENUITEM|LTEXT|RTEXT|CTEXT|CONTROL|PUSHBUTTON|DEFPUSHBUTTON|GROUPBOX)\s+"', line):
            continue
        match = re.search(r'"((?:""|[^"])*)"', line)
        if match is None:
            continue
        text = decode(match[1].replace('""', '"'))
        if not re.search(r"[A-Za-z]{2}", text) or text in resource_placeholders:
            continue
        resource_count += 1
        if text not in text_map:
            errors.append(f"Missing resource text: {resource.name}/{text!r}")

enum = (ROOT / "src" / "ActionEnums.h").read_text().split("enum ActionEnumValues")[1].split("};")[0]
actions = re.findall(r"^\s*([A-Z][A-Za-z_0-9]+)\s*,?", enum, re.M)
action_ids = {item.get("ID") for item in chinese.find("Ditto_Options_Quick_Paste_Keyboard")}
for value, name in enumerate(actions):
    if name not in ("FIRST_ACTION", "LAST_ACTION") and str(value) not in action_ids:
        errors.append(f"Missing action: {value}/{name}")

descriptions = (ROOT / "src" / "ActionEnums.cpp").read_text().split("CString ActionEnums::EnumDescription")[1].split("CString translatedValue")[0]
cases = re.findall(r"\bcase\s+([A-Z][A-Za-z_0-9]+)\s*:", descriptions)
if len(cases) != len(set(cases)):
    errors.append("Duplicate action-description case")

color_source = (ROOT / "src" / "RulerRichEditCtrl" / "External" / "ColourPopup.cpp").read_text()
colors = re.findall(literal, color_source.split("ColourTableEntry CColourPopup::m_crColours[]")[1].split("};")[0])
for color in colors:
    if color not in text_map:
        errors.append(f"Missing color tooltip: {color}")

# A translation must retain printf argument types and order. In particular,
# CString::Format does not support arbitrary argument reordering.
format_argument = re.compile(r"%(?:[-+ #0]*\d*(?:\.\d+)?(?:I64|ll|l|h|z)?[diuoxXfFeEgGaAcCsSpn])")
for item in chinese.find("Ditto_UI_Strings"):
    source = format_argument.findall(item.get("English_Text", "").replace("%%", ""))
    translated = format_argument.findall((item.text or "").replace("%%", ""))
    if source != translated:
        errors.append(f"Format arguments differ: {item.get('ID')}: {source} vs {translated}")

if errors:
    raise SystemExit("\n".join(errors))

print(
    f"PASS: {sum(len(section) for section in chinese)} Chinese translations; "
    f"{runtime_calls} runtime lookups; {resource_count} resource labels; "
    f"{len(actions) - 2} action IDs; {len(colors)} color names; UI format arguments preserved."
)
