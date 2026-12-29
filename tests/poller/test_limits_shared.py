"""Companies on one shared server take turns together."""

from appa.poller.limits import pace_key


def test_workday_tenants_share_their_cluster():
    assert pace_key("acme.wd5.myworkdayjobs.com") == "wd5.myworkdayjobs.com"
    assert pace_key("Other.WD5.myworkdayjobs.com") == "wd5.myworkdayjobs.com"
    assert pace_key("x.wd1.myworkdaysite.com") == "wd1.myworkdaysite.com"


def test_other_hosts_keep_their_own_turns():
    assert pace_key("boards-api.greenhouse.io") == "boards-api.greenhouse.io"
    assert pace_key("myworkdayjobs.com.evil.example") == "myworkdayjobs.com.evil.example"
