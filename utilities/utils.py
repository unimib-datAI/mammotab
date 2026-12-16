import re
from html import unescape
import wikitextparser as wtp
from bs4 import BeautifulSoup


_DISPLAY_TEMPLATE = re.compile(
    r"\{\{(?:abbr\s*\|\s*([^|{}]+)\|[^{}]*|small\s*\|\s*([^|{}]+))\}\}", re.I
)


def _lost_link_label(raw):
    """Recover a single visible link when markup cleanup lost its entire label."""
    parsed = wtp.parse(raw)
    if len(parsed.wikilinks) != 1 or parsed.get_tags("ref"):
        return ""
    link = parsed.wikilinks[0]
    if link.target.strip().lower().startswith(("file:", "image:", "category:", "help:")):
        return ""
    label = link.text if link.text is not None else link.target
    label = _DISPLAY_TEMPLATE.sub(lambda m: m[1] or m[2], label)
    label = re.sub(r"<br\s*/?>", " ", label, flags=re.I).replace("'''", "").replace("''", "")
    literal = re.fullmatch(r"<nowiki>([^<>]+)</nowiki>", label.strip(), re.I)
    if literal:
        label = literal[1]
    if any(token in label for token in ("{{", "}}", "[[", "]]", "|")):
        return ""
    # A title in angle brackets can look like a tag to an HTML parser.
    if ("<" in label or ">" in label) and not re.fullmatch(r"<[^<>\s/]+°[^<>\s/]+>", label):
        return ""
    return " ".join(unescape(label).split())

def normalize_links(text):
    text = text.strip().replace(' ', '_')
    try:
        text = text[0].capitalize() + text[1:]
    except IndexError:
        return text
    return text

def clean_cell(string):
    string = str(string)  # Ensure the input is a string
    if "/ref]>" in string:
        string = re.sub(r"\]<\[https?://[^\s\]]+\s+/ref\]>\s*$", "", string)
    if '<' not in string and '&' not in string:
        # No HTML tag or character reference can start in this cell.
        clean = string.strip()
    else:
        try: # soup may throw errors if the string is not correctly encoded
            soup = BeautifulSoup(string, 'html.parser')
        except:
            return ''

        # CE1 RULE Remove tags but keep their content
        for tag in soup(['sup', 'ref', 'span', 'sub', 'code', 'small', 'poem']):
            tag.unwrap()

        # CE2 RULE Remove breaks and convert to space
        for br in soup.find_all('br'):
            br.replace_with(' ')

        # CE3 RULE Remove all tags and join different parts of the text with a space
        clean = soup.get_text(separator=' ').strip()

    # CE4 RULE removing "{{formatnum:"" and "}}" from strings
    clean = re.sub(r"{{formatnum:(.*?)}}", r"\1", clean)

    # Parse remaining wikitext
    clean = wtp.parse(clean).plain_text()

    # CE5 RULE remove the † symbol
    clean = clean.replace('†','')

    # CE6 RULE Remove text between brackets
    clean = re.sub(r"(.*?)\[\[(.*?)\]\]", r"\1", clean)
    clean = re.sub(r"(.*?)\{\{(.*?)\}\}", r"\1", clean)
    clean = re.sub(r"(.*d)\{\{(.*?)\}\}", r"\1", clean)

    # CE7 RULE Final cleaning
    clean = clean.replace('\xa0', ' ').replace('&nbsp;', ' ').replace('&amp;', '&').replace('&ndash;', '-').replace('–', '-').replace(u'\u2013','-')

    # CE8 RULE Remove any remaining artifacts
    clean = clean.replace('{{}}', '').replace('[[]]', '').replace('()', '').replace('"', '').replace("''", '')

    # CE9 RULE Remove leading and trailing spaces
    clean = clean.strip()
    if not clean and "[[" in string:
        clean = _lost_link_label(string)

    # CE10 RULE Handle specific page types
    clean_lower = clean.lower()
    if 'file:' in clean_lower:
        return 'IMAGE'
    if 'help:' in clean_lower:
        return 'HELP_PAGE'
    if 'wikipedia:wikiproject' in clean_lower:
        return 'WIKI_PROJ_PAGE'

    return clean
