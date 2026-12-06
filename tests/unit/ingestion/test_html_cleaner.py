"""Silver HTML cleaner on markup shaped like the 2026-11 Fandom render (ING-003, ING-012, E3-E5)."""

import json
from datetime import UTC, datetime

import pytest

from app.domain.ingestion.documents import BlockKind, TurnKind
from app.domain.interfaces.silver import CleaningError
from app.domain.interfaces.wiki_ingestion import ParsedPage
from app.infrastructure.ingestion.silver import html_cleaner
from app.infrastructure.ingestion.silver.html_cleaner import HtmlCleaner, pageprops_infoboxes
from app.infrastructure.ingestion.silver.rules import load_cleaning_rules

RULES = load_cleaning_rules()
TOOLTIP = (
    '<span class="custom-tt-wrapper mw-collapsible">'
    '<span class="mw-collapsible-toggle">{visible}</span>'
    '<span class="mw-collapsible-content"><span class="wuwa-extra-effect-header">{visible}</span>'
    '<span class="wuwa-extra-effect-content">{definition}</span></span></span>'
)
GENDER = (
    '<span>(‍<span class="custom-tt-wrapper"><span class="mw-collapsible-toggle">he</span>'
    '<span class="mw-collapsible-content">Text for male Rover</span></span>‍/'
    '<span class="custom-tt-wrapper"><span class="mw-collapsible-toggle">she</span>'
    '<span class="mw-collapsible-content">Text for female Rover</span></span>‍)</span>'
)
NAME = (
    '(‍<span class="custom-tt-wrapper"><span class="mw-collapsible-toggle">Rover</span>'
    '<span class="mw-collapsible-content">The player\'s chosen name for Rover</span></span>‍)'
)


def _clean(body: str, family: str | None = "lore", properties: dict | None = None):
    page = ParsedPage(
        page_id=1,
        title="Page",
        revid=2,
        html=f'<div class="mw-parser-output">{body}</div>',
        categories=(),
        templates=(),
        sections=(),
        properties=properties or {},
        url="u",
        license="CC BY-SA",
        fetched_at=datetime(2026, 11, 2, tzinfo=UTC),
    )
    return HtmlCleaner(RULES).clean(page, family)


def test_lead_sentence_split_by_inline_tags_stays_one_paragraph() -> None:
    doc = _clean(
        '<b>Chisa</b> is a <a title="Resonator">Resonator</a> from '
        '<a title="Ashinohara">Ashinohara</a>.'
    )

    assert [(b.kind, b.text) for b in doc.blocks] == [
        (BlockKind.PROSE, "Chisa is a Resonator from Ashinohara.")
    ]
    assert doc.links == ("Resonator", "Ashinohara")


def test_sections_are_tracked_and_non_lore_sections_skipped() -> None:
    doc = _clean(
        '<h2><span class="mw-headline">Story</span><span class="mw-editsection">[edit]</span></h2>'
        "<p>Kept.</p>"
        "<h3>Childhood</h3><p>Nested.</p><h2>Gallery</h2><p>Dropped.</p><h2>Change History</h2>"
        "<p>Gone.</p>"
    )

    assert [(b.section, b.text) for b in doc.blocks] == [
        (("Story",), "Kept."),
        (("Story", "Childhood"), "Nested."),
    ]
    assert doc.removed["skipped_section"] > 0


def test_ui_media_and_navboxes_are_removed_with_reasons() -> None:
    doc = _clean(
        '<p>Text<sup class="reference">[1]</sup> here.</p><table class="navbox"><tr><td>Nav</td>'
        "</tr></table>"
        '<span class="audio-button"><a>Media:X.ogg</a></span><div class="toc">Contents</div>'
    )

    assert [b.text for b in doc.blocks] == ["Text here."]
    assert {"references", "ui", "media"} <= doc.removed.keys()


def test_tooltips_feed_the_glossary_and_rendering_hints_do_not() -> None:
    tooltip = TOOLTIP.format(visible="Ashinohara", definition="A nation.")
    doc = _clean(f"<p>Born in {tooltip}. Hi {NAME}, {GENDER} said.</p>")

    assert doc.blocks[0].text == "Born in Ashinohara. Hi Rover, (he/she) said."
    assert [(g.term, g.definition) for g in doc.glossary] == [("Ashinohara", "A nation.")]


def test_dialogue_keeps_speakers_narration_and_choice_branches() -> None:
    doc = _clean(
        '<h2>Dialogue</h2><div class="dialogue"><dl><dt>Head to the city</dt>'
        '<dd><span class="audio-button">a</span> <b>Ciaccona:</b> A song.</dd>'
        "<dd>What about it?<dl><dd><b>Rover:</b> Tell me more.</dd></dl></dd></dl></div>"
    )

    [block] = doc.blocks
    assert block.kind is BlockKind.DIALOGUE
    assert [(t.kind, t.speaker, t.text, t.depth) for t in block.turns] == [
        (TurnKind.NARRATION, None, "Head to the city", 0),
        (TurnKind.LINE, "Ciaccona", "A song.", 0),
        (TurnKind.CHOICE, None, "What about it?", 0),
        (TurnKind.LINE, "Rover", "Tell me more.", 1),
    ]
    assert block.text.splitlines()[-1] == "  Rover: Tell me more."


def test_voiceline_rows_keep_desktop_title_and_unlock_condition() -> None:
    doc = _clean(
        '<h2>About Voicelines</h2><table class="wikitable"><tr class="hidden"><th>Title</th>'
        "<th>Details</th></tr>"
        '<tr><th class="mobile-only">Thoughts: II</th></tr>'
        '<tr><th class="hidden">Thoughts: II<hr/><div><small><i>Intimacy Lv. 1</i></small></div>'
        "</th>"
        '<td><span class="audio-button hidden">Media:x.ogg</span>'
        "When I was little, I'd sit on the porch listening to cicadas "
        "while cutting colored paper into goldfish."
        '</td></tr><tr><th class="hidden">Greeting</th><td>Hello.</td></tr></table>'
    )

    story, facts = doc.blocks
    assert (story.kind, story.title, story.variant) == (
        BlockKind.STORY,
        "Thoughts: II",
        "Intimacy Lv. 1",
    )
    assert story.text.startswith("When I was little")
    assert (facts.kind, facts.text) == (BlockKind.FACTS, "Greeting: Hello.")


def test_story_tables_use_the_multi_header_row_as_title() -> None:
    doc = _clean(
        '<table class="article-table"><tr><th>The Long Rainy Season</th><th>'
        "<small>Unlocks at Intimacy Lv. 2</small></th></tr>"
        '<tr><td colspan="2"><p>Her fifteenth summer smelled of pencil shavings.<br/>'
        "<br/>Second paragraph of the story.</p></td></tr></table>"
    )

    [story] = doc.blocks
    assert (story.title, story.variant) == ("The Long Rainy Season", "Unlocks at Intimacy Lv. 2")
    assert (
        story.text
        == "Her fifteenth summer smelled of pencil shavings.\n\nSecond paragraph of the story."
    )


def test_generic_tables_repeat_the_header_on_each_row() -> None:
    doc = _clean(
        "<table><tr><th>Event</th><th>Version</th></tr><tr><td>Cubie Wars</td><td>3.4</td></tr>"
        "<tr><td>Artisan's Search</td><td>3.6</td></tr></table>"
    )

    assert (
        doc.blocks[0].text
        == "Event: Cubie Wars; Version: 3.4\nEvent: Artisan's Search; Version: 3.6"
    )


def test_tabbers_become_variants_instead_of_merged_text() -> None:
    doc = _clean(
        '<div class="wds-tabber"><ul class="wds-tabs"><li>'
        '<div class="wds-tabs__tab-label">Male</div></li>'
        '<li><div class="wds-tabs__tab-label">Female</div></li></ul>'
        '<div class="wds-tab__content"><p>His line.</p></div><div class="wds-tab__content">'
        "<p>Her line.</p></div></div>"
    )

    assert [(b.text, b.variant) for b in doc.blocks] == [
        ("His line.", "Male"),
        ("Her line.", "Female"),
    ]


def test_lists_render_one_item_per_line() -> None:
    doc = _clean("<h2>Steps</h2><ol><li>Return to the city</li><li>Find <b>Ciaccona</b></li></ol>")

    assert doc.blocks[0].text == "- Return to the city\n- Find Ciaccona"


def test_boilerplate_lines_and_broken_wikitext_are_cleaned() -> None:
    doc = _clean(
        "<p>Disclaimer: This is a compilation of Skip summary and may not reflect the story.</p>"
        "<p>See [[Cubie Wars|]] and the False Sovereign|figure]] ahead}}.</p>"
    )

    assert [b.text for b in doc.blocks] == ["See Cubie Wars and the figure ahead."]
    assert doc.removed["repaired_markup"] == 3


def test_description_wrapper_keeps_its_title() -> None:
    doc = _clean(
        '<dd><div class="description-wrapper"><div class="description-title">'
        "<b>Quest Description</b></div>"
        '<hr class="description-separator"/>'
        '<div class="description-content">A swordsman arrives.</div></div></dd>'
    )

    assert [(b.title, b.text) for b in doc.blocks] == [
        ("Quest Description", "A swordsman arrives.")
    ]


def test_pageprops_infobox_is_flattened_and_preferred_over_the_dom() -> None:
    infobox = [
        {
            "data": [
                {"type": "title", "data": {"value": "Chisa", "source": "name"}},
                {"type": "image", "data": [{"url": "x"}]},
                {
                    "type": "group",
                    "data": {
                        "value": [
                            {
                                "type": "data",
                                "data": {
                                    "source": "voiceCN",
                                    "value": 'Zhang Qi<sup class="reference"><a>[1]</a></sup>',
                                },
                            },
                            {"type": "data", "data": {"source": "ally", "value": "A<br/>B"}},
                        ]
                    },
                },
            ]
        }
    ]
    dom = (
        '<aside class="portable-infobox"><div class="pi-data" data-source="name">'
        '<div class="pi-data-value">DOM</div></div></aside><p>Body.</p>'
    )

    doc = _clean(dom, properties={"infoboxes": json.dumps(infobox)})

    assert doc.infoboxes == ({"name": "Chisa", "voiceCN": "Zhang Qi", "ally": "A\nB"},)
    assert [b.text for b in doc.blocks] == ["Body."]


def _voice_infobox(english: str) -> list[dict]:
    return [
        {
            "data": [
                {"type": "data", "data": {"source": "name", "value": "Chisa"}},
                {"type": "data", "data": {"source": "voiceEN", "value": english}},
            ]
        }
    ]


VOICE_DOM = (
    '<aside class="portable-infobox"><div class="pi-data" data-source="voiceEN">'
    '<div class="pi-data-value"><a class="extiw" href="https://imdb.example/1">Leader Looi</a>'
    '<sup class="reference">[1]</sup></div></div></aside><p>Body text.</p>'
)


def test_interwiki_link_in_pageprops_is_recovered_from_the_dom() -> None:
    marker = '<!--IWLINK\'" 21--><sup class="reference">[1]</sup>'

    doc = _clean(VOICE_DOM, properties={"infoboxes": json.dumps(_voice_infobox(marker))})

    assert doc.infoboxes == ({"name": "Chisa", "voiceEN": "Leader Looi"},)


def test_partly_resolved_value_never_stays_as_a_fragment() -> None:
    fragment = '<!--IWLINK\'" 3--> (Female)'
    infobox = _voice_infobox(fragment)

    assert pageprops_infoboxes({"infoboxes": json.dumps(infobox)}) == ({"name": "Chisa"},)


def test_marker_with_no_dom_value_leaves_the_field_out() -> None:
    marker = '<!--IWLINK\'" 21-->'

    doc = _clean("<p>Body text.</p>", properties={"infoboxes": json.dumps(_voice_infobox(marker))})

    assert doc.infoboxes == ({"name": "Chisa"},)


def test_dom_infobox_is_the_fallback() -> None:
    doc = _clean(
        '<aside class="portable-infobox"><div class="pi-data" data-source="age">'
        '<div class="pi-data-value">18<sup class="reference">[1]</sup></div></div></aside>'
    )

    assert doc.infoboxes == ({"age": "18"},)


@pytest.mark.parametrize("html", ["", "<div></div>", '<p class="mw-empty-elt"></p>'])
def test_empty_pages_yield_no_blocks(html: str) -> None:
    assert _clean(html).blocks == ()


def test_version_changes_with_the_config() -> None:
    assert HtmlCleaner(RULES).version == f"{RULES.cleaner_version}+{RULES.config_hash}"


def test_ruby_glosses_stay_readable_instead_of_gluing_words() -> None:
    doc = _clean("<p>Our <ruby>gourds<rp>(</rp><rt>Terminals</rt><rp>)</rp></ruby> are out.</p>")

    assert doc.blocks[0].text == "Our gourds (Terminals) are out."


def test_horizontal_rules_separate_lines() -> None:
    doc = _clean("<div><big><b>Field Report</b></big><hr/><b>No. 10826</b></div>")

    assert doc.blocks[0].text == "Field Report\nNo. 10826"


def test_tables_inside_wrapper_divs_stay_tables() -> None:
    doc = _clean(
        '<div class="mw-collapsible"><p>Rank table</p><table><tr><th>UL</th><th>EXP</th></tr>'
        "<tr><td>1</td><td>400</td></tr></table></div>"
    )

    assert [(b.kind, b.text) for b in doc.blocks] == [
        (BlockKind.PROSE, "Rank table"),
        (BlockKind.TABLE, "UL: 1; EXP: 400"),
    ]


def test_broken_file_embeds_leave_no_file_name() -> None:
    doc = _clean(
        '<p>See <span typeof="mw:Error mw:File"><a><span>File:Lily.png</span></a></span> here.</p>'
    )

    assert doc.blocks[0].text == "See here."


def test_dpl_listing_is_dropped_but_its_links_become_relations() -> None:
    doc = _clean(
        "<p>Intro stays.</p><p><b>1</b> Resonator matches the category selection:</p>"
        '<table><tr><th>Resonator</th></tr><tr><td><a title="Lily">Lily</a></td></tr></table>'
    )

    assert [b.text for b in doc.blocks] == ["Intro stays."]
    assert doc.links == ("Lily",)
    assert doc.removed["generated_table"] > 0


def test_game_client_tags_are_resolved() -> None:
    doc = _clean(
        "<p>The next 2 {Cus:Sap,S=stage P=stages SapTag=A} use "
        "{Cus:Ipt,Touch=Tap PC=Press Gamepad=Press}.</p>"
    )

    assert doc.blocks[0].text == "The next 2 stages use Tap."


def test_infobox_values_keep_tooltip_toggles_only() -> None:
    value = (
        '<span class="custom-tt-wrapper"><span class="mw-collapsible-toggle">Lord</span>'
        '<span class="mw-collapsible-content">Text for male Rover</span></span> Arbiter'
    )
    infobox = [{"data": [{"type": "data", "data": {"source": "title2", "value": value}}]}]

    doc = _clean("<p>Body.</p>", properties={"infoboxes": json.dumps(infobox)})

    assert doc.infoboxes == ({"title2": "Lord Arbiter"},)


def test_gendered_game_tags_and_attachment_markers_are_repaired() -> None:
    doc = _clean("<p>An army in {Male=him;Female=her}! [ATTACHMENT:Lemonblast.jpg]</p>")

    assert doc.blocks[0].text == "An army in him/her!"


def test_other_languages_are_read_before_the_section_is_skipped() -> None:
    doc = _clean(
        '<h2><span class="mw-headline" id="Other_Languages">Other Languages</span></h2>'
        "<table><tr><th>Language</th><th>Official Name</th></tr>"
        "<tr><td>English</td><td>Chisa</td></tr><tr><td>Japanese</td><td>\u5343\u54b2</td></tr></table>"
    )

    assert doc.other_names == (("Japanese", "\u5343\u54b2"),)
    assert doc.blocks == ()


def test_chat_messages_inside_dialogue_become_turns_in_order() -> None:
    doc = _clean(
        '<div class="dialogue"><dl><dt>Open the chat</dt></dl>'
        '<div class="wuwawl-container"><div class="wuwawl-group"><div class="wuwawl-group-content">'
        '<div class="wuwawl-author">Chisa</div><div class="wuwawl-content">Are you okay?</div>'
        '<div class="wuwawl-content">Please reply.</div></div></div>'
        '<div class="wuwawl-notice">Friend sent a nudge</div>'
        '<div class="wuwawl-choice"><div class="wuwawl-choice-header">Send</div>'
        '<div class="wuwawl-choice-content">Sorry.</div></div></div></div>'
    )

    [block] = doc.blocks
    assert [(t.kind, t.speaker, t.text) for t in block.turns] == [
        (TurnKind.NARRATION, None, "Open the chat"),
        (TurnKind.LINE, "Chisa", "Are you okay?"),
        (TurnKind.LINE, "Chisa", "Please reply."),
        (TurnKind.LINE, None, "Friend sent a nudge"),
        (TurnKind.CHOICE, None, "Sorry."),
    ]


def test_text_beside_dialogue_lists_is_kept_as_narration() -> None:
    doc = _clean(
        '<div class="dialogue"><p>(Cutscene plays)</p><dl><dd><b>A:</b> Hi.</dd></dl>'
        "<h3>Idle</h3><ul><li>Bye.</li></ul>Loose text</div>"
    )

    assert [t.text for t in doc.blocks[0].turns] == [
        "(Cutscene plays)",
        "Hi.",
        "Idle",
        "Bye.",
        "Loose text",
    ]


def test_sections_swallowed_by_a_dialogue_box_still_obey_skip_rules() -> None:
    doc = _clean(
        '<div class="dialogue"><dl><dd><b>A:</b> Hi.</dd></dl><h2>Gallery</h2><p>Dropped.</p>'
        "<h2>Trivia</h2><p>Kept.</p></div>"
    )

    assert [t.text for t in doc.blocks[0].turns] == ["Hi.", "Trivia", "Kept."]


def test_nested_dl_directly_inside_a_dl_is_kept_one_level_deeper() -> None:
    doc = _clean('<div class="dialogue"><dl><dt>Go</dt><dl><dd>Inner line.</dd></dl></dl></div>')

    assert [(t.text, t.depth) for t in doc.blocks[0].turns] == [("Go", 0), ("Inner line.", 1)]


def test_lost_dialogue_text_fails_the_page_instead_of_passing_silently(monkeypatch) -> None:
    monkeypatch.setattr(html_cleaner, "_dialogue_child", lambda child, depth: iter(()))

    with pytest.raises(CleaningError, match="lost source text"):
        _clean('<div class="dialogue"><dl><dd><b>A:</b> Hi.</dd></dl></div>')


def test_lines_written_after_a_nested_branch_stay_after_it() -> None:
    doc = _clean(
        '<div class="dialogue"><dl><dd>Pick one<dl><dd><b>A:</b> Branch line.</dd></dl>'
        "<b>B:</b> Line after the branch.</dd></dl></div>"
    )

    assert [(t.kind, t.speaker, t.text, t.depth) for t in doc.blocks[0].turns] == [
        (TurnKind.CHOICE, None, "Pick one", 0),
        (TurnKind.LINE, "A", "Branch line.", 1),
        (TurnKind.LINE, "B", "Line after the branch.", 0),
    ]


def test_sticker_only_chat_message_does_not_fail_the_page() -> None:
    doc = _clean(
        '<div class="dialogue"><div class="wuwawl-container"><div class="wuwawl-group">'
        '<div class="wuwawl-author">Rover</div></div>'
        '<div class="wuwawl-group"><div class="wuwawl-author">Chisa</div>'
        '<div class="wuwawl-content">Hello.</div></div></div></div>'
    )

    assert [(t.speaker, t.text) for t in doc.blocks[0].turns] == [("Chisa", "Hello.")]


def test_clean_page_explains_all_of_its_source_text() -> None:
    doc = _clean(
        '<h2>Story</h2><p>Kept text<sup class="reference">[1]</sup>.</p>'
        '<table class="navbox"><tr><td>Nav</td></tr></table><h2>Gallery</h2><p>Skipped.</p>'
        "<p>See [[Cubie Wars|]].</p>"
    )

    assert doc.unexplained_text == ()
    assert doc.source_chars > 0


def test_text_the_cleaner_silently_drops_is_reported(monkeypatch) -> None:
    monkeypatch.setattr(html_cleaner, "_element_blocks", lambda element, section, rules: iter(()))

    doc = _clean("<p>This important lore vanished.</p>")

    assert doc.unexplained_text == ("thisimportantlorevanished",)
    assert doc.unexplained_chars == doc.source_chars


def test_classes_outside_the_baseline_are_reported_with_digits_folded() -> None:
    doc = _clean('<p class="tocsection-11 brand-new-widget-7">Hi</p>')

    assert doc.unknown_markup == ("brand-new-widget-N",)


def test_table_labels_no_row_lines_up_with_are_kept() -> None:
    doc = _clean(
        "<table><tr><th>Icon</th><th>Rarity</th><th>Name</th></tr>"
        "<tr><td>A</td><td>B</td></tr></table>"
    )

    assert doc.blocks[0].text == "Icon; Rarity; Name\nA; B"
    assert doc.unexplained_text == ()


def test_story_entries_without_a_body_keep_their_title() -> None:
    doc = _clean(
        '<table><tr><th>Top of the Tower</th><th>Unlocks at Lv. 3</th></tr>'
        '<tr><td colspan="2"></td></tr></table>'
    )

    assert doc.blocks[0].text == "Top of the Tower Unlocks at Lv. 3"


def test_weapon_ascension_section_and_toggle_ui_are_dropped() -> None:
    doc = _clean(
        "<p>A sword.</p><h2>Ascensions and Stats</h2>"
        '<span class="mw-customtoggle-toggle-ascension">Toggle Ascension Materials</span>'
        '<div class="ascension"><p>Ascension Cost (1 → 2)</p></div>'
        '<div class="ascension-stats"><p>ATK 100</p></div>'
        '<a class="wds-button">Expand</a><h2>Passive</h2><p>Raises ATK.</p>',
        family="weapon",
    )

    assert [b.text for b in doc.blocks] == ["A sword.", "Raises ATK."]
    assert doc.unknown_markup == ()


def test_toggle_and_ascension_classes_are_dropped_even_outside_the_section() -> None:
    doc = _clean(
        '<p>Kept.</p><div class="ascension">Cost</div>'
        '<span class="mw-customtoggle-toggle-ascension">Toggle</span><a class="wds-button">Go</a>',
        family="weapon",
    )

    assert [b.text for b in doc.blocks] == ["Kept."]


def test_tier_b_markup_classes_are_in_the_baseline() -> None:
    body = (
        '<p class="pi-theme-3 type-item type-weapon pi-horizontal-group-no-labels '
        'embedvideo-lazymedia alternating2">Text</p>'
    )

    assert _clean(body).unknown_markup == ()


@pytest.mark.parametrize(
    "lead",
    [
        "There are 10 NPCs located in Huanglong:",
        "There is 1 Item that can be crafted using Iron Ore:",
        "There are 3 Quests that reward this Item:",
    ],
)
def test_dangling_listing_lead_lines_are_boilerplate(lead) -> None:
    doc = _clean(f"<p>Real text.</p><p>{lead}</p>", family="npc")

    assert [b.text for b in doc.blocks] == ["Real text."]


def test_prose_that_merely_starts_with_there_are_is_kept() -> None:
    doc = _clean("<p>There are many stories about her.</p>")

    assert [b.text for b in doc.blocks] == ["There are many stories about her."]


MAIL = (
    '<table class="wikitable"><tr><th colspan="2"><big>Thanks</big></th></tr>'
    "<tr><th>Sender</th><td>Dev Team</td></tr><tr><th>Date</th><td>2024-05-26</td></tr>"
    '<tr><td colspan="2">Dear Rovers, thank you for playing with us and for your constant support.'
    "</td></tr><tr><th>Attachments</th><td>{attachments}</td></tr></table>"
)
CARD = (
    '<span class="card-list-container"><div class="card-container"><span class="card-body">'
    '<span class="card-text card-font"> {count}</span></span>'
    '<span class="card-caption"> <a title="{name}">{name}</a></span></div></span>'
)


def test_mail_attachments_keep_item_names_and_counts() -> None:
    cards = CARD.format(name="Voucher", count="1") + CARD.format(name="Shell Credit", count="5000")

    doc = _clean(MAIL.format(attachments=cards), family="mail")

    facts = next(b for b in doc.blocks if b.kind is BlockKind.FACTS)
    assert "Attachments: Voucher x1, Shell Credit x5000" in facts.text
    assert "Date: 2024-05-26" in facts.text


def test_cards_outside_labelled_fact_rows_are_still_dropped() -> None:
    card = CARD.format(name="X", count="1")
    doc = _clean(f"<p>Intro.</p><table><tr><th>Rewards</th><td>{card}</td></tr></table>")

    assert "X" not in "".join(b.text for b in doc.blocks)


def test_family_contracts_cover_the_tier_b_text_families() -> None:
    contracts = RULES.contracts

    for family in ("quest", "npc", "echo", "weapon", "sonata"):
        assert contracts[family].requires_infobox
    assert BlockKind.DIALOGUE in contracts["event_story"].required_kinds
    assert not contracts["quest"].required_kinds


def test_half_written_links_and_empty_template_calls_leave_no_residue() -> None:
    doc = _clean(
        '<dl><dd><b>Rebecca:</b> [[<a href="/wiki/Pilar" title="Pilar">Pilar</a>, uh... gone.</dd>'
        "<dd>Series([], ) <b>Zhezhi:</b> Actually...</dd></dl>"
        "<dl><dt>(Obtain 5 Pavo Plum]]</dt></dl>"
    )

    text = "\n".join(b.text for b in doc.blocks)
    assert RULES.residue.search(text) is None
    assert "Pilar, uh... gone." in text
    assert "Zhezhi: Actually..." in text


def test_tabber_with_labels_in_a_wrapper_div_keeps_every_tab() -> None:
    doc = _clean(
        '<div class="wds-tabber"><div class="wds-tabs__wrapper"><ul class="wds-tabs"><li>'
        '<div class="wds-tabs__tab-label">Help</div></li>'
        '<li><div class="wds-tabs__tab-label">Expose</div></li></ul></div>'
        '<div class="wds-tab__content"><p>Kept quiet.</p></div>'
        '<div class="wds-tab__content"><p>Told everyone.</p></div></div>'
    )

    assert [(b.text, b.variant) for b in doc.blocks] == [
        ("Kept quiet.", "Help"),
        ("Told everyone.", "Expose"),
    ]
    assert doc.unexplained_text == ()


def test_tabber_without_labels_still_keeps_its_contents() -> None:
    doc = _clean(
        '<div class="wds-tabber"><div class="wds-tab__content"><p>First path.</p></div>'
        '<div class="wds-tab__content"><p>Second path.</p></div></div>'
    )

    assert [b.text for b in doc.blocks] == ["First path.", "Second path."]


def test_chat_outside_a_dialogue_box_becomes_dialogue() -> None:
    doc = _clean(
        '<div class="wuwawl-container"><div class="wuwawl-group">'
        '<div class="wuwawl-author">Bertolt</div><div class="wuwawl-content">It is me.</div>'
        "</div></div>"
    )

    assert [b.kind for b in doc.blocks] == [BlockKind.DIALOGUE]
    assert doc.blocks[0].turns[0].speaker == "Bertolt"


@pytest.mark.parametrize("text", ["Log File: 3", "She sent you a file: the map", "Media: press"])
def test_prose_mentioning_a_file_is_not_residue(text: str) -> None:
    assert RULES.residue.search(text) is None


@pytest.mark.parametrize("text", ["File:Lily.png", "see Media:Theme.ogg"])
def test_namespace_links_are_residue(text: str) -> None:
    assert RULES.residue.search(text) is not None
