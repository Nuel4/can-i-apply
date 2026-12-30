# Can I apply?

A Python app that reads job posts with an LLM and tells a student if the job is really open to them, **before** they apply.

This is a student concept, not an official Handshake page. All jobs, companies and people are made up.

## The problem

I applied for an internship on Handshake. The page showed a match on my graduation date. Later I saw that the full description asked for people who are currently enrolled, and for work in the office. I have graduated and I want remote work.

The important rules were in the post, but they were easy to miss.

## What it does

- **Checks every job** against what you need: country, work style, study status and visa sponsorship. The answer is Good fit, Ask first or Not a fit, with the sentence that proves each point when there is one.
- **Checks any job post you paste**, from any website.
- **Answers questions** about the jobs, such as "Is there a coding test?", and shows the source.
- **Writes a message** to the recruiter when the post leaves something out.
- **Saves applications** in a database, and lets the student see and withdraw them.
- **Has an admin page** that shows how many people applied to each job, how many did not fit, and the main reason. An employer could use it to see which rule is easy to miss.

It never stops you from applying.

## How it works

1. **Reading (LLM):** a model on Groq turns the post into structured facts, checked with Pydantic. Each fact needs an exact quote. If the quote is not in the post, the fact is thrown away.
2. **Deciding (plain Python):** normal code compares the facts with your needs, so the same facts always give the same answer.
3. **Questions (RAG):** meaning search (ChromaDB, all-MiniLM-L6-v2) finds the closest parts of the posts. The model answers from the top 4 pieces only and must cite them.
4. **Applications (SQL):** SQLite on your computer, Postgres on a live site. The server works out the fit again before saving, and the database blocks double applications.
5. **Fallback:** without an API key, or if Groq is down, simple text rules read the posts and the page still works. The page says which one was used.

| File | Job |
|---|---|
| `canapply/extract.py` | LLM reading, quote check, text rules |
| `canapply/fit.py` | the decision and the recruiter message |
| `canapply/retrieval.py`, `answering.py` | RAG search and answers |
| `canapply/store.py`, `seed.py` | the database and sample applications |
| `canapply/api.py` | FastAPI app |
| `canapply/evaluate.py` | measures the reading and the search |

## Run it

You need Python 3.10 or newer. No Docker and no GPU.

On Mac or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements-dev.txt
cp .env.example .env
python3 -m uvicorn canapply.api:app
```

On Windows, use `.venv\Scripts\activate` and `copy`.

Put a Groq API key and an `ADMIN_PASSWORD` in `.env`, then open http://127.0.0.1:8000. The admin page is at `/admin`: log in with that password. The first start downloads the small embedding model.

Two optional commands:

- `python3 -m canapply.extract` lets the LLM read the saved jobs.
- `python3 -m canapply.seed` adds made-up applications for the admin page. Add `--clear` to remove them.

The API docs are at http://127.0.0.1:8000/docs.

## Results

Run `python3 -m canapply.evaluate`.

It uses 8 labelled job posts written in unusual ways (32 facts), and 24 search questions.

**Reading job posts**

| Reader | Correct facts |
|---|---|
| text rules | 31% |
| openai/gpt-oss-120b | 100% |

**Searching**

| Search | Right section in the top 4 | MRR |
|---|---|---|
| keyword (BM25) | 62% | 0.46 |
| vector (used in the app) | 96% | 0.76 |
| hybrid (both, with reciprocal rank fusion) | 88% | 0.67 |

I expected hybrid search to win, but on this data the weak keyword results pulled it down. So the app uses vector search. Keyword and hybrid stay in the code for comparison.

## Test it

`python3 -m pytest` runs without an API key. Set `TEST_DATABASE_URL` to run the same tests on Postgres.

## Limits

- The data is small and made up. The 100% is on 8 short posts, and the gap between vector and hybrid is only 2 questions. Real job posts would be harder.
- The quote check proves that a sentence is in the post, not that the model understood it.
- The students are made up. A visitor is only a random cookie, and no names, emails or CVs are collected.
- There is no sign-up. The admin page uses one shared password.
- Text you paste is sent to Groq when a key is set.

