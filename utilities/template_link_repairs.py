"""Recognize verified link-target expansions of two English Wikipedia templates."""

from dataclasses import dataclass
import re


FOOTBALL_POSITION = "football_position"
PARTY_COLOR = "party_color"
POSITION_HEADERS = {"p", "pos", "pos.", "position", "positions"}
DIRECT_POSITION_CODES = {"GK", "DF", "MF", "FW"}
POSITION_TARGETS = {
    "GK": "Goalkeeper (association football)",
    "DF": "Defender (association football)",
    "MF": "Midfielder",
    "FW": "Forward (association football)",
    "AM": "Attacking midfielder",
    "CB": "Centre back",
    "CF": "Centre forward",
    "CM": "Centre midfielder",
    "DM": "Defensive midfielder",
    "FB": "Defender (association football)#Full_back",
    "LB": "Left back",
    "LM": "Left midfielder",
    "LW": "Left winger (football)",
    "RB": "Right back",
    "RM": "Right midfielder",
    "RW": "Right winger (football)",
    "RWB": "Right wingback",
    "SS": "Deep-lying forward",
    "ST": "Forward (association football)#Striker",
    "WI": "Winger (football)",
}
VERIFIED_PARTY_COLORS = {
    "Conservative Party (South Africa)",
    "Democratic Party (South Africa)",
    "Independent politician",
    "National Party (South Africa)",
    "New Republic Party (South Africa)",
    "Progressive Federal Party",
}
SINGLE_ARGUMENT = re.compile(r"\{\{([A-Za-z_ ]+)\|([^{}\[\]<>|\r\n]+)\}\}")


@dataclass(frozen=True)
class TemplateLinkRepair:
    kind: str
    candidates: tuple[str, ...]
    corroborated: bool = False


def _arguments(raw):
    match = SINGLE_ARGUMENT.fullmatch(raw.strip())
    if not match:
        return "", ""
    template, argument = (" ".join(part.replace("_", " ").split()) for part in match.groups())
    return template[:1].upper() + template[1:], argument


def party_color_title(raw):
    """Return a named party from the verified single-argument color templates."""
    template, argument = _arguments(raw)
    if template == "Party color" and argument in VERIFIED_PARTY_COLORS and argument != "Independent politician":
        return argument
    return ""


def template_link_repair(raw, text, header):
    """Return the verified expansion and whether it names the visible football role."""
    template, argument = _arguments(raw)
    if template == "Party color" and argument in VERIFIED_PARTY_COLORS:
        return TemplateLinkRepair(PARTY_COLOR, ())
    if template == "Fb position" and (target := POSITION_TARGETS.get(argument)):
        corroborated = (argument in DIRECT_POSITION_CODES and text.strip().casefold() == argument.casefold()
                        and header.strip().casefold() in POSITION_HEADERS)
        return TemplateLinkRepair(FOOTBALL_POSITION, (target,), corroborated)
    return None
