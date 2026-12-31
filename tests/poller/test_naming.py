"""Company names: the board's own name instead of a code or a guess, also on jobs that were saved before."""

import pytest
from pollhelp import add_board, gh, jobs, read

from appa.poller import naming, sources
from appa.poller.config import Settings

CID = "2151eaf7-7506-401d-a16c-71efc612b9e4"


def _src(name: str, slug: str, company: str, kind: str = "board") -> dict:
    """The parts of a sources row that naming reads."""
    return {"kind": kind, "name": name, "slug": slug, "company": company}


@pytest.mark.parametrize(
    "source, said, shown",
    [
        (_src("adp_workforce_now", CID, "Digital Check"), CID, "Digital Check"),
        (_src("adp_workforce_now", CID, CID), CID, naming.NOT_NAMED),
        (_src("adp_workforce_now", CID, ""), CID, naming.NOT_NAMED),
        (_src("ashby", "openai", "OpenAI"), "openai", "OpenAI"),
        (_src("ashby", "openai", ""), "openai", "openai"),
        (_src("greenhouse", "figma", "Figma Inc."), "Figma", "Figma"),  # the board's own wording stays
        (_src("phenom", "www.pgcareers.com:us:en", "Procter & Gamble"), "Pgcareers", "Procter & Gamble"),
        (_src("phenom", "careers.cisco.com:global:en", "Cisco"), "Splunk", "Splunk"),
        (_src("eightfold", "bms:bms.com", "Bristol Myers Squibb"), "Bms", "Bristol Myers Squibb"),
        (_src("radancy_talentbrew", "careers.astrazeneca.com", "AstraZeneca"), "Alexion", "AstraZeneca"),
        (_src("fakelist", "", "", "list"), "Acme", "Acme"),
    ],
)
def test_the_name_that_is_shown(source, said, shown):
    assert naming.named(gh(1, company=said), source).company == shown


def test_a_job_saved_under_a_code_gets_the_name_once_it_is_known(poller, pg, board):
    sid = add_board(pg, CID)
    with pg.connect("poller") as c:
        c.execute("UPDATE sources SET company = %s WHERE id = %s", (CID, sid))
    x = gh(1).model_copy(update={"company": CID})
    board.jobs[CID] = [x]
    assert read(poller, sid)["ok"]
    assert [j["company"] for j in jobs(pg).values()] == [naming.NOT_NAMED]
    with pg.connect("poller") as c:
        c.execute("UPDATE jobs SET company = %s, company_norm = 'x'", (CID,))  # as saved before names were known
        c.execute("UPDATE sources SET company = 'Digital Check' WHERE id = %s", (sid,))
    assert read(poller, sid)["ok"]
    assert [(j["company"], j["company_norm"]) for j in jobs(pg).values()] == [("Digital Check", "digitalcheck")]


def test_the_seed_file_names_boards_that_are_already_there(pg):
    row = [("ashby", "openai", "openai")]
    with pg.connect("poller") as c:
        sources.add_boards(c, row, Settings())
        sources.add_boards(c, [("ashby", "openai", "From a list")], Settings())
        assert c.execute("SELECT company FROM sources").fetchone()["company"] == "openai"
        assert sources.add_boards(c, [("ashby", "openai", "OpenAI")], Settings(), names=True) == 0
        sources.add_boards(c, row, Settings(), names=True)  # a code never replaces a name
        assert c.execute("SELECT company FROM sources").fetchone()["company"] == "OpenAI"
