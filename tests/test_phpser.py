import phpserialize

from wpcompare.phpser import make_rewriter, pretty, replace_url

OLD = "https://example.test"
NEW = "https://s.example.test"


def test_plain():
    assert replace_url("see https://example.test/a", OLD, NEW)[0] == "see https://s.example.test/a"


def test_serialized_multibyte_lengths():
    v = 'a:1:{s:4:"text";s:26:"café https://example.test";}'
    out, ok = replace_url(v, OLD, NEW)
    assert ok and out == 'a:1:{s:4:"text";s:28:"café https://s.example.test";}'


def test_json_escaped():
    out, _ = replace_url('{"u":"https:\/\/example.test\/x"}', OLD, NEW)
    assert out == '{"u":"https:\/\/s.example.test\/x"}'


def test_corrupt_serialized_untouched():
    v = 'a:1:{s:4:"text";s:99:"https://example.test";}'
    assert replace_url(v, OLD, NEW) == (v, False)


def test_old_url_not_present_is_noop():
    v = 'a:1:{s:1:"a";s:3:"foo";}'
    out, ok = replace_url(v, OLD, NEW)
    assert ok and out is v
    assert replace_url(None, OLD, NEW) == (None, True)


def test_serialized_without_url_in_structure_untouched():
    v = 'a:1:{s:1:"a";d:0.1;}'
    out, ok = replace_url(v, OLD, NEW)
    assert ok and out is v


def test_double_serialized():
    inner = 'a:1:{s:3:"url";s:%d:"%s/p";}' % (len(OLD + "/p"), OLD)
    v = 'a:1:{s:1:"k";s:%d:"%s";}' % (len(inner), inner)
    out, ok = replace_url(v, OLD, NEW)
    assert ok
    want_inner = 'a:1:{s:3:"url";s:%d:"%s/p";}' % (len(NEW + "/p"), NEW)
    assert out == 'a:1:{s:1:"k";s:%d:"%s";}' % (len(want_inner), want_inner)


def test_object_round_trip():
    v = 'O:8:"stdClass":1:{s:3:"url";s:%d:"%s";}' % (len(OLD), OLD)
    out, ok = replace_url(v, OLD, NEW)
    assert ok
    assert out == 'O:8:"stdClass":1:{s:3:"url";s:%d:"%s";}' % (len(NEW), NEW)


def test_rewriter_collects_failures():
    rw = make_rewriter(OLD, NEW)
    bad = 'a:1:{s:4:"text";s:99:"https://example.test";}'
    row = rw({"a": "x https://example.test", "b": bad, "c": None})
    assert row == {"a": "x https://s.example.test", "b": bad, "c": None}
    assert rw.failures == [bad[:80]]


def test_pretty():
    assert pretty('a:1:{s:1:"a";s:2:"é";}') == '{\n  "a": "é"\n}'
    assert pretty("plain") == "plain"
    assert pretty(None) == ""
    assert pretty("a:1:{broken") == "a:1:{broken"
