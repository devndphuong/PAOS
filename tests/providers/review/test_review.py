"""Video review sách/truyện (ADR-0049): đọc tư liệu, giấu kết, soát lời bịa, chia cảnh, agent."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

import pytest

from agents.bookreview import director, source
from agents.bookreview.agent import BookReviewAgent
from providers.local_docread.adapter import read_document
from providers.local_illustrate import adapter as illustrate
from sdk.agent import AgentError

_STORY = (
    "Lâm mười chín tuổi nhận việc gác hải đăng sau khi cha mất tích ngoài khơi. "
    "Đêm đầu tiên, Lâm đọc sổ trực ghi về một con tàu không đèn.\n\n"
    * 3
    + "Cái kết bí mật: Lâm thắp đèn cứu một thuyền cá."
)


def test_reads_text_docx_and_epub(tmp_path: Path) -> None:
    plain = tmp_path / "a.txt"
    plain.write_text("Dòng một\n\n\n\nDòng hai", encoding="utf-8")
    assert read_document(plain)["text"] == "Dòng một\n\nDòng hai"

    docx = tmp_path / "a.docx"
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    with zipfile.ZipFile(docx, "w") as z:
        z.writestr(
            "word/document.xml",
            f'<w:document xmlns:w="{w}"><w:body><w:p><w:r><w:t>Chương một</w:t></w:r></w:p>'
            "</w:body></w:document>",
        )
    assert read_document(docx)["text"] == "Chương một"

    epub = tmp_path / "a.epub"
    with zipfile.ZipFile(epub, "w") as z:
        z.writestr(
            "META-INF/container.xml",
            '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="O/b.opf"/></rootfiles></container>',
        )
        z.writestr(
            "O/b.opf",
            '<package xmlns="http://www.idpf.org/2007/opf" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/"><metadata><dc:title>Đèn</dc:title>'
            '<dc:creator>An</dc:creator></metadata><manifest><item id="c" href="c.xhtml"/>'
            '</manifest><spine><itemref idref="c"/></spine></package>',
        )
        z.writestr(
            "O/c.xhtml", "<html><head><title>x</title></head><body><p>Mở đầu</p></body></html>"
        )
    assert read_document(epub) == {"title": "Đèn", "author": "An", "text": "Mở đầu"}


def test_spoiler_free_mode_never_shows_the_ending_to_the_writer() -> None:
    assert "Cái kết bí mật" not in source.hide_ending(_STORY)
    long = "a" * 100_000
    assert len(source.chunks(long)) == source.MAX_CHUNKS


def test_flags_invented_names_numbers_and_copied_sentences() -> None:
    assert source.check_narration("Cậu bé Lâm đọc sổ trực.", _STORY) == []
    flags = source.check_narration("Cậu gặp Minh vào năm 1999.", _STORY)
    assert any("Minh" in f for f in flags)
    assert any("1999" in f for f in flags)
    mixed = source.check_narration("Mỗi chiếc đèn mang the story chưa được kể.", _STORY)
    assert any("tiếng Anh" in f for f in mixed)
    copied = "Lâm mười chín tuổi nhận việc gác hải đăng sau khi cha mất tích ngoài khơi."
    assert any("nguyên văn" in f for f in source.check_narration(copied, _STORY))


@pytest.mark.parametrize("form", list(director.FORMATS))
@pytest.mark.parametrize("seconds", director.DURATIONS)
def test_every_format_opens_with_a_hook_and_ends_with_a_conclusion(form: str, seconds: int) -> None:
    sections = director.plan_sections(form, seconds)
    assert sections[0] == "hook"
    assert sections[-1] == "conclusion"
    assert len(director.FORMATS[form][0]) <= len(sections) <= 16


def test_director_replaces_names_with_looks_and_follows_the_weather() -> None:
    people = [{"name": "Lâm", "appearance_en": "a young man in a raincoat"}]
    scenes = director.storyboard(
        {"id": "rv-abc123", "title": "Đèn", "cover": "bia.png"},
        [
            {"section": "hook", "narration": "Một", "visual": "Lâm stands in the storm"},
            {"section": "conclusion", "narration": "Hai", "visual": "a quiet harbour"},
        ],
        {"characters": people},
    )
    assert "young man in a raincoat" in scenes[0]["prompt"]
    assert "Lâm" not in scenes[0]["prompt"]
    assert scenes[0]["effects"] == ["rain"]
    assert director.CTA in scenes[-1]["narration"]
    assert scenes[1]["image"] == "bia.png"


def test_vietnamese_appearance_is_not_sent_to_the_painter() -> None:
    people = [{"name": "Nhi", "appearance_en": "không rõ"}]
    assert director.art_prompt("Nhi draws a map", people, "anime").startswith("a young adult draws")


def test_illustrations_already_drawn_are_not_drawn_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PAOS_DATA_DIR", str(tmp_path))
    shots = [{"id": "s01", "prompt": "a lighthouse", "seed": 1}]
    missing, results = illustrate.plan(shots)
    assert len(missing) == 1
    Path(results[0]["path"]).write_bytes(b"png")
    assert illustrate.plan(shots)[0] == []


class _Ctx:
    """Giả lập Kernel: mô hình chữ trả JSON cố định, đủ để soát luồng của agent."""

    def __init__(self) -> None:
        self.prompts: list[str] = []
        self.saved: list[str] = []

    async def progress(self, *_args: Any) -> None:
        return None

    async def call(self, capability: str, payload: dict[str, Any]) -> dict[str, Any]:
        assert capability == "text.generate@1"
        self.prompts.append(payload["prompt"])
        wanted = payload["json_schema"]["properties"]
        if "scenes" in wanted:
            count = wanted["scenes"]["minItems"]
            scene = {"narration": "Lâm đọc sổ trực.", "visual_en": "a lighthouse in fog"}
            return {"text": json.dumps({"scenes": [scene] * count})}
        return {"text": json.dumps({"premise": "Gác đèn", "characters": []})}

    async def write_artifact(self, kind: str, name: str, content: str, **_kw: Any) -> str:
        self.saved.append(name)
        return name


async def _plan(project: dict[str, Any]) -> tuple[_Ctx, dict[str, Any]]:
    ctx = _Ctx()
    agent = BookReviewAgent()
    await agent.initialize(ctx)  # type: ignore[arg-type]
    plan = await agent.think({"review": {"mode": "plan", "project": project}})
    return ctx, (await agent.execute(plan)).data


async def test_plan_builds_a_storyboard_without_reading_the_ending() -> None:
    project = {
        "id": "rv-abc123",
        "title": "Người giữ đèn",
        "category": "novel",
        "source_text": _STORY,
        "settings": {"format": "quick", "duration": "60", "spoiler": False},
    }
    ctx, result = await _plan(project)
    assert result["scenes"][0]["section"] == "hook"
    assert len(result["scenes"]) == len(director.plan_sections("quick", 60))
    assert result["coverage"]["ending_hidden"] is True
    assert not any("Cái kết bí mật" in p for p in ctx.prompts)
    assert ctx.saved == ["ke-hoach.json"]


async def test_a_title_alone_is_refused_instead_of_invented() -> None:
    with pytest.raises(AgentError, match="Thiếu tư liệu"):
        await _plan({"title": "Truyện nào đó", "category": "novel", "settings": {}})


def test_fast_drawings_never_reuse_slow_ones(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("PAOS_DATA_DIR", str(tmp_path))
    from providers.local_illustrate.adapter import plan  # noqa: PLC0415

    shot = [{"id": "a", "prompt": "a quiet street"}]
    slow, fast = plan(shot)[1][0]["path"], plan(shot, "", True)[1][0]["path"]
    assert slow != fast
    assert plan(shot, "", False)[1][0]["path"] == slow  # tranh cũ trong kho vẫn dùng được
