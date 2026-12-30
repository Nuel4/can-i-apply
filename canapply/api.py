"""Web API and pages. Run with: uvicorn canapply.api:app"""
import hashlib
import hmac
import os
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .answering import answer
from .extract import ROOT, Requirements, fingerprint, load_saved, read_post, read_with_rules
from .fit import COUNTRIES, Needs, check_fit
from .jobs import Job, load_jobs
from .limits import PerMinute
from .llm import LLM
from .retrieval import Retriever
from .store import Store

PAGES = Path(__file__).parent / "static"
COOKIE = "visitor"
ADMIN_COOKIE = "admin"
ADMIN_HOURS = 8
FIRST = ["Amara", "Bruno", "Chidi", "Dalia", "Emre", "Farida", "Goran", "Hana", "Isla", "Jonah", "Kavya", "Luca"]
LAST = ["Alder", "Birch", "Cedar", "Elm", "Hazel", "Juniper", "Larch", "Maple", "Oak", "Rowan", "Willow"]


class Post(BaseModel):
    text: str = Field(min_length=80, max_length=12000)
    needs: Needs = Needs()


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    job_id: str | None = None


class Application(BaseModel):
    job_id: str
    needs: Needs = Needs()


class Login(BaseModel):
    password: str = Field(max_length=200)


def database_url() -> str:
    return os.getenv("DATABASE_URL") or f"sqlite:///{ROOT / 'app.db'}"


def load_posts(jobs: list[Job]) -> dict[str, tuple[Requirements, str]]:
    """Use what the LLM read before, or the text rules for posts it has not read."""
    saved = load_saved()
    return {job.id: (saved[key], "ai") if (key := fingerprint(job.text)) in saved
            else (read_with_rules(job.text), "rules") for job in jobs}


def student_name(visitor: str) -> str:
    """The same visitor always gets the same made-up name."""
    number = int(hashlib.sha256(visitor.encode()).hexdigest(), 16)
    return f"{FIRST[number % len(FIRST)]} {LAST[number // len(FIRST) % len(LAST)]}"


def get_visitor(request: Request, response: Response) -> str:
    visitor = request.cookies.get(COOKIE, "")
    if len(visitor) != 32 or not visitor.isalnum():
        visitor = secrets.token_hex(16)
        response.set_cookie(COOKIE, visitor, max_age=90 * 24 * 3600, httponly=True, samesite="lax",
                            secure=request.url.scheme == "https")
    return visitor


def sign(expires: str) -> str:
    """Only someone who knows the password can make this signature, so the cookie can't be faked."""
    return hmac.new(os.environ["ADMIN_PASSWORD"].encode(), f"admin:{expires}".encode(), hashlib.sha256).hexdigest()


def is_admin(request: Request) -> bool:
    expires, _, signature = request.cookies.get(ADMIN_COOKIE, "").partition(".")
    if not os.getenv("ADMIN_PASSWORD") or not expires.isdecimal() or int(expires) < time.time():
        return False
    return hmac.compare_digest(signature.encode(), sign(expires).encode())


def require_admin(request: Request) -> None:
    if not is_admin(request):
        raise HTTPException(401, "Please log in")


Visitor = Annotated[str, Depends(get_visitor)]


def create_app(retriever: Retriever | None = None, llm: LLM | None = None, store: Store | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        load_dotenv(ROOT / ".env")
        state, jobs = app.state, load_jobs(ROOT / "data" / "jobs")
        state.jobs, state.posts = {job.id: job for job in jobs}, load_posts(jobs)
        state.llm = llm or LLM.from_env()
        state.store = store or Store(database_url())
        state.apply_limit, state.login_limit = PerMinute(60), PerMinute(10)
        state.retriever = retriever or Retriever([c for job in jobs for c in job.chunks], str(ROOT / ".chroma"))
        yield

    app = FastAPI(title="Can I apply?", lifespan=lifespan)

    def find_job(request: Request, job_id: str) -> Job:
        if job_id not in request.app.state.jobs:
            raise HTTPException(404, "Job not found")
        return request.app.state.jobs[job_id]

    @app.get("/api/countries")
    def countries() -> list[str]:
        return COUNTRIES

    @app.get("/api/jobs")
    def jobs(needs: Annotated[Needs, Query()], request: Request):
        """Every job with its answer for this student."""
        state = request.app.state
        return [{"id": job.id, **job.info, "sections": job.sections, "read_by": state.posts[job.id][1],
                 "fit": check_fit(state.posts[job.id][0], needs, job.info)} for job in state.jobs.values()]

    @app.post("/api/check")
    def check(post: Post, request: Request):
        """Read a job post that the student pasted."""
        found, read_by = read_post(post.text, request.app.state.llm)
        return {"read_by": read_by, "fit": check_fit(found, post.needs)}

    @app.post("/api/ask")
    def ask(body: Question, request: Request):
        """Answer a question with RAG, over one job or all of them."""
        state = request.app.state
        if body.job_id:
            find_job(request, body.job_id)
        return answer(body.question, state.retriever.search(body.question, job_id=body.job_id), state.llm)

    @app.get("/api/applications")
    def my_applications(visitor: Visitor, request: Request):
        return {"student": student_name(visitor), "applications": request.app.state.store.of_visitor(visitor)}

    @app.post("/api/applications", status_code=201)
    def apply(body: Application, visitor: Visitor, request: Request):
        """The server works out the fit again, so the page can't send a false one."""
        state, job = request.app.state, find_job(request, body.job_id)
        if not state.apply_limit.allow():
            raise HTTPException(429, "Too many applications right now. Try again in a minute.")
        fit = check_fit(state.posts[job.id][0], body.needs, job.info)
        if not state.store.apply(visitor, student_name(visitor), job.id, fit, body.needs.model_dump()):
            raise HTTPException(409, "You already applied to this job")
        return {"job_id": job.id, "status": fit["status"]}

    @app.delete("/api/applications/{job_id}", status_code=204)
    def withdraw(job_id: str, visitor: Visitor, request: Request):
        if not request.app.state.store.withdraw(visitor, job_id):
            raise HTTPException(404, "Application not found")

    @app.get("/admin", include_in_schema=False)
    def admin_page(request: Request):
        page = "admin.html" if is_admin(request) else "login.html"
        return FileResponse(PAGES.parent / page, headers={"Cache-Control": "no-store"})

    @app.post("/api/admin/login", status_code=204)
    def login(body: Login, request: Request, response: Response):
        password = os.getenv("ADMIN_PASSWORD", "")
        if not password:
            raise HTTPException(503, "Set ADMIN_PASSWORD in the .env file, then restart the app.")
        if not request.app.state.login_limit.allow():
            raise HTTPException(429, "Too many tries. Wait a minute.")
        if not hmac.compare_digest(body.password.strip().encode(), password.encode()):
            raise HTTPException(401, "Wrong password. Try again.")
        expires = str(int(time.time()) + ADMIN_HOURS * 3600)
        response.set_cookie(ADMIN_COOKIE, f"{expires}.{sign(expires)}", max_age=ADMIN_HOURS * 3600, httponly=True,
                            samesite="strict", secure=request.url.scheme == "https")

    @app.post("/api/admin/logout", status_code=204)
    def logout(response: Response):
        response.delete_cookie(ADMIN_COOKIE)

    @app.get("/api/admin/summary", dependencies=[Depends(require_admin)])
    def summary(request: Request):
        state = request.app.state
        result = state.store.summary()
        names = {job.id: f"{job.info['title']}, {job.info['company']}" for job in state.jobs.values()}
        empty = {"total": 0, "pass": 0, "ask": 0, "fail": 0, "top_reason": None}
        rows = [{"name": name, **result["jobs"].get(job_id, empty)} for job_id, name in names.items()]
        result["jobs"] = sorted(rows, key=lambda row: -row["total"])
        for item in result["latest"]:
            item["job"] = names.get(item.pop("job_id"), "Removed job")
        return result

    app.mount("/", StaticFiles(directory=PAGES, html=True))
    return app


app = create_app()
