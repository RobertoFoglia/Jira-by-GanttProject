from jira_gantt.gan.notes import compose, parse


def test_user_text_survives_the_application_section() -> None:
    text = compose("Waiting for the customer", ["At risk (computed on 2026-10-22):", "- to estimate"])
    assert (
        text
        == "Waiting for the customer\n\n[jira-gantt]\nAt risk (computed on 2026-10-22):\n- to estimate\n[/jira-gantt]"
    )
    note = parse(text)
    assert note.user_text == "Waiting for the customer"
    assert note.app_lines == ("At risk (computed on 2026-10-22):", "- to estimate")
    assert compose(note.user_text, []) == "Waiting for the customer"


def test_older_application_notes_without_markers() -> None:
    for old in (
        "At risk (computed on 2026-10-22):\n- to estimate",
        "A rischio (calcolato il 2026-10-22):\n- da stimare",
    ):
        note = parse(old)
        assert note.user_text == ""
        assert len(note.app_lines) == 2
    assert parse("Just a note").app_lines == ()
    assert parse(None).user_text == ""
