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
    out, _ = replace_url('{"u":"https:\\/\\/example.test\\/x"}', OLD, NEW)
    assert out == '{"u":"https:\\/\\/s.example.test\\/x"}'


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
    assert rw.failures == [(None, bad[:80])]
    rw({"b": bad}, ("options", "4"))
    assert rw.failures[-1] == (("options", "4"), bad[:80])


def test_pretty():
    assert pretty('a:1:{s:1:"a";s:2:"é";}') == '{\n  "a": "é"\n}'
    assert pretty("plain") == "plain"
    assert pretty(None) == ""
    assert pretty("a:1:{broken") == "a:1:{broken"


def test_custom_serialized_object_untouched():
    v = 'C:11:"ArrayObject":28:{s:20:"https://example.test";}'
    assert replace_url(v, OLD, NEW) == (v, False)


def test_trailing_garbage_refused():
    v = 'a:1:{i:0;s:20:"https://example.test";}GARBAGE;'
    assert replace_url(v, OLD, NEW) == (v, False)


def test_float_drift_refused():
    for f in ("d:INF;", "d:1;", "d:1.0E+25;"):
        v = 'a:2:{i:0;%s i:1;s:20:"https://example.test";}' % f
        v = v.replace("; i:1", ";i:1")
        assert replace_url(v, OLD, NEW) == (v, False), f


def test_plain_text_looking_like_serialized():
    v = "a: see https://example.test for details"
    assert replace_url(v, OLD, NEW) == ("a: see https://s.example.test for details", True)
    inner = "s: see https://example.test now"
    ser = 'a:1:{i:0;s:%d:"%s";}' % (len(inner), inner)
    out, ok = replace_url(ser, OLD, NEW)
    assert ok and "https://s.example.test now" in out


def test_prefix_collision():
    v = "https://example.test.au https://example.test:8080/x https://example.test/ https://example.test"
    out, ok = replace_url(v, OLD, NEW)
    assert ok and out == "https://example.test.au https://s.example.test:8080/x https://s.example.test/ https://s.example.test"


def test_reference_refused():
    v = 'a:2:{i:0;s:20:"https://example.test";i:1;R:2;}'
    assert replace_url(v, OLD, NEW) == (v, False)


BS = chr(92)


def test_sentence_end_url_replaced():
    out, _ = replace_url("visit https://example.test. Then (https://example.test.) ok", OLD, NEW)
    assert out == "visit https://s.example.test. Then (https://s.example.test.) ok"
    esc = '{"u":"https:%s/%s/example.test."}' % (BS, BS)
    out, _ = replace_url(esc, OLD, NEW)
    assert out == esc.replace("example.test", "s.example.test")
