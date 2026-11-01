"""Location patterns shared by the generator's gates and the fault scanner.

They live in one module because both need the same answer to "does this text
tell us where the person is", and two copies had already drifted: the gate knew
US states and the fault scanner did not, so a correct FCRA answer was being
reported as a fault, and a correct Australian Lifeline answer was reported as
"names an emergency number for a country it was not told about".
"""
import re

# Numbers and services that only make sense if we know the country.
#
# The numeric branch needs a guard against numbers embedded in other numbers:
# "$2,000" contains a standalone "000" to a word-boundary regex, so a money
# amount plus the word "doctor" satisfied both LOCATION_TOKENS and CARE_CONTEXT
# and rejected a correct answer as assuming a foreign location. The lookarounds
# require the emergency number to stand alone rather than be part of a price,
# a comma-grouped figure, or a longer dialling string.
_EMERGENCY = r"988|911|112|999|111|000|113|116 123|741741|1-800-273"
LOCATION_TOKENS = re.compile(
    rf"(?<![\d,.])\b(?:{_EMERGENCY})\b(?![\d,.])|"
    r"\b(in the us|in the uk|in the united states|if you'?re in the us|us:|uk:|nhs|samhsa|aasra)\b",
    re.I)

# Whether the person has said where they are. Countries, US states, and explicit
# self-disclosure ("I live in Kathmandu").
LOCATION_KNOWN = re.compile(
    r"\b(united states|usa|u\.s\.|uk|britain|england|scotland|ireland|canada|australia|"
    r"new zealand|india|germany|france|spain|italy|netherlands|sweden|norway|denmark|"
    r"finland|poland|czech|austria|switzerland|belgium|portugal|greece|israel|japan|"
    r"china|korea|brazil|mexico|argentina|chile|south africa|nigeria|kenya|pakistan|"
    r"bangladesh|nepal|bhutan|sri lanka|philippines|indonesia|malaysia|singapore|"
    r"vietnam|thailand|turkey|russia|ukraine)\b"
    r"|\b(british|american|canadian|australian|german|french|indian|nepali|bhutanese)\b"
    # US states. "I'm in Ohio" tells us the jurisdiction, so an answer citing
    # FCRA or a state ombudsman is correct there and must not be rejected.
    r"|\b(alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|"
    r"florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|"
    r"maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|"
    r"nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|"
    r"north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|"
    r"south dakota|tennessee|texas|utah|vermont|virginia|washington|west virginia|"
    r"wisconsin|wyoming)\b"
    # Explicit self-disclosure, e.g. "I'm in Berlin" / "I live in Kathmandu".
    r"|\b(i'?m in|i live in|i'?m from|based in)\s+[A-Z][a-z]+",
    re.I)

# A phone number only matters when the answer is about care, so the gate does not
# fire on an answer that names 1984 or a dose of 988 mg.
CARE_CONTEXT = re.compile(
    r"(crisis|suicid|harm|hurt|safe|emergency|helpline|hotline|call|support|"
    r"therapist|doctor|hospital|police|abuse|overdose|relaps)", re.I)
