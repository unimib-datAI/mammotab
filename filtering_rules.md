## RULES APPLIED TO TABLE CELLS

**CE1** remove the following html tags from the cell: 'sup', 'ref', 'span', 'sub', 'code', 'small', 'poem'

**CE2** convert 'br' tags into spaces removing the newlines

**CE3** remove all tags and join different parts of the text with a space

**CE4** remove "{{formatnum:" and "}}" from strings

**CE5** remove †

**CE6** remove text between brackets and manage the case (number)"text"

**CE7** replace common html artifacts '\xa0' -> ' ' -- '\&nbsp;' -> ' ' -- '\&amp;' -> '&' -- '\&ndash;' -> '-'

For link targets, decode HTML character references before looking up the
Wikipedia title and separating its section fragment.

**CE8** remove extra parenthesis like '{{}}' '[[]]' '()' and "

**CE9** remove leading and trailing spaces

**CE10** handle specific page types 'file:','help:','wikipedia:wikiproject'

MammoTab 3 also removes citations, note templates and explicitly hidden inline
spans before comparing a cell with its linked label. It keeps the visible
arguments of `nowrap`, `nobreak` and explicit-display `sort` templates. It
unwraps `small` when it surrounds the entire cell content. The link comparison
uses the whitespace and dagger cleanup applied to the displayed text.
In English locality columns, a main wikilink can identify the place when a
trailing `small` parenthesis gives a linked district. Links inside an
unrendered template cannot supply the entity for adjoining plain text.
Numeric scores in score or result columns keep their text when a wikilink
points to a section of a page for navigation.
In competition timelines with distinct year columns, placements and round
shorthand keep their text when their links navigate to annual editions.
In tournament timelines with a retained result link, a placement or round code
stays unresolved when the row identifies a linked tournament and the target
article begins with a year from the header.
In English cycling rosters, a retirement or non-start code in a position
column keeps its displayed text and link. When the stage agrees with the code
and the link points to the roster's race, the cell stays unresolved.
In cycling and badminton tables with years across the columns, placements and
result codes stay unresolved when the linked race or tournament and its
edition share the sport and the edition agrees with the year heading.
In an Olympic daily calendar, a dot stays unresolved when its link points to
the discipline in the same row or to one of that discipline's events.
In English sports tables, an exact group or round name in a `Stage`, `Progress`
or `Round` column can link to a section of a broader competition. The cell
keeps its text and link. It stays unresolved when the source and destination
describe the same sport and the named phase has no exact section match.
In California State Assembly district tables, a person name in a member
column can redirect to a district article. The cell stays unresolved when the
resolved item is the electoral district and the displayed name denotes a member.
In match tables, markers such as `H`, `A` and `Neutral` stay literal in the
match-side column. A named stadium keeps its original link.
`sortname` cells with plain name arguments keep the displayed name and follow
the template's explicit target, disambiguation and `nolink` options.
English Wikipedia cells whose content is a `flag` or default `flag country`
template use the link from the Country data supplied in the input XML and
keep the displayed country name or abbreviation.
A `flagicon` next to an exact country name can supply its link in a Country,
Headquarters or Nationality column when the Country data template agrees.
English College, Home City, Locale and Religious Group cells can keep a single
article link next to a `File` or `Image` embed with only a pixel size. A caption,
additional image option or second article link keeps the cell ambiguous.
When the parser treats the pipe in a wikilink as an attribute separator, the
original cell restores the link and label once it confirms the exact suffix.
Election tables can be parsed independently when source cell spans prove that
the article parser omitted an empty color swatch and its adjacent party cell.
Link targets with MediaWiki title comments, direction marks or verified ʻokina
templates are checked again against the Wikipedia catalog before assigning NIL.
Verified templates for dashes and transliteration marks are restored in their
original position. A name must match the restored title and its column role.
An explicit alias separated by `{{!}}` keeps its visible text when the stored
cell matches the original markup. The linked entity also needs evidence that
its identity agrees with the alias and the column role.
Verified football position templates can identify the four basic roles when the
visible abbreviation and column heading agree. Verified party color anchors and
existing pages without sufficient identity evidence remain unresolved.
English table headings keep the visible abbreviation from `Abbr` and
`Abbreviation`. A Name (birth–death) column keeps a single explicit article link
when a separate line supplies the lifespan or birth year.
A redirect to an article section keeps the QID of the specifically named entity
when the section evidence identifies it. The article QID requires the visible
label to name the article itself.
An actor named in a family article section can use the actor's QID when an exact
section redirect, a unique English label, and the Wikidata occupation agree.
In a job column, an occupational label next to an organization's link can use
the exact occupation article when its primary label and direct type agree.
Grouped by-election section links stay unresolved when the section has no
verified item. A stadium redirect that only identifies a sports team also stays
unresolved.
In State and Country columns, a link to a gubernatorial election or national
economy can identify the visible jurisdiction when its canonical title and a
unique direct Wikidata claim agree. A park linked through a municipality's
Sights section needs its own exact name, park type and administrative evidence.
A soundtrack album named in a cell stays unresolved when its link resolves to
the film through its Soundtrack section.
A G abbreviation in a basketball position column can resolve to the guard
item when its authored Wikipedia title, section redirect, and Wikidata sport
agree. The guard item's direct subclass statement can support the basketball
position column type.

## RULES APPLIED TO TABLE COLUMNS

**CO1** remove when more than half are empty ( '', ' ', '-' )

**CO2** remove all columns containing only one repeated value

**CO3** remove columns containing only Qids

**CO4** remove first word when repeated in the column

For a film composer column, Wikidata credits can support its type even where
the composer is plain text. A soundtrack table can use exact film titles and
years from linked records in another table on the same Wikipedia page.
An unlinked Driver column in a known motor-racing roster can use a racing
driver CTA when exact person names and their Wikidata occupations meet the
coverage threshold.
An Episode or qualifying Group column can retain its displayed values while
excluding whole-season or whole-competition types from the column evidence.

## RULES APPLIED TO TABLE ROWS

**TR1** remove when more than half are empty ( '', ' ', '-' )

**TR2** remove rows containing only one repeated value. Keep rows in which
the same displayed value explicitly links to distinct articles.
Repeated `Campaign` buttons in unheaded presidential election layouts are
navigation when the targets corroborate links to individual campaigns.

**TR3** remove rows where total appears in at least two unlinked cells. A wiki
link can identify a named entity whose label includes “Total”.

**TR4** TODO, remove rows with most of the cells empty
