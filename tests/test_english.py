"""The gate that lets only English words reach the voices."""
import pytest

from animecreator import english
from animecreator.errors import AppError
from animecreator.schema import Line, Term


@pytest.mark.parametrize("text", ["ドン", "쾅", "你好", "नमस्ते", "Hello ドン", "", "   ", "...", "!!", "123", "Привет", "Hello мир", "Ａ－ド"])
def test_everything_but_english_is_refused(text):
    with pytest.raises(AppError) as error:
        english.check(text)
    assert error.value.code == "not_english"


@pytest.mark.parametrize("text", ["Café, 3 o'clock!", "Hello.", "It costs 5 €… naïve, isn’t it?", "Ha ha!"])
def test_english_passes(text):
    english.check(text)


def line(text: str, **more) -> Line:
    return Line(**{"id": "l_1", "text_ids": ["t_1"], "beat": "b_1", "speaker": "pepper", "source_text": text, "source_lang": "en", "text_en": text, **more})


def approve(text: str, terms=(), **more):
    return english.approve(line(text, **more), list(terms), voice="af_heart")


def test_a_spoken_line_is_only_made_by_the_gate():
    with pytest.raises(TypeError):
        english.SpokenLine(id="l_1", speaker="x", text="ドン", say="ドン", voice="af_heart", emotion="neutral", speed=1.0, pitch=1.0)
    spoken = approve("Hello.")
    assert (spoken.text, spoken.voice) == ("Hello.", "af_heart")
    with pytest.raises(AttributeError):
        spoken.say = "ドン"
    with pytest.raises(AppError):
        approve("쾅")


@pytest.mark.parametrize("voice", ["jf_alpha", "hf_beta", "zf_xiaobei", "ef_dora", "", "af_heart; rm"])
def test_other_voices_are_refused(voice):
    with pytest.raises(AppError) as error:
        english.approve(line("Hello."), [], voice=voice)
    assert error.value.code == "voice_not_english"


def test_names_are_said_as_the_glossary_wants():
    terms = [Term(source="Thyme", english="Thyme", say="Time", type="name"), Term(source="鬼", english="Oni", say="", type="term")]
    spoken = approve("Thyme! Oni and Thymes are here.", terms)
    assert spoken.say == "Time! Oni and Thymes are here." and spoken.text == "Thyme! Oni and Thymes are here."


@pytest.mark.parametrize("text, say", [("A... wait!", "Ah... wait!"), ("I... I can't", "I... I can't"), ("W-what?!", "What?"), ("NOOOO WAY", "Nooo way"),
                                       ("“The cold”… *sigh* no", "The cold... no"), ("A good set", "A good set"), ("NASA is here", "NASA is here"),
                                       ("RUN! IT IS BEHIND YOU!", "Run! It is behind you!")])
def test_lettering_is_turned_into_speech(text, say):
    assert approve(text).say == say


@pytest.mark.parametrize("text, say", [("Hyaaah!!!", "Yaah!"), ("HYAAAH!", "Yaah!"), ("Hyah!", "Yaah!"), ("Waaah! Help!", "Waah! Help!"), ("Haah...", "Haah..."), ("The bazaar", "The bazaar"), ("Hyacinth", "Hyacinth")])
def test_a_drawn_out_cry_is_one_sound(text, say):
    """The voice read 'Hyaaah' as 'high-aa-uh' and 'Waaah' as 'waa-uh'."""
    assert approve(text).say == say


def test_a_pronunciation_must_be_english_too():
    with pytest.raises(AppError):
        approve("Oni!", [Term(source="鬼", english="Oni", say="鬼", type="term")])

def test_dots_before_a_line_are_not_spoken():
    """The voice made a sound of them: '... I give up.' was heard as 'as I give up'."""
    assert english.speakable("... I give up.", []) == "I give up."
    assert english.speakable("…but Pepper, wait...", []) == "But Pepper, wait..."
    assert english.speakable("Hmm... For the Lightning Dragon...", []) == "Hmm... For the Lightning Dragon..."

def test_a_person_can_correct_how_one_line_is_spoken():
    """The subtitle stays as it is written, and the correction must be English too."""
    line = Line(id="l_1", text_ids=["t_1"], beat="b", speaker="x", source_text="", source_lang="en", text_en="... It's a plant!", say="It's a plant")
    spoken = english.approve(line, [], "bf_emma")
    assert (spoken.text, spoken.say) == ("... It's a plant!", "It's a plant")
    with pytest.raises(AppError):
        english.approve(line.model_copy(update={"say": "ドン"}), [], "bf_emma")


@pytest.mark.parametrize("text, say", [("This is *really* bad.", "This is really bad."), ("*Hello*", "Hello"), ("No... *GASP* not you", "No... not you"), ("In 1945...", "In 1945...")])
def test_words_between_stars_are_said_and_only_sounds_are_not(text, say):
    assert approve(text).say == say


def test_a_line_that_cannot_be_said_is_named():
    with pytest.raises(AppError) as error:
        approve("*sigh*")
    assert "l_1" in error.value.message
