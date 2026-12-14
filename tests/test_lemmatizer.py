"""English word normalization without a downloaded dictionary."""

import pytest

from global_rewriter.lemmatizer import LemmaResult, lemmatize_english_word


@pytest.mark.parametrize("case", """
ran:run running:run runs:run went:go gone:go was:be were:be been:be wrote:write written:write built:build
children:child mice:mouse teeth:tooth feet:foot better:good best:good worse:bad worst:bad brought:bring
saw:see studies:study studied:study wives:wife wolves:wolf knives:knife leaves:leaf stopped:stop planned:plan
swimming:swim making:make used:use using:use moving:move changed:change boxes:box watches:watch walked:walk
works:work worked:work classes:class dishes:dish buses:bus agreed:agree cries:cry players:player playing:play
""".split())
def test_inflections(case):
    surface, lemma = case.split(":")
    assert lemmatize_english_word(surface) == LemmaResult(surface, lemma, True)


@pytest.mark.parametrize("word", """
morning evening building meeting feeling meaning nothing something anything everything during interesting
business glass class pass news series species analysis basis focus status bus gas plus this yes spring
""".split())
def test_preserve_independent_headwords(word):
    assert lemmatize_english_word(word, exchange_lookup=lambda _: "wrong") == LemmaResult(word, word, False)
    assert lemmatize_english_word(word).lemma == word


def test_exchange_precedence_and_normalization():
    assert lemmatize_english_word("  WENT  ") == LemmaResult("WENT", "go", True)
    assert lemmatize_english_word("House") == LemmaResult("House", "house", False)
    assert lemmatize_english_word("  ") == LemmaResult("", "", False)
    assert lemmatize_english_word("two words").lemma == "two words"
    assert lemmatize_english_word("中文").lemma == "中文"
    assert lemmatize_english_word("axes", exchange_lookup={"axes": "axe"}.get).lemma == "axe"
    assert lemmatize_english_word("running", exchange_lookup=lambda _: None).lemma == "run"
    assert lemmatize_english_word("found", exchange_lookup=lambda word: word).lemma == "found"
