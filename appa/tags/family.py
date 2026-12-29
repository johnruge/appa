"""Job family: the kind of work, read from the title.

Rules are tried in order and the first one that matches wins, so specific phrases ("data engineer",
"security engineer", "sales engineer") come before the broad ones ("engineer"). A title no rule
recognises stays `other`, and so do titles whose kind of work is unclear ("Systems Engineer",
"Product Engineer", "Research Engineer" are software at one company and hardware at the next).
"Engineering Manager" is unclear in the same way, and common enough that the posting's own words settle it
(`engineering_manager`): someone runs a web team, someone else runs highway projects.
Bracketed asides and ids ("(R6214)", "#5953") are dropped first.
"""

from __future__ import annotations

import re

from appa.tags.text import around

FAMILIES = (
    "software", "data_ml", "it_security", "hardware", "engineering", "product", "design", "science_research",
    "sales", "marketing", "customer_support", "operations", "finance_accounting", "legal", "people_hr",
    "healthcare", "education", "consulting", "admin", "trades_manufacturing", "retail_hospitality",
    "media_writing", "other",
)  # fmt: skip

RULES = [
    ("legal", r"\blegal\b|\battorney\b|\blawyer\b|\bcounsel\b|\bparalegal\b|\bsolicitor\b|\bcompliance\b|"
              r"\bregulatory (?:affairs|compliance|counsel)\b|\blitigation\b|\bcontract review\b"),
    ("people_hr", r"\brecruit(?:er|ing|ment)\b|\btalent (?:acquisition|partner|sourc\w+)\b|\bsourcer\b|"
                  r"\bhuman resources\b|\bhr (?:generalist|business partner|manager|specialist|coordinator)\b|"
                  r"\bhrbp\b|\bpeople (?:operations|ops|partner)\b|\bbenefits (?:specialist|analyst|manager)\b|"
                  r"\bbenefits and\b"),
    ("design", r"\b(?:product|ux|ui|user experience|interaction|visual|graphic|brand|motion|industrial|web|"
               r"instructional|cmf industrial) design(?:er)?\b|\bux\b|\bui/ux\b|\bdesigner\b(?!/architect)|"
               r"\bart director\b|\billustrator\b|\banimator\b"),
    ("data_ml", r"\bdata (?:scien\w+|engineer\w*|analy\w+|architect|platform)\b|\bmachine learning\b|\bml\b|"
                r"\bmle\b|\bmlops\b|\bdeep learning\b|\bai/ml\b|\b(?:ai|ml|nlp) (?:engineer|scientist|researcher)\b|"
                r"\bapplied scientist\b|\banalytics engineer\b|\bbusiness intelligence\b|\bbi (?:analyst|engineer|"
                r"developer)\b|\bstatistician\b|\bnlp\b|\bcomputer vision\b|\bprompt engineer\b"),
    ("science_research", r"\bresearch scientist\b|\bresearcher\b|\bresearch associate\b|"
                         r"\bbiochem\w*|\bbiolog\w+|\bchemist\b|\bphysicist\b|\bpostdoc\w*|\bpost-?doctoral\b|"
                         r"\bbioinformatic\w*|\bepidemiolog\w+|\bneuroscien\w+|\bgeolog\w+|\bscientist\b"),
    ("it_security", r"\bsecurity engineer\b|\bsecurity (?:analyst|architect|operations|researcher)\b|\bcyber\w*|"
                    r"\binformation security\b|\binfosec\b|\bsoc analyst\b|\bpenetration\b|\bdevsecops\b|"
                    r"\bnetwork(?:ing)? (?:engineer|administrator|technician|analyst|architect)\b|"
                    r"\bit (?:support|specialist|"
                    r"technician|analyst|administrator|engineer|operations)\b|\bhelp ?desk\b|\bservice desk\b|"
                    r"\bdesktop support\b|\bsys(?:tems?)? ?admin\w*|\bdatabase administrator\b|\bpki\b"),
    ("customer_support", r"\bcustomer (?:success|support|service|experience|care)\b|\bclient (?:success|"
                         r"experience|support)\b|\b(?:technical |dedicated |customer )?support engineer\b|"
                         r"\bsupport (?:specialist|agent|representative|associate)\b|\bmember service\w*\b|"
                         r"\bcustomer solutions engineer\b|\btechnical solutions engineer\b|\bcall cent\w+|"
                         r"\bcontact cent\w+"),
    ("sales", r"\bsales\b(?! (?:associate|floor))|\baccount (?:executive|manager)\b|\bsdr\b|\bbdr\b|"
              r"\bbusiness development\b|\bpre-?sales\b|\bcustomer engineer\b|\bterritory (?:manager|"
              r"representative)\b|\binside sales\b|\bgo-to-market engineer\b|\brelationship manager\b|"
              r"\bgifts officer\b|\bfundrais\w+"),
    ("product", r"\bproduct (?:manager|management|owner|lead)\b|\bhead of (?:\w+ )?product\b|\bdirector of product\b|"
                r"\btechnical program manager\b|\bapm\b"),
    ("software", r"\bsystems reliability engineer\w*|"
                 r"\bsoftware\b|\bsde\b|\bswe\b|\bsdet\b|\b(?:front|back)[- ]?end\b|\bfull[- ]?stack\b|"
                 r"\bdeveloper\b|\bprogrammer\b|\bdevops\b|\bqa (?:automation )?engineer\b|"
                 r"\b(?:test )?automation engineer\b|\bsite reliability\b|\bsre\b|\bforward deployed\b|"
                 r"\bplatform engineer\b|\binfrastructure engineer\b|\bcloud (?:engineer|architect)\b|"
                 r"\b(?:ios|android|mobile|web|frontend|backend|firmware|embedded|game|compiler|kernel|"
                 r"distributed systems|founding|python|java|golang|rust|c\+\+) engineer\b|"
                 r"\bmember of technical staff\b|"
                 r"\bhead of engineering\b"),
    ("hardware", r"\b(?:hardware|electrical|electronics?|asic|fpga|analog|rtl|silicon|chip|vlsi|pcb|rf|antenna|"
                 r"cpu|gpu|soc|power integrity|signal integrity|mask design|physical design|design verification|"
                 r"formal verification|physical verification|electronic warfare)\b[\w\s/-]{0,30}\bengineer"),
    ("engineering", r"\b(?:mechanical|mechatronics?|aerospace|aeronautical|civil|structural|chemical|process|"
                    r"manufacturing|industrial|materials?|nuclear|biomedical|controls?|robotics?|optical|"
                    r"reliability|quality|environmental|petroleum|thermal|propulsion|avionics|flight test|"
                    r"welding|tooling|test|field|mep|commissioning|safety|design release|integration|"
                    r"aerostructures|cae)\b[\w\s&/-]{0,25}\bengineer\w*|\bengineering (?:intern|co-?op)\w*"),
    ("healthcare", r"\bnurs(?:e|ing)\b|\brn\b|\blpn\b|\bcna\b|\bphysician\b|\bsurg\w+|\bclinical\b|\bclinician\b|"
                   r"\btherap(?:ist|y)\b|\bpharmac\w+|\bmedical\b|\bmedicine\b|\bdental\b|\bdentist\b|\bpatient\b|"
                   r"\bhealthcare\b|\bcaregiver\b|\bparamedic\b|\bemt\b|\bradiolog\w+|\bsonograph\w+|\bphlebotom\w+|"
                   r"\bveterinar\w+|\bpsychiatr\w+|\bpsycholog\w+|\bsocial worker\b|\blcsw\b|\bbcba\b|"
                   r"\bdietitian\b|\bmental health\b|\bbehavior technician\b|\bcase manager\b"),
    ("education", r"\bteacher\b|\bteaching\b|\btutor\b|\binstructor\b|\bprofessor\b|\blecturer\b|\beducator\b|"
                  r"\bcurriculum\b|\blibrarian\b|\bchild ?care (?:teacher|worker)\b|\bpreschool\b"),
    # "audit" alone is not enough: "SAP Data Transfer and Audit Consultant" is consulting
    ("finance_accounting", r"\bfinanc\w+|\baccountant\b|\baccounting\b|\bauditors?\b|"
                           r"\b(?:internal|external|financial|sox|it|tax) audit\w*|"
                           r"\baudit (?:manager|associate|senior|analyst|supervisor|director|partner|staff|"
                           r"specialist|lead)\b|\btax\b|\btreasury\b|"
                           r"\bcontroller\b|\bfp&a\b|\bbookkeep\w+|\bpayroll\b|\binvestment\b|\bbank(?:er|ing)\b|"
                           r"\bunderwrit\w+|\btrader\b|\bportfolio manager\b|\bequity research\b|\bwealth\b|"
                           r"\bcpa\b|\baccounts (?:payable|receivable)\b|\bactuar\w+|\bcredit analyst\b|\bloan\b"),
    ("marketing", r"\bmarketing\b|\bseo\b|\bcommunications\b|\bpublic relations\b|\bsocial media\b|"
                  r"\bbrand (?:manager|strategist)\b|\bevents? (?:manager|coordinator)\b|\bspecial events\b|"
                  r"\bdemand gen\w*|\bgrowth marketing\b"),
    ("media_writing", r"\breporter\b|\bjournalist\b|\beditor\b|\beditorial\b|\bwriter\b|\bcopywriter\b|"
                      r"\bproducer\b|\bfilmmaker\b|\bvideographer\b|\bphotographer\b|\bproduction assistant\b"),
    ("trades_manufacturing", r"\btechnician\b|\bmechanic\b|\belectrician\b|\bplumber\b|\bwelder\b|\bmachinist\b|"
                             r"\bcarpenter\b|\bhvac\b|\binstaller\b|\bassembler\b|\bproduction (?:operator|associate|"
                             r"worker|trainer)\b|\bmaintenance\b|\bforeman\b|\bcnc\b|\bqc inspector\b|\blaborer\b"),
    ("retail_hospitality", r"\bcook\b|\bchef\b|\bbarista\b|\bbartender\b|\bhousekeep\w+|\bdishwasher\b|"
                           r"\brestaurant\b|\bhotel\b|\bcashier\b|\bstore (?:associate|manager)\b|\bretail\b|"
                           r"\bsales associate\b|\bfood (?:services?|& beverage|and beverage)\b|\bcrew member\b|"
                           r"\bbaker\b|\bvalet\b"),
    ("operations", r"\boperations (?:manager|associate|analyst|coordinator|specialist)\b|\bsupply chain\b|"
                   r"\blogistic\w+|\bprocurement\b|\bbuyer\b|\bpurchasing\b|\bwarehouse\b|\binventory\b|"
                   r"\bfulfil+ment\b|\bmerchandis\w+|\bproject manager\b|\bprogram manager\b|\bdispatch\w*|"
                   r"\bfleet (?:manager|coordinator)\b|\bfacilities\b"),
    ("admin", r"\b(?:executive|administrative|admin|office|personal|virtual) assistant\b|\breceptionist\b|"
              r"\boffice (?:manager|coordinator|administrator)\b|\bfront desk\b|\bdata entry\b|\bsecretary\b|"
              r"\badministrative\b|\bproject administrator\b"),
    ("consulting", r"\bconsultant\b|\bconsulting\b|\bmanagement consult\w+|\badvisory\b"),
]  # fmt: skip
# More titles that are clear on their own, checked by hand against real job boards. Added to the end of each
# family's rule, so the order of families above still decides.
MORE = {
    "people_hr": r"\bhr\b|\bemployee relations\b|\bpeople business partner\b|\btalent coordinator\b",
    "design": r"\bcreative director\b",
    "science_research": r"\bhydrogeolog\w+|\barchaeolog\w+|\beconomist\b",
    "it_security": r"\bdba\b|\bsap (?:basis|security|hana)\b|\b(?:business )?applications? administrator\b|"
    r"\b(?:servicenow|salesforce|erp|workday) administrator\b|"
    r"\bit (?:manager|director|lead|systems (?:engineer|administrator|analyst))\b|"
    r"\binformation systems? security\b|\bisso\b|\bvulnerability (?:management|analyst|engineer)\b",
    "sales": r"(?<!software )(?<!infrastructure )(?<!platform )(?<!data )(?<!deployed )(?<!deployed ai )"
    r"(?<!partner )\bsolutions? engineer(?:s|ing)?\b(?![\w\s,()-]{0,30}\b(?:intern|internship|co-?op)\b)|"
    r"\baccount engineer\b|\baccount director\b|\baccount management\b|"
    r"\brenewals? (?:manager|specialist|representative)\b|\bpartner manager\b|\benterprise accounts\b",
    "engineering": r"\b(?:geotechnical|transportation|traffic|water|wastewater|water/wastewater|water resources|"
    r"hydraulic|substation|transmission(?: line)?|distribution|power systems?|fire protection|gnc|"
    r"guidance,? navigation(?:,? and| &) control|fuel systems?|resident|grid modernization|drainage|"
    r"supplier industrialization|stormwater|telecom(?:munications)? outside plant)\b"
    r"[\w\s&/-]{0,20}\bengineer\w*|\b(?:civil|construction|substation|transmission) inspector\b|"
    r"\bbim (?:coordinator|manager|modeler|specialist)\b|\b(?:structural|civil) eit\b|\bdrafter\b|"
    r"\bconstruction manager\b",
    "healthcare": r"\b(?:ct|mri|ultrasound|mammography|radiologic|nuclear medicine|echocardiograph\w*|cardiovascular|"
    r"surgical|x-ray|vascular) technologist\b|\brespiratory\b|\bpolysomnograph\w*|\bspeech[- ]language\b|"
    r"\bhospice\b|\bdiagnostic imaging\b|\bchild life specialist\b",
    "marketing": r"\bmarket manager\b|\babm\b|\baccount[- ]based marketing\b",
    "trades_manufacturing": r"\b(?:quality|qa|qc) inspector\b|\b(?:machine|heavy equipment|equipment) operator\b|"
    r"\bproduction supervisor\b",
    "operations": r"\bschedul(?:er|ing)\b(?![\w\s&/,-]{0,40}\b(?:engineer|developer|algorithm|software|consultant))|"
    r"\b(?:production|material|materials|demand|supply) planner\b|"
    r"\bsourcing (?:specialist|manager|engineer|analyst|lead)\b|\bsupply manager\b|\bproject controls\b|"
    r"\border management\b|\bmaterial handler\b|\bproject coordinator\b",
}
RULES = [(k, re.compile(f"{p}|{MORE[k]}" if k in MORE else p, re.I)) for k, p in RULES]
_AFTER_ENGINEERING = [k for k, _ in RULES].index("engineering") + 1

ENGINEERING_MANAGER = re.compile(r"\bengineering (?:manager|mgr)\b", re.I)
# Words that show what an engineering manager's team builds. "Hardware", "vehicles" and "tooling" are left out:
# software teams at robotics and AI companies say them all the time.
SOFTWARE_WORK = re.compile(
    r"\bsoftware\b|\b(?:back|front)[- ]?end\b|\bfull[- ]?stack\b|\bcodebases?\b|\bcode reviews?\b|\bmicroservices?\b|"
    r"\bAPIs?\b|\bkubernetes\b|\bdistributed systems\b|\bCI/CD\b|\bSaaS\b|\b(?:AWS|GCP|Azure)\b|\bcloud\b|\bpython\b|"
    r"\btypescript\b|\bjavascript\b|\bgolang\b|\bproduct engineer(?:s|ing)?\b|\bmachine learning\b|\bLLMs?\b|"
    r"\b(?:web|mobile) apps?\b|\btech(?:nology)? stack\b|\bproduction systems\b|\bdata pipelines?\b|\bdevelopers?\b|"
    r"\balgorithms?\b|\bopen[- ]source\b",
    re.I,
)
PHYSICAL_WORK = re.compile(
    r"\bcivil\b|\bhighways?\b|\broadways?\b|\bbridges\b|\bconstruction\b|\bmechanical\b|\bstructural\b|\bHVAC\b|"
    r"\bmanufactur\w+|\bfabricat\w+|\bmachining\b|\bweld\w*|\bCAD\b|\bsolidworks\b|\bprofessional engineer\b|"
    r"\bPE licen[sc]e\b|\baerospace\b|\bpropulsion\b|\bavionics\b|\belectrical\b|\bsubstations?\b|\bfactory\b|"
    r"\bassembl(?:y|ies)\b|\bpower plants?\b|\bmillwork\b",
    re.I,
)

ASIDE = re.compile(r"\((?:R\d+|\d+|[^)]*\d{3,}[^)]*)\)|#\d+|\b\d{3,}\s*-\s*")


def family(title: str) -> tuple[str, str]:
    """The job family the title names, and the words that said it ('other' and '' when none)."""
    t = ASIDE.sub(" ", title or "")
    # The main part first ("Software Engineer" in "Software Engineer, Legal"), then the whole title.
    main = re.split(r",|\s[-–—|:]\s|\(", t, maxsplit=1)[0]
    manager = ENGINEERING_MANAGER.search(main)
    for part in (main, t):
        # An engineering manager's other title words are the team's subject, not the kind of work: "Actuarial
        # Engineering Manager" isn't finance. So the rules after the engineering ones don't apply.
        for name, pat in RULES[:_AFTER_ENGINEERING] if manager else RULES:
            m = pat.search(part)
            if m:
                return name, m.group(0)
    return "other", ""


def engineering_manager(title: str, text: str) -> tuple[str, str]:
    """What a plain "Engineering Manager" title leaves open, from the posting: 'software' or 'engineering' and a
    quote, by which kind of work it talks about; 'other' and '' when it doesn't say. Two software words are
    enough unless physical work comes up more; physical work has to stand out, since many software companies
    sell to factories and builders."""
    if not ENGINEERING_MANAGER.search(title or ""):
        return "other", ""
    soft, hard = list(SOFTWARE_WORK.finditer(text or "")), list(PHYSICAL_WORK.finditer(text or ""))
    if len(soft) >= 2 and len(soft) >= len(hard):
        return "software", around(text, soft[0].start(), soft[0].end())
    if len(hard) >= 3 and len(hard) > 2 * len(soft):
        return "engineering", around(text, hard[0].start(), hard[0].end())
    return "other", ""
