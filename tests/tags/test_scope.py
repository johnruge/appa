"""Which jobs appa keeps: U.S. jobs for people starting out (appa/tags/scope.py), and how places are read."""

from __future__ import annotations

import pytest

from appa.tags import Posting, place, scope, tag, world

US_BOARD = scope.Board(us=40, abroad=1)
ABROAD_BOARD = scope.Board(us=0, abroad=40)


@pytest.mark.parametrize(
    "location, want",
    [
        ("Tampa", ("US", "FL")),
        ("Olathe KS", ("US", "KS")),
        ("Cambridge, MA USA", ("US", "MA")),
        ("US > Arizona > Phoenix", ("US", "AZ")),
        ("US TX CCRF Trucks 502", ("US", "TX")),
        ("Remote in USA", ("US", None)),
        ("Remote MI", ("US", "MI")),
        ("Madison Wisconsin", ("US", "WI")),
        ("Bloom Austin HQ", ("US", "TX")),
        ("IL, MO, KS, MN", ("US", None)),
        ("Lebanon, TN, 37090", ("US", "TN")),
        ("Athens, Georgia", ("US", "GA")),
        ("Santa Fe, New Mexico", ("US", "NM")),
        ("Jamaica, NY", ("US", "NY")),
        ("Melbourne, FL", ("US", "FL")),
        ("Vancouver, WA", ("US", "WA")),
        ("London", ("GB", None)),
        ("Vancouver, BC", ("CA", None)),
        ("Toronto, Ontario, CA", ("CA", None)),
        ("Waterloo, Ontario", ("CA", None)),
        ("Sainte-Anne-de-Bellevue, QC", ("CA", None)),
        ("Darmstadt, DE", ("DE", None)),
        ("ID - Jakarta", ("ID", None)),
        ("Nova Lima, BRA", ("BR", None)),
        ("South Korea > Icheon", ("KR", None)),
        ("6102-G-Romania: Hermes,Dimitrie Pompei Blvd, Bucharest", ("RO", None)),
        ("GB East Kilbride", ("GB", None)),
        ("India Office", ("IN", None)),
        # nothing certain: a namesake on both sides, a building, a count
        ("Cambridge", (None, None)),
        ("Birmingham", (None, None)),
        ("Moses Cone Hospital", (None, None)),
        ("2 Locations", (None, None)),
        ("Remote", (None, None)),
    ],
)
def test_one_place(location, want):
    assert place._one_place(location) == want


@pytest.mark.parametrize("location, state", [
    ("Jamaica, New York", "NY"), ("Lebanon, Pennsylvania", "PA"), ("Angola, New York", "NY"), ("Berlin, CT", "CT"),
    ("Holland, Michigan", "MI"), ("Mexico, Missouri", "MO"), ("PA - Lebanon", "PA"), ("Milan, OH", "OH"),
    ("VA - Norfolk", "VA"), ("NJ - Somerset", "NJ"), ("WA - Kent", "WA"), ("Virginia, Norfolk", "VA"), ("MD, Essex", "MD"),
    ("Dublin, VA", "VA"), ("Jamaica, Queens, NY", "NY"), ("Malta, New York, United States", "NY"),
])  # fmt: skip
def test_a_us_town_with_a_foreign_name_is_in_its_state(location, state):
    assert scope.where(location).side == "us" and f"US-{state}" in place.places(location, "")


@pytest.mark.parametrize("location", [
    "San Jose, Costa Rica", "IN - Jaipur", "IN - India", "Perth, WA, Australia", "Milan, MI, Italy", "Amsterdam, NH",
    "India, Chennai, TN", "Brazil, Florianopolis, SC", "Remote - Brazil, IN", "Rue Saint Honore, Paris (50132)",
    "Curitiba, PR, Brazil", "Bogotá, DC", "Fremantle, WA, Australia", "Las Rozas, MD, Spain", "Markham, ON, CA",
    "Karlsruhe, BW, DE", "Nagpur, MH, IN", "Harlow, Essex", "Taunton, Somerset", "Glenrothes, Fife",
])  # fmt: skip
def test_a_foreign_region_code_is_not_a_us_state(location):
    assert scope.where(location).side == "abroad"


def test_a_country_field_abroad_is_not_beaten_by_a_region_code():
    for location, country in (("Fremantle, WA, Australia", "Australia"), ("Milano, MI, Italy", "Italy")):
        assert scope.where(location, country).side == "abroad"


def test_a_us_town_counts_beside_cities_abroad_unless_it_has_a_real_namesake():
    for location in ("Santa Monica; London", "Boulder; Berlin", "California; London", "Puerto Rico; Colombia",
                     "Mecca, CA", "Kent, WA", "Colchester, VT", "US - Norfolk", "USA, Kent", "Main Hospital - Norfolk"):  # fmt: skip
        assert scope.where(location).side == "us", location
    for location in ("California", "Florida", "Puerto Rico", "Boulder", "Costa Mesa"):
        assert scope.where(location, board=scope.Board(8, 12)) == ("us", "location", True), location


def test_a_town_after_de_is_checked_with_the_page_unless_it_is_in_delaware():
    assert scope.where("DE - Oberlahr") == ("us", "location", False)
    assert scope.where("DE - Wilmington").sure and scope.where("Wilmington, DE").sure


def test_latin_america_is_not_the_us():
    assert scope.where("Remote - Latin America").side == scope.where("South America").side == "abroad"
    for location in ("Americas", "Remote-North & South America", "North America, South America, Europe REMOTE"):
        assert scope.where(location).side == "us"
    assert scope.where("Remote", title="Spanish (Latin America) Language Data Contributor").side == "remote"


def test_a_country_in_the_title_is_checked_with_the_page_when_the_location_only_counts():
    lebanon = scope.where("2 Locations", title="Job Fair in Lebanon, IN!")
    assert (lebanon.side, lebanon.sure) == ("abroad", False)
    assert scope.where("Remote", title="Survey Participants, Poland").sure


def test_every_city_of_a_plain_list_is_a_place():
    assert place.places("London, New York +1", "") == ("GB", "GB/London", "US", "US-NY", "US-NY/New York")
    assert place.places("Delaware, OH, United States", "US") == ("US", "US-OH", "US-OH/Delaware")
    assert place.places("Roseville, California, 95747", "US") == ("US", "US-CA", "US-CA/Roseville")
    assert place.places("Derby; London; Warwick", "") == ("GB", "GB/London")  # not Rhode Island
    assert "US-NY/Malta" in place.places("Malta, New York, United States", "")


def test_a_list_of_cities_is_read_as_several_places():
    assert place.places("San Francisco, CA | New York City, NY", "") == (
        "US", "US-CA", "US-CA/San Francisco", "US-NY", "US-NY/New York",
    )  # fmt: skip
    assert "US-OR/Portland" in place.places("New York, NY, Portland, OR, or Remote within the United States", "")


def test_city_names_know_their_american_namesakes():
    assert world.city("Naples").country == "IT" and "FL" in world.city("Naples").states
    assert world.city("Springfield") == world.City("US", None, True, world.city("Springfield").states)
    assert world.city("Not A Real Town") is None


@pytest.mark.parametrize(
    "location, country, title, text, board, side, rule",
    [
        # the source's own word comes first, even against the location
        ("Exeter House", "United States", "Nurse", "", scope.NO_BOARD, "us", "source"),
        ("London", "United Kingdom", "Analyst", "", US_BOARD, "abroad", "source"),
        ("Toronto, Canada; Austin, TX", "Canada", "Analyst", "", scope.NO_BOARD, "us", "location"),
        # one U.S. place in a list is enough
        ("London; New York", "", "Analyst", "", scope.NO_BOARD, "us", "location"),
        ("London, Montreal, Hong Kong, New York, Singapore", "", "Trader", "", scope.NO_BOARD, "us", "location"),
        ("Austin TX, Chicago IL, London UK", "", "Trader", "", scope.NO_BOARD, "us", "location"),
        ("London, New York +1", "", "Trader", "", scope.NO_BOARD, "us", "location"),
        ("New York, Singapore", "", "Trader", "", scope.NO_BOARD, "us", "location"),
        ("SF, SEA, NYC, Chicago, Toronto", "", "Trader", "", scope.NO_BOARD, "us", "location"),
        # ...but the bare name of a small town here isn't, among cities abroad
        ("Derby; London; Warwick", "", "Engineer", "", scope.NO_BOARD, "abroad", "location"),
        ("Warwick", "", "Engineer", "", scope.NO_BOARD, "us", "location"),
        ("Warwick", "", "Engineer", "Pay is £30,000.", scope.Board(28, 69), "abroad", "text"),
        ("REMOTE (US/Canada)", "", "Engineer", "", scope.NO_BOARD, "us", "location"),
        ("Shanghai", "", "Analyst", "401(k) and equal opportunity", US_BOARD, "abroad", "location"),
        ("東京都中央区", "", "ソフトウェアエンジニア", "", scope.NO_BOARD, "abroad", "script"),
        ("Home based - EMEA", "", "Engineer", "", scope.NO_BOARD, "abroad", "location area"),
        ("Home Based - Americas", "", "Engineer", "", scope.NO_BOARD, "us", "location area"),
        # only "Remote": kept, unless something says it's abroad
        ("Remote", "", "Engineer", "", scope.NO_BOARD, "remote", "remote"),
        ("Home based - Worldwide", "", "Engineer", "", US_BOARD, "remote", "remote"),
        ("Remote", "", "Survey Participants, Poland", "", scope.NO_BOARD, "abroad", "title"),
        ("Remote", "", "Sales Rep", "Location: Lisbon, Portugal\nSell things.", scope.NO_BOARD, "abroad", "text line"),
        ("Remote", "", "Sales Rep", "Pay is £30,000 and bank holidays off.", scope.NO_BOARD, "abroad", "text"),
        ("Remote", "", "Engineer", "", ABROAD_BOARD, "abroad", "employer"),
        # any other job must show it's in the U.S.
        ("Moses Cone Hospital", "", "Nurse", "We offer a 401(k). E-Verify.", scope.NO_BOARD, "us", "text"),
        ("Moses Cone Hospital", "", "Nurse", "", US_BOARD, "us", "employer"),
        ("Rue Gambetta, Saint-Tropez (50123)", "", "Seller", "Veteran status.", scope.Board(251, 115), "unknown", ""),
        ("Phillipsburg Warehouse", "", "Packer", "Veteran status.", scope.Board(251, 9), "us", "text"),
        ("Rouyn-Noranda", "", "Agent", "", ABROAD_BOARD, "abroad", "employer"),
        ("Drawbridge Campus", "", "Nurse", "", scope.NO_BOARD, "unknown", ""),
        ("", "", "Network Engineer", "", scope.NO_BOARD, "unknown", ""),
    ],
)  # fmt: skip
def test_where(location, country, title, text, board, side, rule):
    got = scope.where(location, country, title, text, board)
    assert (got.side, got.rule) == (side, rule)


def test_a_city_that_is_also_in_the_us_needs_more_than_its_name():
    assert scope.where("Naples", board=scope.NO_BOARD) == scope.Where("abroad", "location", False)
    assert scope.where("Naples", board=US_BOARD).side == "us"  # an American employer: Naples, Florida
    assert scope.where("London", board=scope.NO_BOARD).sure
    assert not scope.where("BH-Exeter-CADD Exeter House").sure


@pytest.mark.parametrize(
    "title, text, kept",
    [
        ("Software Engineer, New Grad", "", True),
        ("Analyst I", "", True),
        ("Software Engineering Intern", "", True),
        ("Software Engineer", "", True),  # doesn't say
        ("Software Engineer", "Requires 2-4 years of experience.", True),  # open to entry as well as mid
        ("Junior Analyst", "Requires 5 years of experience.", True),  # mixed
        ("Senior Software Engineer", "", False),
        ("Software Engineer III", "", False),
        ("Software Engineer", "Requires 5+ years of experience.", False),
    ],
)
def test_levels_kept(title, text, kept):
    assert scope.level_fits(tag(Posting(title=title, text=text))) is kept
