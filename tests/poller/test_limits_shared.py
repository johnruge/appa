"""Companies on one shared server take turns together."""

from appa.poller.config import Settings
from appa.poller.limits import pace_key


def test_workday_tenants_share_their_cluster():
    assert pace_key("acme.wd5.myworkdayjobs.com") == "wd5.myworkdayjobs.com"
    assert pace_key("Other.WD5.myworkdayjobs.com") == "wd5.myworkdayjobs.com"
    assert pace_key("x.wd1.myworkdaysite.com") == "wd1.myworkdaysite.com"


def test_other_hosts_keep_their_own_turns():
    assert pace_key("boards-api.greenhouse.io") == "boards-api.greenhouse.io"
    assert pace_key("myworkdayjobs.com.evil.example") == "myworkdayjobs.com.evil.example"


def test_all_eightfold_sites_share_one_limit():
    assert pace_key("caci.eightfold.ai") == pace_key("NVIDIA.eightfold.ai") == "eightfold.ai"
    assert pace_key("eightfold.ai.evil.example") == "eightfold.ai.evil.example"
    assert pace_key("noteightfold.ai") == "noteightfold.ai"
    assert Settings().gap_for("eightfold.ai") == 3.0
