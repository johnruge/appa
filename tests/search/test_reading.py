"""read(): how a title query is understood, without a database."""

from appa.search import aliases, read


def test_words_are_normalized():
    r = read("  Senior   C++/C# Développeur ")
    assert r.words == ("senior", "c++", "c#", "developpeur")


def test_alias_is_ored_with_its_expansion_never_replaced():
    r = read("FDE")
    assert "'fde'" in r.tsquery and "'forward' & 'deployed' & 'engineer'" in r.tsquery
    assert ("fde", "forward deployed engineer") in r.aliases


def test_expansion_finds_the_alias_too():
    r = read("forward deployed engineer ")
    assert r.tsquery == "((('forward' | 'fwd') & 'deployed' & ('engineer' | 'eng')) | ('fde'))"


def test_single_word_aliases_become_spellings():
    r = read("fwd deployed eng ")
    assert r.tsquery == "((('fwd' | 'forward') & 'deployed' & ('eng' | 'engineer' | 'engineering')) | ('fde'))"


def test_ambiguous_alias_searches_every_meaning():
    r = read("pm ")
    assert "'product' & 'manager'" in r.tsquery and "'project' & 'manager'" in r.tsquery


def test_multi_word_query_with_aliases():
    r = read("ml eng ")
    assert r.tsquery == "(('ml') | ('machine' & 'learning')) & ('eng' | 'engineer' | 'engineering')"


def test_level_words_become_levels_and_leave_the_text():
    r = read("new grad software engineer")
    assert r.levels == ("new_grad",) and r.level_words == ("new grad",)
    assert r.words == ("software", "engineer") and "grad" not in r.tsquery
    assert "level = new grad" in r.summary


def test_every_level_word():
    assert read("Entry-Level analyst").levels == ("entry",)
    assert read("junior analyst").levels == ("entry",)
    assert read("jr analyst").levels == ("entry",)
    assert read("summer intern").levels == ("intern",)
    assert read("internship").levels == ("intern",) and read("internship").tsquery == ""
    assert read("recent graduate nurse").levels == ("new_grad",)


def test_internal_is_not_a_level_word():
    assert read("internal auditor").levels == ()


def test_level_words_can_be_kept_as_text():
    r = read("junior analyst ", use_level_words=False)
    assert r.levels == () and "'junior'" in r.tsquery


def test_related_roles_are_suggestions_only():
    r = read("fde")
    assert "solutions engineer" in r.related
    assert "solution" not in r.tsquery


def test_last_word_is_a_prefix_while_typing():
    assert read("software engin").tsquery.endswith("'engin':*")
    assert ":*" not in read("software engin ").tsquery


def test_typo_fixes_are_ored_with_what_was_typed():
    r = read("foward deployed enginer ", {"foward": ["forward"], "enginer": ["engineer"]})
    assert "('foward' | 'forward' | 'fwd')" in r.tsquery
    assert "'fde'" in r.tsquery  # the fixed phrase is recognised as an alias too
    assert r.corrections == {"foward": ["forward"], "enginer": ["engineer"]}
    assert "foward -> forward" in r.summary


def test_operators_and_quotes_never_reach_the_tsquery():
    r = read("a' & b | !c (d) :* <-> \\ 'e")
    assert r.tsquery == "'a' & 'b' & 'c' & 'd' & 'e'"  # one letter: no prefix
    assert read("& | ! ( ) :").tsquery == ""


def test_bad_fixes_are_dropped():
    r = read("enginer ", {"enginer": ["x' | 'y", "engineer"]})
    assert "x'" not in r.tsquery and "'engineer'" in r.tsquery


def test_long_queries_are_cut():
    r = read(" ".join(f"w{i}" for i in range(40)))
    assert len(r.words) == 12


def test_alias_table_is_clean_and_versioned():
    import re

    assert isinstance(aliases.VERSION, int)
    clean = re.compile(r"^[a-z0-9+#]+( [a-z0-9+#]+)*$")
    for k, vs in {**aliases.EQUIVALENT, **aliases.RELATED}.items():
        assert clean.match(k) and all(clean.match(v) for v in vs)
    for k in aliases.LEVEL_WORDS:
        assert clean.match(k)


def test_empty_query():
    r = read("")
    assert r.words == () and r.tsquery == "" and r.summary == ""
