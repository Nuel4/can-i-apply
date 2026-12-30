"""Load job posts from markdown files."""
from dataclasses import dataclass
from pathlib import Path

REQUIRED = {"title", "company", "location", "workplace"}


@dataclass(frozen=True)
class Chunk:
    """One section of a job post. This is what the search finds."""
    id: str
    job_id: str
    title: str
    company: str
    location: str
    section: str
    text: str

    @property
    def search_text(self) -> str:
        """A section alone can lose its meaning, so the job's name is searched with it."""
        return f"{self.title} at {self.company} ({self.location}). {self.section}: {self.text}"


@dataclass(frozen=True)
class Job:
    id: str
    info: dict[str, str]
    sections: list[tuple[str, str]]

    @property
    def text(self) -> str:
        return "\n".join(f"{heading}\n{text}" for heading, text in self.sections)

    @property
    def chunks(self) -> list[Chunk]:
        return [Chunk(f"{self.id}#{n}", self.id, self.info["title"], self.info["company"],
                      self.info["location"], heading, text) for n, (heading, text) in enumerate(self.sections)]


def parse_job(path: Path) -> Job:
    parts = path.read_text(encoding="utf-8").split("---", 2)
    if len(parts) != 3 or parts[0].strip():
        raise ValueError(f"{path.name}: the file must start with a --- header")
    pairs = (line.partition(":") for line in parts[1].strip().splitlines())
    info = {key.strip(): value.strip() for key, _, value in pairs}
    if missing := REQUIRED - info.keys():
        raise ValueError(f"{path.name}: missing {', '.join(sorted(missing))}")
    sections = []
    for block in ("\n" + parts[2]).split("\n## ")[1:]:
        heading, _, text = block.partition("\n")
        if text := " ".join(text.split()):
            sections.append((heading.strip(), text))
    return Job(path.stem, info, sections)


def load_jobs(folder: Path) -> list[Job]:
    jobs = [parse_job(path) for path in sorted(folder.glob("*.md"))]
    if not jobs:
        raise ValueError(f"No job posts found in {folder}")
    return jobs
