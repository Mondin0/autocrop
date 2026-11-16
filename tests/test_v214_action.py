"""Synthetic regression tests for competing individuals and formations."""

from PIL import Image, ImageDraw, ImageFilter

from app.subject import select_target
from app.processor import process_image
from app.archive import process_archive
import pytest
import zipfile


def test_focused_player_beats_blurred_background_formation():
    image = Image.new("RGB", (1200, 800), (120, 120, 120))
    player = (500, 250, 760, 740)
    spectators = [(50, 100, 120, 260), (135, 100, 205, 260),
                  (220, 100, 290, 260)]
    draw = ImageDraw.Draw(image)
    for box in [player, *spectators]:
        for x in range(box[0], box[2], 4):
            draw.rectangle((x, box[1], x + 1, box[3] - 1), fill="black")
    for box in spectators:
        image.paste(image.crop(box).filter(ImageFilter.GaussianBlur(4)), box)
    assert select_target(image, spectators + [player]) == (player, "individual")


def test_focused_formation_remains_whole_before_blurred_spectator():
    image = Image.new("RGB", (1200, 800), (120, 120, 120))
    team = [(100, 400, 160, 550), (180, 405, 240, 555),
            (260, 402, 320, 552)]
    spectator = (330, 300, 450, 780)
    draw = ImageDraw.Draw(image)
    for box in [*team, spectator]:
        for x in range(box[0], box[2], 4):
            draw.rectangle((x, box[1], x + 1, box[3] - 1), fill="black")
    image.paste(image.crop(spectator).filter(ImageFilter.GaussianBlur(4)), spectator)
    assert select_target(image, team + [spectator]) == ((100, 400, 320, 555), "group")


def test_larger_player_wins_over_sharper_distant_row():
    image = Image.new("RGB", (1200, 1800), (120, 120, 120))
    player = (440, 1050, 700, 1400)
    row = [(300, 640, 420, 930), (440, 640, 560, 930),
           (580, 640, 700, 930), (720, 640, 840, 930)]
    draw = ImageDraw.Draw(image)
    for box in [player, *row]:
        for x in range(box[0], box[2], 4):
            draw.rectangle((x, box[1], x + 1, box[3] - 1), fill="black")
    image.paste(image.crop(player).filter(ImageFilter.GaussianBlur(0.5)), player)
    assert select_target(image, row + [player]) == (player, "individual")


def test_small_sharp_spectator_does_not_replace_larger_formation():
    image = Image.new("RGB", (1200, 800), (120, 120, 120))
    team = [(150, 320, 290, 670), (310, 320, 450, 670),
            (470, 320, 610, 670)]
    spectator = (850, 220, 930, 420)
    draw = ImageDraw.Draw(image)
    for box in [*team, spectator]:
        for x in range(box[0], box[2], 4):
            draw.rectangle((x, box[1], x + 1, box[3] - 1), fill="black")
    for box in team:
        image.paste(image.crop(box).filter(ImageFilter.GaussianBlur(1)), box)
    assert select_target(image, team + [spectator]) == ((150, 320, 610, 670), "group")


@pytest.mark.parametrize(("other", "expected"), [
    ((650, 250, 750, 450), "review"),
    ((650, 250, 730, 400), "review"),  # exactly 15% of target
    ((650, 250, 730, 399), "saved"),
    ((600, 250, 700, 450), "saved"),  # entirely inside
    ((700, 250, 800, 450), "saved"),  # touches only
    ((750, 250, 850, 450), "saved"),  # entirely outside
])
def test_partial_relevant_person_requires_review(tmp_path, monkeypatch, other, expected):
    subject = (400, 200, 600, 600)
    monkeypatch.setattr("app.processor.select_target", lambda image, boxes: (subject, "individual"))
    class Detector:
        def detect_people(self, image):
            return [subject, other]
    source = tmp_path / "photo.jpg"
    Image.new("RGB", (1000, 800)).save(source)
    original = source.read_bytes()
    status, detail = process_image(source, tmp_path / "out", tmp_path / "review",
                                   Detector(), (1, 1), 0)
    assert status == expected
    assert source.read_bytes() == original
    if status == "review":
        assert detail == "partial_person"
        assert (tmp_path / "review" / source.name).read_bytes() == original


def test_partial_person_is_original_and_reported_in_zip(tmp_path):
    subject = (400, 200, 600, 600)
    class Detector:
        def detect_people(self, image):
            return [subject, (650, 250, 750, 450)]
    photo = tmp_path / "photo.jpg"
    Image.new("RGB", (1000, 800)).save(photo)
    source, destination = tmp_path / "in.zip", tmp_path / "out.zip"
    with zipfile.ZipFile(source, "w") as archive:
        archive.write(photo, photo.name)
    original = source.read_bytes()
    summary = process_archive(source, destination, Detector(), (1, 1), 0)
    assert summary["review"] == 1
    assert source.read_bytes() == original
    with zipfile.ZipFile(destination) as archive:
        assert set(archive.namelist()) == {"photo.jpg", "reporte.html"}
        assert archive.read("photo.jpg") == photo.read_bytes()
        report = archive.read("reporte.html").decode()
        assert "photo.jpg" in report and "partial_person" in report
