"""The main points of a posting: short, in its own words, and nothing when it has no clear sections."""

from __future__ import annotations

from appa.tags.points import MAX_POINTS, MAX_SHARE, MAX_WORDS, points

ABOUT = "Acme makes software for hospitals. " * 40
POSTING = f"""About Us
{ABOUT}
What You\u2019ll Do
- Build internal tools in Python. You will also join the on-call rota after six months.
- Fix bugs reported by nurses and doctors
\u2022 Write tests for everything you ship
Requirements (must have)
* 1+ years of experience with Python or a similar language, e.g. Ruby
* A degree in computer science, or equal experience
Nice to have
- Experience with Kubernetes
Benefits
- Health insurance from day one
"""


def test_points_come_from_the_two_sections_and_stop_at_the_next():
    got = points(POSTING)
    assert got.duties == (
        "Build internal tools in Python.",  # a point is its first sentence
        "Fix bugs reported by nurses and doctors",
        "Write tests for everything you ship",
    )
    assert got.asks == (
        "1+ years of experience with Python or a similar language, e.g. Ruby",
        "A degree in computer science, or equal experience",
    )


def test_a_posting_without_clear_sections_has_no_points():
    assert points("") == points("We are hiring. Come and join us!") == points(ABOUT)
    assert points("").duties == () and points("").asks == ()


def test_points_are_quotes_never_the_posting():
    line = "Own the roadmap for every team and " + "work with partners across the whole company " * 9
    got = points("Responsibilities:\n" + "\n".join(f"- Task {line}{n}" for n in range(40)))
    assert len(got.duties) == MAX_POINTS and got.more == 30
    assert all(len(d.split()) <= MAX_WORDS and d.endswith("\u2026") for d in got.duties)
    short = "Duties\n- Serve coffee to guests\n- Clean the bar each night\n- Open the shop on time"
    got = points(short)
    assert sum(map(len, got.duties + got.asks)) * MAX_SHARE <= len(short)


def test_a_sentence_broken_over_lines_is_left_out():
    text = (
        ABOUT
        + "\nYour skills\nto join our network of experts\nQualifications\nA nursing license in good standing\nPay goes up to\n$50 per hour"
    )
    assert points(text).asks == ("A nursing license in good standing",)


def test_a_bullet_broken_over_lines_is_put_back_together():
    text = f"""{ABOUT}
Responsibilities
- Build the business case

by turning data into decisions
- Speak at events (
Austin and Boston
) and online
- Keep the records in order.
Requirements
- A degree in a related field"""
    got = points(text)
    assert got.duties == (
        "Build the business case by turning data into decisions",
        "Speak at events (Austin and Boston) and online",
        "Keep the records in order.",
    )
    assert got.asks == ("A degree in a related field",)


def test_a_sentence_does_not_end_at_a_short_form():
    lines = (
        "Report to the Sr. Manager of Sales",
        "Live near St. Louis or Chicago",
        "Know a cloud (eg. Google or Amazon)",
    )
    assert points(f"{ABOUT}\nRequirements\n" + "\n".join(f"- {line}" for line in lines)).asks == lines


def test_a_long_sentence_is_kept_whole_and_what_is_left_out_is_counted():
    long = "Work with " + ", ".join(f"team {n}" for n in range(20)) + " to plan every release"
    text = ABOUT * 9 + "\nDuties\n" + f"- {long}\n" + "\n".join(f"- Look after system number {n}" for n in range(12))
    got = points(text)
    assert got.duties[0] == long and len(got.duties) == MAX_POINTS and got.more == 3
    assert points(POSTING).more == 0


def test_pay_links_and_notices_are_not_points():
    text = f"{ABOUT}\nRequirements\n- Apply today at https://acme.example\n- We are an equal opportunity employer\n- Lift 50 lbs safely"
    assert points(text).asks == ("Lift 50 lbs safely",)
