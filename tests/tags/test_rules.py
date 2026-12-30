"""The tag rules on small, made-up postings: each rule fires on explicit wording and stays quiet otherwise."""

from __future__ import annotations

from datetime import date

import pytest

from appa.tags import VERSION, Posting, Tags, dates, family, jobtype, pay, place, sponsorship, tag, years


def t(title="Software Engineer", text="", location="", **hints) -> Tags:
    """Tag a made-up posting."""
    return tag(Posting(title=title, text=text, location=location, hints=hints))


def test_empty_posting_has_only_defaults():
    """Nothing said means every tag stays at its default."""
    got = tag(Posting(title="Coordinator"))
    assert got.level == "unconfirmed" and got.sponsorship == "unknown" and got.workplace == "unknown"
    assert got.family == "other" and got.salary_min is None and got.evidence == ()
    assert VERSION >= 1


# ---- level and years ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "title, text, want",
    [
        ("Software Engineer Intern", "", "intern"),
        ("Intern Program Manager", "", "unconfirmed"),
        ("Senior Software Engineer", "", "senior"),
        ("Senior Living Coordinator", "", "unconfirmed"),
        ("Staff Nurse", "", "unconfirmed"),
        ("IV Infusion Nurse RN", "", "unconfirmed"),
        ("Software Engineer, New Grad", "", "new_grad"),
        ("Software Engineer, Early Career", "This is NOT a new grad role. 0-2 years.", "entry"),
        ("Junior Developer", "Requirements\n5+ years of experience with Java.", "mixed"),
        ("Data Analyst I", "", "entry"),
        ("Network Engineer II", "", "mid"),
        ("Engineer", "Requirements\n7+ years of professional experience.", "senior"),
        ("Engineer", "Requirements\n3-5 years of experience building APIs.", "mid"),
        ("Engineer", "Requirements\n1+ years of experience in data analysis.", "entry"),
        ("Engineer", "No prior experience is required.", "new_grad"),
        # early-career wording
        ("Software Engineer - Early Careers", "", "new_grad"),
        ("Early Professional, Civil Engineering", "", "new_grad"),
        ("Graduate Software Engineer (DV Commodities)", "", "new_grad"),
        ("2027 IC Graduate Talent Trainee", "", "new_grad"),
        ("2027 Quantitative Trader Graduate (DV Equities)", "", "new_grad"),
        ("AI & Cloud Infra Software Engineer (Fresh Grad)", "", "new_grad"),
        ("Member of Technical Staff (New Grad)", "", "new_grad"),
        ("Member of Technical Staff", "", "unconfirmed"),
        ("Graduate Research Assistant", "", "unconfirmed"),
        ("Graduate Dental Assistant", "", "unconfirmed"),
        ("Early Childhood Teacher", "", "unconfirmed"),
        # ladder rungs
        ("Software Engineer III", "", "mid"),
        ("Software Engineer 3", "", "mid"),
        ("Biller I", "", "entry"),
        ("Assembler 2", "", "mid"),
        ("Account Manager, Level 1", "", "entry"),
        ("DC Power Installer Level 4", "", "senior"),
        ("Subject Matter Expert III - Cyber", "", "mid"),
        ("Technician- Coater I (Crew B)", "", "entry"),
        ("Customer Engineer I-Shreveport", "", "entry"),
        ("Technician V-CAC2S", "", "senior"),
        # not rungs
        ("Service Desk Specialist (Tier I/II)", "", "unconfirmed"),
        ("Joint Terminal Attack Controller Instructor (JTAC-I)", "", "unconfirmed"),
        ("Project I&C Engineer", "", "unconfirmed"),
        ("Test Technician, 1st shift, Site 4", "", "unconfirmed"),
        ("5-Axis CNC Mill Machinist", "", "unconfirmed"),
        ("Vehicle Technician (4 Day Week)", "", "unconfirmed"),
        ("Title I Teacher", "", "unconfirmed"),
        ("Phase II Clinical Research Associate", "", "unconfirmed"),
        ("Full Stack Engineer (2–4 YOE)", "", "unconfirmed"),
        ("Transportation Engineer (5-15 Years)", "", "unconfirmed"),
        ("World War II Museum Docent", "", "unconfirmed"),
    ],
)
def test_level(title, text, want):
    """Title words first, then required years."""
    assert t(title, text).level == want


def test_level_hint_is_used_only_without_title_or_years():
    """The source's label fills in when the posting itself says nothing."""
    assert t("Engineer", level="entry").level == "entry"
    assert t("Senior Engineer", level="entry").level == "senior"
    assert t("Engineer", "Requirements\n6+ years of experience.", level="entry").level == "senior"


@pytest.mark.parametrize(
    "text, lo, hi",
    [
        ("Requirements\n3-5 years of experience in backend systems.", 3, 5),
        ("Requirements\n5+ years of experience; 8+ years preferred.", 5, None),
        ("Requirements\n4+ years building and shipping full-stack products.", 4, None),
        ("Requirements\nRecent graduate with up to 1 year of professional experience.", 0, 1),
        ("Requirements\nTwo years or less of relevant professional experience.", 0, 2),
        ("Preferred Qualifications\n5+ years of experience with Go.", None, None),
        ("Preferred Qualifications\nMinimum of 3 years of industry experience.", 3, None),
        ("Work Experience:\n5 years of experience required. 10 years of experience preferred.", 5, None),
        (
            "Bachelor's degree plus eight (8) years of experience (OR) a High School Diploma plus twelve (12) years of "
            "experience (OR) a Master's degree plus six (6) years of experience.",
            8,
            None,
        ),
        ("Bachelor's degree in Accounting, or 4 years of relevant experience. 3+ years of audit experience.", 3, None),
        ("Seven (7) years’ experience as a SWE is required.", 7, None),
        ("Founded 25 years ago, we have 10+ years in business.", None, None),
        ("We invest in people. 5+ years of experience in investment management.", 5, None),
        ("Internal candidates with 2.5+ years of experience at the firm will also be considered.", None, None),
    ],
)
def test_required_years(text, lo, hi):
    """The minimum required years, the Bachelor's path of a ladder, and wishes left out."""
    y = years.required_years(text)
    assert (y.min, y.max) == (lo, hi)


# ---- sponsorship, citizenship, clearance --------------------------------------------------------


@pytest.mark.parametrize(
    "text, want",
    [
        ("We are unable to sponsor visas for this role.", "no"),
        ("Must be authorized to work without sponsorship now or in the future.", "no"),
        ("Visa sponsorship is available.", "yes"),
        ("Must be authorized to work in the U.S.", "unknown"),
        (
            "You may need to receive technology under U.S. export laws without sponsorship for an export license.",
            "unknown",
        ),
        ("We sponsor visas, but we cannot sponsor visas for entry-level candidates.", "unknown"),
    ],
)
def test_sponsorship(text, want):
    """Only explicit wording about visa sponsorship counts."""
    assert sponsorship.sponsorship(text, "")[0] == want


def test_sponsorship_list_estimates_are_ignored():
    """'H-1B: Likely (estimate)' from a list is a guess, not the employer's word."""
    assert sponsorship.sponsorship("", "H-1B: Unlikely (swejoblists estimate)")[0] == "unknown"
    assert sponsorship.sponsorship("", "ineligible")[0] == "no"


@pytest.mark.parametrize(
    "text, want",
    [
        ("Must be a U.S. citizen.", "required"),
        ("United States Citizenship and position appropriate security clearance is required.", "required"),
        ("Requirements\nU.S. citizenship.\nPython.", "required"),
        ("Must be a U.S. citizen, Green Card holder, or have an Employment Authorization Document.", "not_mentioned"),
        ("Must be a U.S. citizen or permanent resident.", "not_mentioned"),
        (
            "Preferred Qualifications\nGo.\nITAR: To conform to U.S. export regulations, applicant must be a (i) U.S. "
            "citizen or national, (ii) lawful permanent resident.",
            "required",
        ),
        ("We do not discriminate based on age, citizenship, or veteran status.", "not_mentioned"),
    ],
)
def test_citizenship(text, want):
    """Citizenship-only (or U.S. person under export control) is required; citizen-or-resident is not."""
    assert sponsorship.citizenship("", text, "")[0] == want


@pytest.mark.parametrize(
    "text, want",
    [
        ("Active TS/SCI with polygraph.", "required"),
        ("Eligible to obtain and maintain an active U.S. Secret security clearance.", "required"),
        ("US Citizen and with an Top Secret security clearance", "required"),
        ("A security clearance is a plus.", "preferred"),
        ("No security clearance is required.", "not_mentioned"),
        ("Some roles may require a clearance.", "not_mentioned"),
    ],
)
def test_clearance(text, want):
    """'Ability to obtain' counts as required; soft and negated wording doesn't."""
    assert sponsorship.clearance("", text)[0] == want


# ---- workplace, country, region ------------------------------------------------------------------


@pytest.mark.parametrize(
    "location, text, hint, want",
    [
        ("Remote (United States)", "", "", "remote"),
        ("Seattle (hybrid)", "", "", "hybrid"),
        ("San Francisco; Onsite", "", "", "onsite"),
        ("San Francisco, CA or Remote (USA)", "", "", "remote"),
        ("Remote or Hybrid", "", "", "unknown"),
        ("New York, NY", "", "yes", "remote"),
        ("New York, NY", "We work remotely.", "no", "unknown"),
        ("New York, NY", "", "no", "unknown"),
        ("Austin", "#LI-Hybrid", "", "hybrid"),
        ("Austin", "We use a hybrid work model of 3 days in the office per week.", "", "hybrid"),
        ("Austin", "This is an in-office role and will require 5 days a week in our office.", "", "onsite"),
        ("Austin", "Telecommuting permitted up to 2 days per week.", "", "hybrid"),
        ("Austin", "Location and work model\n- Austin\n- On-site\n- 5 days in-office per week", "", "onsite"),
        (
            "Austin",
            "We offer two categories of work models. On-site Flex: 3+ days per week on-site. Virtual Flex: 1-2 days "
            "per week on-site.",
            "",
            "unknown",
        ),
        ("Austin", "Our office has a remote sensing lab.", "", "unknown"),
    ],
)
def test_workplace(location, text, hint, want):
    """The source's remote field, the location, then explicit wording; remote='no' doesn't mean onsite."""
    assert place.workplace("Engineer", location, text, hint)[0] == want


@pytest.mark.parametrize(
    "location, hint, want",
    [
        ("Sunnyvale, CA, USA", "", ("US", "CA")),
        ("San Jose", "", ("US", "CA")),
        ("New York, New York, United States", "", ("US", "NY")),
        ("Washington, District of Columbia, United States", "", ("US", "DC")),
        ("Seattle, WA; Minneapolis, Minnesota", "", ("US", None)),
        ("San Francisco, CA or Remote (USA)", "", ("US", None)),
        ("Remote (San Francisco, California, United States)", "", ("US", "CA")),
        ("Remote (Tbilisi, Georgia)", "Georgia", ("GE", None)),
        ("Peachtree Corners, Georgia, United States", "", ("US", "GA")),
        ("Remote (North America & Europe)", "", (None, None)),
        ("Hamburg, Hamburg", "Germany", ("DE", None)),
        ("US-OR-Tualatin (1034)", "", ("US", "OR")),
        ("Hyderabad Telangana India", "", ("IN", None)),
        ("Remote (Buenos Aires, Argentina; Yerevan, Armenia)", "", (None, None)),
        ("Remote", "", (None, None)),
    ],
)
def test_country_region(location, hint, want):
    """Country and state only when the location is clear and names one."""
    assert place.country_region(location, hint)[:2] == want


@pytest.mark.parametrize(
    "location, hint, want",
    [
        ("New York, NY", "", ("US", "US-NY", "US-NY/New York")),
        ("San Francisco, CA; New York, NY", "",
         ("US", "US-CA", "US-CA/San Francisco", "US-NY", "US-NY/New York")),
        ("Seattle, WA · Austin, TX", "", ("US", "US-TX", "US-TX/Austin", "US-WA", "US-WA/Seattle")),
        ("Mountain View, California, United States", "", ("US", "US-CA", "US-CA/Mountain View")),
        ("NYC", "", ("US", "US-NY", "US-NY/New York")),
        ("Washington, DC", "", ("US", "US-DC", "US-DC/Washington")),
        ("Winston-Salem, NC", "", ("US", "US-NC", "US-NC/Winston-Salem")),
        ("St. Louis, MO", "", ("US", "US-MO", "US-MO/St. Louis")),
        ("Hybrid - Chicago, IL", "", ("US", "US-IL", "US-IL/Chicago")),
        ("US-CA-San Jose", "", ("US", "US-CA", "US-CA/San Jose")),
        ("Remote (San Francisco, California, United States)", "", ("US", "US-CA", "US-CA/San Francisco")),
        ("Bangalore, Karnataka, India", "", ("IN", "IN/Bengaluru")),
        ("IN - Jaipur", "", ("IN", "IN/Jaipur")),
        ("Tbilisi, Georgia", "", ("GE", "GE/Tbilisi")),
        ("London", "United Kingdom", ("GB", "GB/London")),
        ("Remote (Buenos Aires, Argentina; Yerevan, Armenia)", "", ("AM", "AM/Yerevan", "AR", "AR/Buenos Aires")),
        # a state or country alone, or no place at all, names no city
        ("California, United States", "", ("US", "US-CA")),
        ("Texas", "US", ("US", "US-TX")),
        ("Remote - US", "", ("US",)),
        ("EMEA", "GB", ("GB",)),
        ("Remote", "", ()),
        ("Platform Team, Engineering", "", ()),
    ],
)  # fmt: skip
def test_places(location, hint, want):
    """Every country, state and city a location lists; a job in two cities is in both."""
    assert place.places(location, hint) == want


def test_places_leave_out_a_country_the_posting_contradicts():
    assert place.places("Austin, TX", "", "Software Engineer (Remote — Canada)") == ()
    # the source's field names the first of several places: the others count when they are spelled out
    assert place.places("Toronto, Canada; Austin, TX", "Canada") == (
        "CA", "CA/Toronto", "US", "US-TX", "US-TX/Austin",
    )  # fmt: skip


# ---- job type, family --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "title, text, hint, want",
    [
        ("Software Engineer, Internship", "", "full_time", "internship"),
        ("Part Time Virtual Teacher", "", "", "part_time"),
        ("Contract Manager", "", "", "unknown"),
        ("Engineer", "", "full_time_regular", "full_time"),
        ("Engineer", "This is a full-time position.", "", "full_time"),
        ("Engineer", "Employment Type: Contract", "", "contract"),
        ("Engineer", "This is a 3 month temporary employment engagement.", "", "temporary"),
        ("Engineer", "San Francisco | Onsite | Full-time", "", "full_time"),
        ("Engineer", "Holidays & PTO:\nFull-Time\nteam members get 40 days off", "", "unknown"),
        ("Engineer", "This is a full-time role. This is a part-time position.", "", "unknown"),
    ],
)
def test_job_type(title, text, hint, want):
    """Intern titles win; then other title words, the ATS field, and a sentence about this job."""
    assert jobtype.job_type(title, text, hint)[0] == want


@pytest.mark.parametrize(
    "title, want",
    [
        ("Backend Software Engineer", "software"),
        ("Founding Full Stack Software Engineer, Legal", "software"),
        ("Head of AMER Legal Engineering (In-House)", "legal"),
        ("Junior Machine Learning Engineer", "data_ml"),
        ("Security Engineer II, Application Security", "it_security"),
        ("RTL Design Engineer, TPU", "hardware"),
        ("Quality Engineer I", "engineering"),
        ("Registered Nurse", "healthcare"),
        ("Customer Engineer II, Google Cloud", "sales"),
        ("Technical Support Engineer", "customer_support"),
        ("Product Designer", "design"),
        ("Systems Engineer", "other"),
        ("Future Opportunities", "other"),
    ],
)
def test_family(title, want):
    """The kind of work from the title; unclear titles stay 'other'."""
    assert family.family(title)[0] == want


# ---- salary, dates -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, hint, want",
    [
        ("The base salary range is $120,000 - $150,000.", "", (120000, 150000, "USD")),
        ("Salary: $200K - $450K", "", (200000, 450000, "USD")),
        ("Pay: $30–$40 per hour", "", (62400, 83200, "USD")),
        ("The salary for this position is $11,000 monthly.", "", (132000, 132000, "USD")),
        ("Interns will be paid $15 an hour.", "", (31200, 31200, "USD")),
        ("Base salary: USD 125,000–155,000 a year.", "", (125000, 155000, "USD")),
        ("Salary: €45.000 — €95.000 EUR", "", (45000, 95000, "EUR")),
        (
            "Senior Engineer: $152000-$228,000 Staff Engineer: $181,000-$272,000 Pay within range listed + Bonus",
            "",
            (152000, 272000, "USD"),
        ),
        ("We raised $50 - $60 million in our Series B.", "", (None, None, None)),
        ("Bonus opportunities can easily add $20k-$35k or more annually!", "", (None, None, None)),
        ("Base pay $100,000 - $120,000. On Target Earnings (OTE): $150,000 - $180,000", "", (100000, 120000, "USD")),
        ("", "90000-130000 USD/annual", (90000, 130000, "USD")),
        ("", "$172k/yr", (None, None, None)),
    ],
)
def test_salary(text, hint, want):
    """Yearly numbers from posted pay ranges; funding, bonuses and list estimates are not pay."""
    p = pay.salary(text, hint)
    assert (p.min, p.max, p.currency) == want


def test_deadline():
    """Only explicit closing wording with a full date counts."""
    assert dates.deadline("Applications will be accepted until November 25, 2026.")[0] == date(2026, 11, 25)
    assert dates.deadline("This job posting will close 02/15/2027.")[0] == date(2027, 2, 15)
    assert dates.deadline("Posting End Date: 3 Jan 2027")[0] == date(2027, 1, 3)
    assert dates.deadline("We were founded on March 3, 2015.")[0] is None
    assert dates.deadline("Apply by February 30, 2027.")[0] is None


def test_start_date_and_immediately():
    """A season or month with a year, and an explicit immediate start; application review doesn't count."""
    assert dates.start_date("Summer 2027 Internship - Field Engineer", "")[0] == "Summer 2027"
    assert dates.start_date("2027 Summer Internship - Data Scientist", "")[0] == "Summer 2027"
    assert dates.start_date("Engineer", "If you're graduating in 2027, you'd start in summer 2027.")[0] == "summer 2027"
    assert dates.start_date("Engineer", "Able to start full time in 2027.")[0] == "2027"
    assert dates.start_date("Engineer", "We started in 2019.")[0] is None
    assert dates.start_immediately("Candidates who can start full time right away are preferred.")[0]
    assert not dates.start_immediately("Application review will begin immediately and continue until filled.")[0]


def test_tag_puts_it_together():
    """tag() runs every rule and records the evidence for each value it sets."""
    got = t(
        "Software Engineer I",
        "Requirements\n1+ years of experience with Python.\nThis is a full-time position.\n"
        "The base salary range is $100,000 - $120,000.\nWe are unable to sponsor visas.\n#LI-Hybrid",
        location="Seattle, WA",
    )
    assert (got.level, got.years_min, got.sponsorship, got.workplace) == ("entry", 1, "no", "hybrid")
    assert (got.country, got.region, got.job_type, got.family) == ("US", "WA", "full_time", "software")
    assert (got.salary_min, got.salary_max, got.salary_currency) == (100000, 120000, "USD")
    rules = {e.tag: e.rule for e in got.evidence}
    assert rules["level"] == "level.title.entry" and rules["sponsorship"] == "sponsorship.text.no"
    assert all(len(e.snippet.split()) <= 25 for e in got.evidence)


# ---- judged errors (tagger version 2) ------------------------------------------------------------


@pytest.mark.parametrize(
    "text, want",
    [
        (
            "Applicants for employment in the US must have work authorization that does not now or in the future "
            "require sponsorship of a visa for employment authorization in the United States.",
            "no",
        ),
        ("Candidates must be eligible to work and does not now or in the future require sponsorship.", "no"),
        ("Will you now or in the future require sponsorship of a visa?", "unknown"),
        ("If you do not require sponsorship, tell us in your cover note.", "unknown"),
    ],
)
def test_sponsorship_not_now_or_in_the_future(text, want):
    """'Does not now or in the future require sponsorship' is a no; a bare question or an aside is not."""
    assert sponsorship.sponsorship(text, "")[0] == want


@pytest.mark.parametrize(
    "text, want, rule",
    [
        (
            "E-Verify, an internet-based system operated by\nU.S. Citizen and Immigration Services\n.",
            "not_mentioned",
            "",
        ),
        ("operated by U.S. Citizenship and Immigration Services (USCIS).", "not_mentioned", ""),
        ("Nice to have:\nGo\nEligibility requirements:\nUS Citizen\nActive Top Secret clearance", "required", ""),
        (
            "This role requires access to export-controlled information or items that require \u201cU.S. Person\u201d "
            "status.",
            "required",
            "citizenship.us_person",
        ),
        (
            "To conform to U.S. Government export regulations, applicant must be a U.S. citizen, lawful permanent "
            "resident of the U.S., or protected individual.",
            "required",
            "citizenship.us_person",
        ),
    ],
)
def test_citizenship_agency_eligibility_and_us_person(text, want, rule):
    """The USCIS agency name isn't a requirement; an eligibility list and export-control U.S. person status are."""
    got = sponsorship.citizenship("", text, "")
    assert got[0] == want
    if rule:
        assert got[1] == rule


@pytest.mark.parametrize(
    "text, want",
    [
        ("Nice to have\nGo\nEligibility requirements:\nUS Citizen\nActive Top Secret security clearance", "required"),
        (
            "What We Value\nRust\n\nWhat We Require\nActive US Security Clearance at or above the Top Secret level",
            "required",
        ),
        ("Bonus points if you have:\nExperience designing Generative AI\nActive security clearance", "preferred"),
        ("Bonus points if you have:\nGo\nClearance\n:\nMust have an active Top Secret security clearance", "required"),
        ("MUST be clearable up to Top Secret clearance (active Top Secret highly desired).", "required"),
        ("Ability to obtain and maintain a U.S. Department of Defense security clearance.", "required"),
        ("Preferred\nAbility to obtain and maintain a U.S. Department of Defense security clearance.", "preferred"),
    ],
)
def test_clearance_by_heading(text, want):
    """Requirement headings make a clearance required, wish-list headings preferred; 'clearable' is ability to obtain."""
    assert sponsorship.clearance("", text)[0] == want


@pytest.mark.parametrize(
    "text, lo, hi",
    [
        ("BA/BS Degree and typically between Two (2) and Eight (8) years of related technical experience.", 2, 8),
        ("Ten (10) to fifteen (15) years of tool design/engineering experience.", 10, 15),
        ("About Point72\nBuilding on more than 30 years of investing experience, Point72 seeks returns.", None, None),
        ("Requirements\nMore than 5 years of experience in investing.", 5, None),
        (
            "5 years of experience as a data engineer with a Master's degree in STEM OR 7 years of experience as a "
            "data engineer with a bachelor's degree in STEM",
            7,
            None,
        ),
        (
            "Master's degree in a tech field plus 10 years of relevant experience; or Bachelor's degree in a tech "
            "field plus 13 years of relevant experience; or 18 years of relevant experience without a degree.",
            13,
            None,
        ),
        (
            "BASIC QUALIFICATIONS:\nBachelor's degree in computer science; OR 2+ years of professional experience in "
            "software development in lieu of a degree",
            None,
            None,
        ),
        (
            "BASIC QUALIFICATIONS:\nBachelor's degree in computer science; OR 2+ years of professional experience in "
            "software in lieu of a degree\n1+ year of experience with Kubernetes\n1+ year of experience with Linux",
            None,
            None,
        ),
        (
            "Here's what you need:\nSix (6) or more years of Software System Requirements Analysis, Design, "
            "Development\nFour (4) or more years of Software development experience using C",
            6,
            None,
        ),
        ("Requirements\n5+ years of professional experience\n8+ years of experience with Java", 5, None),
        ("Exp: 5 - 10yrs", 5, 10),
        ("Location:\nIndia, Bangalore\nExp:\n5 - 10yrs\nWhy This Role Matters", 5, 10),
        ("Requirements\n- About 2 years or more of backend engineering experience.", 2, None),
        (
            "Requirements:\n2+ years of QA experience, with E2E frameworks (Playwright preferred; Cypress, or Appium)",
            2,
            None,
        ),
        ("Requirements:\n2+ years of QA experience (preferred)", None, None),
        ("We're hiring Senior/Lead Engineers with 5+ YOE who love hard problems.", 5, None),
    ],
)
def test_required_years_v2(text, lo, hi):
    """Number words with digits, firm history, Bachelor's rungs, degree substitutes, tool years and short forms."""
    y = years.required_years(text)
    assert (y.min, y.max) == (lo, hi)


def test_level_graduation_year_and_experienced_text_beats_hint():
    """A degree conferred in a given year is new grad; senior or 'experienced' wording overrules a junior label."""
    assert t("Data Research Fellowship", "What's required\nUndergraduate degree conferred in 2025 or 2026").level == (
        "new_grad"
    )
    assert t("Data Fellowship", "Degree in economics.").level == "unconfirmed"
    assert t("Android Engineer", "We're looking for an experienced Android engineer.", level="new_grad").level == (
        "unconfirmed"
    )
    assert t("Engineer", "We are looking for Senior and Staff Full Stack Engineers.", level="entry").level == "senior"
    assert t("Engineer", "You'll join a friendly team.", level="entry").level == "entry"
    assert t(
        "Specialist", "We are searching for a Principal Specialist.\nMinimum 3+ years related experience"
    ).level == ("mid")


@pytest.mark.parametrize(
    "location, title, text, want",
    [
        ("IN - Jaipur", "Python Developer", "", ("IN", None)),
        ("NC - Raleigh", "Python Developer", "", ("US", "NC")),
        (
            "Remote (United States)",
            "Engineer (New graduates: Canada)",
            "Location:\nRemote \u2014 Canada\n",
            (None, None),
        ),
        ("Remote (United States)", "Engineer", "Location:\nRemote \u2014 United States\n", ("US", None)),
        ("Toronto, ON", "Engineer, Canada", "", ("CA", None)),
    ],
)
def test_country_city_abroad_and_contradiction(location, title, text, want):
    """A foreign city decides the country; a title or text naming another country leaves it unset."""
    assert place.country_region(location, "", title, text)[:2] == want


@pytest.mark.parametrize(
    "location, text, hint, want",
    [
        ("Redmond, WA", "Company shuttles are offered to the Redmond office Monday to Friday.", "", "unknown"),
        ("Redmond, WA", "This role is onsite in our office Monday through Friday.", "", "onsite"),
        ("Austin, TX", "This is a hybrid role at the intersection of software and battery science.", "", "unknown"),
        ("Austin, TX", "This is a hybrid role based in Austin.", "", "hybrid"),
        ("Long Beach, CA", "Workplace:\nOn-Site, Monday-Thursday. REMOTE on Friday.", "", "hybrid"),
        (
            "Boston, MA; Remote-Friendly (Travel-Required)",
            "Location-based hybrid policy:\nWe expect all staff to be in one of our offices at least 25% of the time.",
            "",
            "hybrid",
        ),
        ("Boston, MA; Remote-Friendly", "We value async work.", "", "remote"),
        ("San Francisco", "We use a hybrid work model of 3 days in the office per week.", "yes", "hybrid"),
        ("San Francisco", "This role is fully remote.", "yes", "remote"),
    ],
)
def test_workplace_v2(location, text, hint, want):
    """Benefit lines and 'hybrid of disciplines' don't count; split weeks and office shares are hybrid."""
    assert place.workplace("Engineer", location, text, hint)[0] == want


def test_start_date_history_and_target_date():
    """Company history isn't a start date; a labelled target start date is."""
    assert dates.start_date("Engineer", "Our core product, built starting in 2019, is a travel app.")[0] is None
    assert dates.start_date("Engineer", "Target start date:\n12/01/2026")[0] == "12/01/2026"
    assert dates.start_date("Engineer", "Expected start date: January 4, 2027")[0] == "January 4, 2027"


@pytest.mark.parametrize(
    "title, want",
    [
        ("Systems Reliability Engineer - Core", "software"),
        ("Reliability Engineer, Propulsion", "engineering"),
        ("SAP CAR Data Transfer and Audit Consultant", "consulting"),
        ("Internal Audit Manager", "finance_accounting"),
        ("Senior Auditor", "finance_accounting"),
    ],
)
def test_family_sre_and_audit(title, want):
    """'Systems Reliability Engineer' is SRE; 'audit' alone doesn't make a finance job."""
    assert family.family(title)[0] == want


@pytest.mark.parametrize(
    "title, want",
    [
        ("Civil Inspector", "engineering"),
        ("Senior Geotechnical Engineer", "engineering"),
        ("BIM Coordinator", "engineering"),
        ("Fuel Systems Engineer", "engineering"),
        ("Spacecraft GNC Engineer I", "engineering"),
        ("Senior Water/Wastewater Engineer", "engineering"),
        ("Market Manager", "marketing"),
        ("ABM Manager", "marketing"),
        ("HR Director and Business Partner", "people_hr"),
        ("Head of Employee Relations", "people_hr"),
        ("SAP HANA DBA", "it_security"),
        ("SAP Basis Administrator", "it_security"),
        ("Business Application Administrator", "it_security"),
        ("IT Systems Engineer", "it_security"),
        ("IT Systems Product Management Intern", "product"),
        ("Scheduling Analyst", "operations"),
        ("Master Scheduler", "operations"),
        ("Staff AI Scheduling & Orchestration Engineer", "other"),
        ("Product Sourcing Engineer", "operations"),
        ("Solution Engineer", "sales"),
        ("Senior Solutions Engineer - Enterprise", "sales"),
        ("Software Solutions Engineer", "software"),
        ("Forward Deployed AI Solutions Engineer", "software"),
        ("Associate Partner Solutions Engineer, gTech Ads", "other"),
        ("Solutions Engineering Internship (Spring 2027)", "engineering"),
        ("CT Technologist", "healthcare"),
        ("Quality Inspector II", "trades_manufacturing"),
        ("Senior Hydrogeologist", "science_research"),
        ("Geospatial Systems Engineer", "other"),
        ("Research Engineer", "other"),
        ("Member of Technical Staff", "software"),
    ],
)
def test_family_more_titles(title, want):
    """Titles that are clear on their own get a family; titles that could be several stay where they were."""
    assert family.family(title)[0] == want


@pytest.mark.parametrize(
    "title, text, want",
    [
        ("Founding Strategic Partnerships Lead", "Requirements\n2-6 years of experience in partnerships.", "senior"),
        ("Team Lead", "", "senior"),
        ("Tech Lead, Payments", "", "senior"),
        ("Lead Engineer - AI Payments App", "", "senior"),
        ("Lead Cashier", "", "unconfirmed"),
        ("Lead Teacher", "", "unconfirmed"),
        ("Shift Lead", "", "unconfirmed"),
        ("Team Lead, Ground Operations (2nd Shift)", "", "unconfirmed"),
        ("Customer Service Team Lead", "", "unconfirmed"),
        ("Lead Generation Specialist", "", "unconfirmed"),
        ("Junior Team Lead", "", "unconfirmed"),
    ],
)
def test_level_lead_is_senior(title, text, want):
    """'Lead' as a role word is senior, except shift, crew, classroom and store leads and sales leads."""
    assert t(title, text).level == want


def test_version_is_9():
    """Leaders' first rungs and engineering managers changed, so stored tags from older versions get re-tagged."""
    assert VERSION == 9


@pytest.mark.parametrize(
    "title, text, want",
    [
        # leading people or projects: the "I" alone says nothing
        ("Engineering Manager I - Cumberland County Project Development Unit", "", "unconfirmed"),
        ("Supervisor I", "", "unconfirmed"),
        ("Nurse Supervisor I - Cluster 4", "", "unconfirmed"),
        ("Project Superintendent 1", "", "unconfirmed"),
        ("Assistant Store Manager, Level 1", "", "unconfirmed"),
        ("Production Manager I/II", "", "unconfirmed"),
        ("Recreation Camp Supervisor (1 Vacancy)", "", "unconfirmed"),
        # the years asked decide
        ("Engineering Manager I", "Requirements\nA minimum of six years of engineering experience.", "senior"),
        ("Supervisor I", "Requirements\n1+ years of experience in retail.", "entry"),
        # other level words still count
        ("Senior Program Manager I", "", "senior"),
        ("Junior Project Manager I", "", "entry"),
        ("Supervisor II", "", "mid"),
        # managers of accounts, cases or a product, and people who aren't managers
        ("Technical Account Manager I", "", "entry"),
        ("Business Relationship Manager I", "", "entry"),
        ("Customer Success Manager I, Scale", "", "entry"),
        ("Product Manager I", "", "entry"),
        ("Software Engineer I", "", "entry"),
    ],
)
def test_the_first_rung_of_leading_people_is_not_entry(title, text, want):
    """'Supervisor I' runs a team; 'Engineer I' and 'Account Manager I' are beginners' rungs."""
    assert t(title, text).level == want


ROADS = "Leads civil design of highway projects through construction. Requires a Professional Engineer license."
WEB = "You will lead backend engineers building our APIs and own the health of the codebase."


@pytest.mark.parametrize(
    "title, text, want",
    [
        ("Engineering Manager I - Cumberland County Project Development Unit", ROADS, "engineering"),
        ("Engineering Manager", WEB, "software"),
        ("Engineering Manager", "", "other"),
        ("Engineering Manager", "You will lead a great team.", "other"),
        # a mention of factories doesn't outweigh the software
        ("Engineering Manager", WEB + " Our customers are manufacturers and construction firms.", "software"),
        # the title names the field: it isn't overruled by the text, or by what the team's product is about
        ("Software Engineering Manager", ROADS, "software"),
        ("Propulsion Engineering Manager", WEB, "engineering"),
        ("Electrical Engineering Manager", "", "hardware"),
        ("Engineering Manager, Data Platform", "", "data_ml"),
        ("Engineering Manager - Wealth Management App", WEB, "software"),
        ("Head of Engineering", "", "software"),
    ],
)
def test_engineering_managers_are_filed_by_what_the_posting_is_about(title, text, want):
    """'Engineering Manager' alone is software at one employer and road building at the next."""
    got = t(title, text)
    assert got.family == want
    assert want == "other" or any(e.tag == "family" and e.snippet for e in got.evidence)


# ---- fixes from the 2026-12-28 judge run on live jobs ---------------------------------------------


@pytest.mark.parametrize(
    "title, text, want",
    [
        ("Trader", "Requirements\nUp to 7 years of experience in trading.", ("unconfirmed", None)),
        ("Engineer I, Equipment", "Requirements\n2~3 years of experience in equipment engineering.", ("entry", 2)),
        (
            "Software Engineer (New Graduate /Early-Career)",
            "Requirements\n0~3 years or above of experience.",
            ("new_grad", 0),
        ),
        (
            "Production Planner I",
            "Bachelor's degree or equivalent years of work experience (4+ years). 1+ years of planning experience.",
            ("entry", 1),
        ),
        (
            "Associate Data Engineer",
            "Experience Range: Entry-level role with up to 2 years of experience.",
            ("entry", 0),
        ),
        (
            "SME",
            "Requirements\n0–6+ years of experience. We are seeking experienced professionals.",
            ("unconfirmed", 0),
        ),
        ("Member of Commercial Staff", "At least 2 years of experience in sales.", ("entry", 2)),
        ("Senior Engineer I", "", ("senior", None)),
        ("Operator", "This is an entry level manufacturing position.", ("entry", None)),
        ("Engineer", "Requirements\n0-2 years of experience.", ("entry", 0)),
        ("Engineer", "Requirements\n0-1 years of experience.", ("new_grad", 0)),
        ("System Architect, Synchronization & Timing I 1330", "", ("unconfirmed", None)),
        ("Analyst", "We may hold your information for up to 3 years.", ("unconfirmed", None)),
    ],
)
def test_level_and_years_judge_fixes(title, text, want):
    got = t(title, text)
    assert (got.level, got.years_min) == want


@pytest.mark.parametrize(
    "text, hint, want",
    [
        ("This position is not eligible for remote/hybrid work.", "", "onsite"),
        ("This is not a remote or hybrid position.", "", "onsite"),
        ("On-site in New York City, New York, five days per week.", "yes", "onsite"),
        ("This role is hybrid, 3 days in office.", "yes", "hybrid"),
    ],
)
def test_workplace_negation_and_labels(text, hint, want):
    assert t("Engineer", text, "New York, NY", remote=hint).workplace == want


@pytest.mark.parametrize(
    "text, want",
    [
        ("We are unable to sponsor or obtain export licenses for this role.", "unknown"),
        ("H-1B and STEM OPT candidates cannot be supported at this time.", "no"),
        ("Visa sponsorship for this position is not available.", "no"),
    ],
)
def test_sponsorship_judge_fixes(text, want):
    assert t(text=text).sponsorship == want


def test_pay_unit_on_both_ends_and_no_unitless_small_sums():
    got = t(text="The pay ranges form $35/hour to $55/hour.")
    assert (got.salary_min, got.salary_max) == (72800, 114400)
    assert t(text="Pay $10 for the eligibility screener").salary_min is None


def test_us_citizenship_paragraph_does_not_tag_a_job_abroad():
    text = "FOR CANDIDATES SEEKING TO WORK IN US OFFICES ONLY: You must be a U.S. citizen."
    assert t(text=text, location="Auckland, New Zealand").citizenship == "not_mentioned"
    assert t(text=text, location="Long Beach, CA").citizenship == "required"


@pytest.mark.parametrize(
    "text, want",
    [
        ("Currently a US Citizen with capability to obtain and maintain a US DOE-Q clearance.", "required"),
        ("Minimum of a Top-Secret level security clearance and current SSBI.", "required"),
        ("We keep your data secret.", "not_mentioned"),
    ],
)
def test_clearance_judge_fixes(text, want):
    assert t(text=text, location="Austin, TX").clearance == want


def test_year_in_industry_is_an_internship():
    assert t("Year In Industry Student - Finance").level == "intern"
    assert t("Placement Coordinator").level == "unconfirmed"


@pytest.mark.parametrize(
    "text, level, levels",
    [
        ("Requirements\n0-10 years of experience in sales.", "any", ("new_grad", "entry", "mid", "senior")),
        ("Requirements\n2-4 years of experience in sales.", "entry", ("entry", "mid")),
        ("Requirements\n0-2 years of experience in sales.", "entry", ("new_grad", "entry")),
        ("Requirements\n3+ years of experience in sales.", "mid", ("mid",)),
        ("Requirements\n4-6 years of experience in sales.", "mid", ("mid", "senior")),
    ],
)
def test_a_years_range_covers_each_level_it_spans(text, level, levels):
    got = t("Account Executive", text)
    assert (got.level, got.levels) == (level, levels)


def test_title_levels_cover_one_level():
    assert t("Software Engineer, New Grad", "Requirements\n0-10 years of experience.").levels == ("new_grad",)
    assert t("Barista").levels == ("unconfirmed",)
