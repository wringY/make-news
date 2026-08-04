from make_news.execution.channel_namespace import _namespace


def test_experience_adds_channel_prefix():
    assert _namespace("experience", "politics") == "experience:politics"
    assert _namespace("materials", "tech") == "materials:tech"


def test_skills_global_no_prefix():
    assert _namespace("skills", "politics") == "skills"


def test_channel_none_no_prefix():
    assert _namespace("experience", None) == "experience"
    assert _namespace("materials", None) == "materials"
    assert _namespace("skills", None) == "skills"


def test_unknown_namespace_no_prefix():
    assert _namespace("episodes", "politics") == "episodes"
