"""Conservative single-word English lemmatization, with an optional dictionary index."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class LemmaResult:
    surface: str
    lemma: str
    changed: bool


# These are commonly looked up as headwords in their own right.
PROTECTED = frozenset("""
morning evening building meeting feeling meaning nothing something anything everything during interesting
business glass class pass news series species analysis basis focus status bus gas plus this yes
spring string ring bring thing king sing wing swing ceiling clothing beginning ending wedding shopping
training painting learning understanding warning amazing exciting boring
willing living missing housing parking dining waiting opening greeting crossing promising engineering
physics mathematics politics economics ethics tennis chess address process express success progress access
us his as isthmus thus always sometimes perhaps towards across unless loss chaos crisis thesis
axis lens bonus campus virus genius citrus apparatus census enormous dangerous continuous nervous serious
red bed ledge seed need speed indeed hundred tired wicked naked beloved talented skilled united advanced
""".split())

# Each group starts with the lemma. Keep irregular forms explicit so conversion stays inspectable.
_GROUPS = """
be am is are was were been being;have has had having;do does did done doing;go goes went gone going
arise arose arisen;awake awoke awoken;bear bore borne born;beat beaten;become became;begin began begun beginning
bend bent;bet betted;bind bound;bite bit bitten;bleed bled;blow blew blown;break broke broken;breed bred
bring brought;build built;burn burnt;burst bursting;buy bought;catch caught;choose chose chosen choosing
cling clung;come came coming;cost costing;creep crept;deal dealt;dig dug digging;draw drew drawn;dream dreamt
drink drank drunk;drive drove driven driving;eat ate eaten;fall fell fallen;feed fed;feel felt;fight fought
find found;flee fled;fly flew flown flies;forbid forbade forbidden;forget forgot forgotten forgetting
forgive forgave forgiven;freeze froze frozen;get got gotten getting;give gave given giving;grow grew grown
hang hung;hear heard;hide hid hidden hiding;hit hitting;hold held;hurt hurting;keep kept;know knew known
lay laid;lead led;lean leant;leap leapt;learn learnt;leave left leaving;lend lent;let letting;lie lay lain lying
light lit;lose lost losing;make made making;mean meant;meet met;pay paid;put putting;read reads;ride rode ridden riding
rise rose risen rising;run ran running runs;say said says;see saw seen seeing;seek sought;sell sold;send sent
set setting;shake shook shaken shaking;shine shone;shoot shot;show shown;shrink shrank shrunk;shut shutting
sing sang sung;sink sank sunk;sit sat sitting;sleep slept;slide slid sliding;smell smelt;speak spoke spoken
spend spent;spin spun spinning;spit spat spitting;split splitting;spread spreading;stand stood;steal stole stolen
stick stuck;sting stung;strike struck stricken;swear swore sworn;sweep swept;swim swam swum;swing swung
take took taken taking;teach taught;tear tore torn;tell told;think thought;throw threw thrown;understand understood
wake woke woken;wear wore worn;win won winning;wind wound;write wrote written writing
withdraw withdrew withdrawn;undertake undertook undertaken;overcome overcame;oversee oversaw overseen
outgrow outgrew outgrown;rewrite rewrote rewritten;undo undid undone;misunderstand misunderstood
mistake mistook mistaken;prove proven;sew sewn;sow sown;wake waked;weave wove woven
bless blest;foresee foresaw foreseen;forgive forgiving;forgo forewent forgone;overtake overtook overtaken
shine shining;show showed;sneak snuck;spell spelt;spill spilt;spoil spoilt;stink stank stunk;strive strove striven
dive dove;draw drawing;wear wearing;deal dealing;dream dreaming;die died dies dying;tie tied ties tying
child children;man men;woman women;person people;foot feet;tooth teeth;goose geese;mouse mice;louse lice
ox oxen;life lives;knife knives;wife wives;wolf wolves;calf calves;half halves;leaf leaves;loaf loaves
shelf shelves;self selves;thief thieves;elf elves;scarf scarves;hoof hooves;safe safes;potato potatoes
tomato tomatoes;hero heroes;echo echoes;bus buses;quiz quizzes;axis axes;analysis analyses;crisis crises
basis bases;thesis theses;datum data;medium media;phenomenon phenomena;criterion criteria;index indices
matrix matrices;vertex vertices;appendix appendices;bacterium bacteria;fungus fungi;cactus cacti
alumnus alumni;stimulus stimuli;nucleus nuclei;diagnosis diagnoses;hypothesis hypotheses;parenthesis parentheses
good better best;bad worse worst;far farther farthest further furthest;little less least;many more most
old elder eldest older oldest;big bigger biggest;small smaller smallest;large larger largest;happy happier happiest
fast faster fastest;high higher highest;low lower lowest;easy easier easiest;early earlier earliest
hard harder hardest;young younger youngest;long longer longest;strong stronger strongest;hot hotter hottest
nice nicer nicest;great greater greatest;pretty prettier prettiest;heavy heavier heaviest;busy busier busiest
use used using;swim swimming;hurry hurried;lie lies;pie pies;shoe shoes;move moved
"""
_IRREGULAR = {
    form: lemma
    for group in re.split(r"[;\n]", _GROUPS.strip())
    for lemma, *forms in [group.split()]
    for form in forms
    if form not in PROTECTED
}
_SILENT_E = frozenset("""
use love like live move save give make take come become write drive choose hope close dance ride rise
bake hate smile share change chase care create improve receive believe provide require manage achieve decide
arrive include leave imagine continue prepare produce argue complete describe invite
place notice reduce increase trade serve remove realize translate replace compare name face hide wake raise
agree phone die type breathe solve lose exercise relate bake date cause please refuse
""".split())
_WORD = re.compile(r"[a-z]+")


def _regular(word: str) -> str:
    if len(word) > 4 and word.endswith(("ies", "ied")):
        return word[:-3] + "y"
    if word.endswith(("sses", "shes", "ches", "xes", "zes")) and len(word) > 4:
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is", "ous")):
        return word[:-1]
    for suffix in ("ing", "ed"):
        if word.endswith(suffix) and len(word) >= len(suffix) + 3:
            stem = word[:-len(suffix)]
            if stem[-1] == stem[-2] and stem[-1] in "bdgmnprtz":
                return stem[:-1]
            if stem + "e" in _SILENT_E or stem.endswith("iz"):
                return stem + "e"
            return stem
    return word


def lemmatize_english_word(
    word: str, *, exchange_lookup: Callable[[str], str | None] | None = None
) -> LemmaResult:
    """Preserve the trimmed selection for display and use lowercase English keys."""
    surface = word.strip()
    key = surface.lower()
    if not _WORD.fullmatch(key):
        return LemmaResult(surface, surface, False)
    if key in PROTECTED:
        return LemmaResult(surface, key, False)
    exact = exchange_lookup(key) if exchange_lookup else None
    if exact and _WORD.fullmatch(exact.strip().lower()):
        lemma = exact.strip().lower()
    else:
        lemma = _IRREGULAR.get(key) or _regular(key)
    return LemmaResult(surface, lemma, key != lemma)
