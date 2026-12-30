"""Compare a post's requirements with what the student needs. Plain code decides here, not the LLM,
so the same facts always give the same answer."""
from typing import Literal

from pydantic import BaseModel

from .extract import Requirements

COUNTRIES = ["Canada", "Germany", "Ghana", "India", "Kenya", "Nigeria", "Portugal", "South Africa",
             "United Kingdom", "United States"]
EUROPE = {"Germany", "Portugal", "United Kingdom"}
ALIASES = {"usa": "united states", "us": "united states", "u.s.": "united states", "uk": "united kingdom",
           "united states of america": "united states"}


class Needs(BaseModel):
    country: str = "Portugal"
    workplace: Literal["remote", "any"] = "remote"
    study: Literal["graduate", "student"] = "graduate"
    sponsorship: bool = False


class Check(BaseModel):
    status: Literal["pass", "ask", "fail"]
    title: str
    detail: str
    quote: str = ""
    question: str = ""
    reason: str = ""  # Short label for the admin page, set when the check can fail.


VERDICTS = {
    "pass": ("Good fit", "You can apply", "Everything you need is in this post."),
    "ask": ("Ask first", "Ask before you apply", "The post leaves out something you need to know."),
    "fail": ("Not a fit", "This may not fit you", "Something in the post goes against what you need."),
}


def _the(country: str) -> str:
    return f"the {country}" if country.startswith("United") else country


def _allowed(country: str, places: list[str]) -> bool:
    names = {ALIASES.get(place.lower().removeprefix("the "), place.lower().removeprefix("the ")) for place in places}
    return bool({"anywhere", country.lower()} & names) or ("europe" in names and country in EUROPE)


def check_workplace(post: Requirements, needs: Needs, tag: str) -> Check:
    if needs.workplace == "any":
        return Check(status="pass", title=post.workplace.replace("unknown", "Any work style").capitalize(),
                     detail="You are open to any work style.", quote=post.workplace_quote)
    if post.workplace == "remote":
        return Check(status="pass", title="Remote", detail="The post says you can work remotely.",
                     quote=post.workplace_quote)
    if post.workplace == "unknown":
        return Check(status="ask", title="Remote work not stated", detail="The post does not say where you work.",
                     question="Can this job be done fully remotely?")
    if tag.lower() == "remote":
        return Check(status="fail", title="Not really remote", reason="Student wants remote work", quote=post.workplace_quote,
                     detail="It is tagged Remote, but the description asks for office days.")
    return Check(status="fail", title=f"{post.workplace.capitalize()}, not remote", quote=post.workplace_quote,
                 reason="Student wants remote work",
                 detail="You want remote work and this job needs office days.")


def check_country(post: Requirements, needs: Needs, office_country: str) -> Check:
    if post.countries:
        places = ", ".join(_the(place) for place in post.countries)
        if _allowed(needs.country, post.countries):
            return Check(status="pass", title=f"Open to {_the(needs.country)}",
                         detail="You live where they hire.", quote=post.countries_quote)
        return Check(status="fail", title=f"Not open to {_the(needs.country)}", reason="Lives in a country they don't hire from",
                     detail=f"They only hire people in: {places}.", quote=post.countries_quote)
    if post.workplace in ("onsite", "hybrid") and office_country:
        if office_country == needs.country:
            return Check(status="pass", title="In your country", detail=f"The office is in {_the(office_country)}.")
        return Check(status="fail", title="You would need to move", reason="Lives in another country",
                     detail=f"The office is in {_the(office_country)} and you live in {_the(needs.country)}.")
    return Check(status="ask", title="Countries not stated", detail="The post does not say where you can live.",
                 question=f"Can I do this job while living in {_the(needs.country)}?")


def check_study(post: Requirements, needs: Needs) -> Check:
    graduate = needs.study == "graduate"
    if post.study == "students_only":
        return Check(status="fail" if graduate else "pass", quote=post.study_quote, reason="Has already graduated",
                     title="Must be a current student" if graduate else "Current students welcome",
                     detail="You have already graduated." if graduate else "You are still studying.")
    if post.study == "graduates_ok" and graduate:
        return Check(status="pass", title="Graduates welcome", detail="You have graduated.", quote=post.study_quote)
    who = "recent graduates" if graduate else "current students"
    return Check(status="ask", title=f"{who.capitalize()} not mentioned", detail=f"The post does not mention {who}.",
                 question=f"Do you accept {who} for this role?")


def check_sponsorship(post: Requirements, needs: Needs) -> Check | None:
    if not needs.sponsorship:
        return None
    if post.sponsorship == "unknown":
        return Check(status="ask", title="Sponsorship not stated", detail="The post does not mention visas.",
                     question="Do you offer visa sponsorship for this role?")
    offered = post.sponsorship == "yes"
    return Check(status="pass" if offered else "fail", quote=post.sponsorship_quote, detail="You need sponsorship.",
                 reason="Needs visa sponsorship",
                 title="Visa sponsorship offered" if offered else "No visa sponsorship")


def write_message(checks: list[Check], title: str, company: str, recruiter: str) -> str:
    questions = [check.question for check in checks if check.question]
    if not questions:
        return ""
    role = f"the {title} role at {company}" if title and company else "this role"
    ask = "one question" if len(questions) == 1 else "these questions"
    lines = questions if len(questions) == 1 else [f"- {question}" for question in questions]
    return (f"Hi {recruiter or 'there'},\n\nI'm interested in {role}. Before I apply, could you help me with {ask}?"
            "\n\n" + "\n".join(lines) + "\n\nThank you")


def check_fit(post: Requirements, needs: Needs, info: dict[str, str] | None = None) -> dict:
    info = info or {}
    checks = [check for check in (check_workplace(post, needs, info.get("workplace", "")),
                                  check_country(post, needs, info.get("country", "")),
                                  check_study(post, needs), check_sponsorship(post, needs)) if check]
    found = {check.status for check in checks}
    status = "fail" if "fail" in found else "ask" if "ask" in found else "pass"
    label, heading, text = VERDICTS[status]
    return {"status": status, "label": label, "heading": heading, "text": text,
            "checks": [check.model_dump() for check in checks],
            "message": write_message(checks, info.get("title", ""), info.get("company", ""), info.get("recruiter", ""))}
