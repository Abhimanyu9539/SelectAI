from selectai.agent.streaming import AnswerTextStreamer


def feed_all(chunks: list[str]) -> list[str | None]:
    streamer = AnswerTextStreamer()
    return [streamer.feed(c) for c in chunks]


def test_returns_only_the_new_answer_text():
    chunks = [
        '{"title":"Down',
        'time","answer":"Mill 3 had',
        " the most",
        ' downtime."',
    ]
    assert feed_all(chunks) == [None, "Mill 3 had", " the most", " downtime."]


def test_an_escaped_quote_split_across_two_chunks_comes_out_whole():
    # The answer text is: Mill "3" had
    assert feed_all(['{"answer":"Mill \\', '"3\\" had']) == ["Mill ", '"3" had']


def test_text_that_is_not_json_gives_none():
    assert AnswerTextStreamer().feed("not json") is None


# Beyond the plan's cases


def test_a_unicode_escape_split_across_two_chunks_comes_out_as_one_character():
    assert feed_all(['{"answer":"caf\\u00', 'e9 open"']) == ["caf", "é open"]


def test_nothing_new_once_the_answer_string_is_closed():
    streamer = AnswerTextStreamer()
    assert streamer.feed('{"answer":"Done"') == "Done"
    assert not streamer.feed(',"chart":null,"follow_ups":["Why?"]}')


def test_a_json_answer_that_is_not_text_gives_none():
    assert AnswerTextStreamer().feed('{"answer":42}') is None
